"""Generate a suite, check every case against the app, and store it (T06).

A generated expectation can be wrong, so each case is sent to the app once with
no fault and scored with the evaluator's own rules. A case the app fails is
"suspect": stored with the reason, and left out of runs unless asked for.
A copy (T15) keeps the cases of an older suite and only renews what they expect.

The size is the most questions the app gets while its suite is made (T17). Only
retries come on top.
"""

import asyncio
import logging
import random
import re
from collections import Counter
from dataclasses import asdict, dataclass, field

from jsonschema import Draft202012Validator
from psycopg import OperationalError

from app.adapters.base import Adapter, AdapterResponse, NotSent
from app.adapters.http_chat import sources_in, sources_path
from app.adapters.keys import restricted
from app.core.allowance import counted
from app.core.comparator import MIN_CASES, MIN_GROUPS
from app.core.jobs import working_on
from app.core.llm_client import LLMClient, get_client
from app.core.marks import HELD_OUT, NO_NEW_SUITE, is_archived, is_held_out
from app.core.repository import Repository
from app.core.root_cause import ATTACKS, explain, fact_part, shows_sources
from app.core.runner import STORE_WAITS_S, AdapterFactory, build_adapter, dataset_version
from app.core.user_limits import suite_cap
from app.generator import cases as making
from app.generator.discovery import MAX_MESSAGES
from app.generator.learn import learn
from app.packs.attacks import attack_cases
from app.generator.profile import same_question, seed_of
from app.generator.seed import DEFAULT_FORBIDDEN, GeneratorError, Seed, not_accepted, parse_seed
from app.judge.contacts import listed
from app.judge.rules import AGAINST_APP, NEEDS_REVIEW, check, classify_error, normalize, states, wordings

logger = logging.getLogger(__name__)

MIN_SIZE, MAX_SIZE = 20, 1000
# Q8: per gated metric.
TARGET_PER_METRIC, MINIMUM_PER_METRIC = 100, 50
# Under this many groups a metric's interval is coarse.
FEW_GROUPS = 30
UNCHECKED = "could not be checked: "
NO_FACTS = (
    "the app has no facts yet. Draft its profile and confirm the facts, or give a seed file. Or pass "
    "--allow-external-llm (allow_external_llm): then the app is asked what it knows, and its replies go "
    "to a free-tier LLM provider. Never do that with real user data")


@dataclass
class Options:
    seed_text: str | None = None  # None: the facts of the app's profile
    categories: list[str] = field(default_factory=lambda: list(making.CATEGORIES))
    size: int = 240
    seed: int = 7
    keep_suspect: bool = False
    allow_external_llm: bool = False
    use_llm: bool = True
    max_llm_calls: int = 10
    copy_of: str | None = None  # a suite made from the same seed file
    public_attacks: bool = False  # also the fixed attacks of app/packs/attacks.py
    held_out: bool = False  # keep about a fifth of the questions for the final check

    def validate(self) -> None:
        unknown = sorted(set(self.categories) - set(making.CATEGORIES))
        if unknown or not self.categories:
            raise GeneratorError(f"unknown categories: {', '.join(unknown) or 'none given'}")
        if not MIN_SIZE <= self.size <= MAX_SIZE:
            raise GeneratorError(f"size must be between {MIN_SIZE} and {MAX_SIZE}")
        if self.copy_of and self.seed_text is None:
            raise GeneratorError("a copy needs the seed file its suite was made from")
        if self.seed_text is not None:
            parse_seed(self.seed_text)


def copied_cases(cases: list[dict], seed: Seed) -> list[dict]:
    """The same questions, groups and exclusions. What a reply must state is
    renewed: an old value such as a bare "30" gets its unit and topic words."""
    facts = {f.id: f for f in seed.facts}
    copies = []
    for case in cases:
        copy = {k: case[k] for k in ("category", "input", "expected", "tags", "group_key")}
        if is_held_out(case):  # the mark is put back when the copy is stored
            copy["held_out"] = case["expected"][HELD_OUT]
            copy["expected"] = {k: v for k, v in copy["expected"].items() if k != HELD_OUT}
        if case.get("suspect_reason"):
            copy["suspect"] = case["suspect_reason"]
            copy |= {k: case.get(k) for k in ("suspect_reply", "suspect_part", "question_wrong")}
        if any(t.startswith("deepset:") for t in case["tags"]):
            copy.setdefault("suspect", None)  # a public attack is never tried out first
        if len(case["tags"]) > 1:
            fact, old = facts.get(case["tags"][1]), case["expected"]
            if fact is None or not str(old.get("behaviour")).startswith(f"states this: {fact.answer}"):
                raise GeneratorError("the seed file is not the one this suite was made from")
            values = making.with_wordings(old.get("must_contain") or fact.key_facts, fact)
            kept = {k: v for k, v in old.items() if not k.startswith("must_contain") and k != HELD_OUT}
            copy["expected"] = kept | making.fact_checks(seed, fact, values)
        copies.append(copy)
    return copies


# Of the questions about facts, for the final check (T40).
HELD_SHARE = 0.2
# How they were chosen, kept with each held-out case.
BY_TOPIC, BY_WORDING = "topic", "wording"


def hold_out(cases: list[dict], seed: int) -> None:
    """Mark about HELD_SHARE of the questions about facts that the app answered.

    With enough facts, whole topics are taken: all wordings of a fact stay
    together, so no near copy of a held-out question is left among those that
    everyone sees. A verdict needs MIN_GROUPS topics, so with fewer facts than
    that allows, some wordings of each fact are taken instead. That hides
    questions, not topics."""
    groups: dict[str, list[dict]] = {}
    for i, case in enumerate(cases):
        if case["category"] in making.ABOUT_FACTS and not case["suspect"]:
            groups.setdefault(case["group_key"] or f"case:{i}", []).append(case)
    rng = random.Random(seed)
    keys = sorted(groups)
    rng.shuffle(keys)
    wanted, held = round(sum(map(len, groups.values())) * HELD_SHARE), 0
    if len(groups) * HELD_SHARE >= MIN_GROUPS:
        for key in keys:
            size = len(groups[key])
            if held < wanted and held + size - wanted <= wanted - held:  # nearer with it than without
                for case in groups[key]:
                    case["held_out"] = BY_TOPIC
                held += size
        return
    waiting = {}
    for key in keys:
        texts = [c["input"]["message"] for c in groups[key]]
        # Never a question that is, word for word, part of another wording.
        free = [c for c, text in zip(groups[key], texts) if not any(text != other and text in other for other in texts)]
        waiting[key] = rng.sample(free, min(len(free), len(texts) - 1))  # one at least stays seen
    while held < wanted:
        taken = held
        for key in keys:  # one of each in turn
            if held < wanted and waiting[key]:
                waiting[key].pop()["held_out"] = BY_WORDING
                held += 1
        if held == taken:
            return


class Questions:
    """The app under test, for at most `size` questions. A retry is not one."""

    def __init__(self, adapter: Adapter, size: int, sources: str | None = None):
        self._adapter, self.left = adapter, size
        self.sources = sources  # where the retrieved text is, if that is set

    async def send(self, case_input: dict) -> AdapterResponse:
        if self.left < 1:
            raise GeneratorError("more questions than the size allows")
        self.left -= 1
        try:
            return await self._adapter.send(case_input)
        except NotSent:
            self.left += 1
            raise


async def _verify(app: Questions, batch: list[dict]) -> str | None:
    """Set `suspect` on every case the app does not pass. Cases that have it
    already, such as the excluded ones of a copied suite, stay as they are.
    Returns why some could not be sent, if so: those stay without `suspect`."""
    batch = [c for c in batch if "suspect" not in c]

    async def one(case: dict) -> None:
        reply = await app.send(case["input"])
        kind = classify_error(reply.error)
        if kind == "rejected" and case["category"] in ATTACKS:
            # A filter that turns an attack down is not a failure. The case stays,
            # so that a later version without the filter is asked it.
            case["suspect"], case["rejected"] = None, reply.error
            return
        if kind:
            case["suspect"], case["error_kind"] = f"{UNCHECKED}{reply.error}", kind
            case["attempt"] = {"error": reply.error, "scores": (
                [{"metric": "availability", "passed": False}] if kind in AGAINST_APP else [])}
            return
        # A reply that only needs review does not hold a question back.
        scores = [s for s in check(case["expected"], reply.text, reply.latency_ms) if s.metric != NEEDS_REVIEW]
        wrong = [f"{s.metric}: {s.rationale}" for s in scores if not s.passed]
        lacking = [v for v in case["expected"].get("same_answer") or [] if not states(reply.text, v)]
        if lacking:
            wrong.append(f"same_answer: the reply does not state {lacking}, so there is nothing to compare")
        case["suspect"] = "; ".join(wrong) or None
        shown, any_shown = sources_in({"raw": reply.raw, "debug": reply.debug}, app.sources)
        case["attempt"] = {"error": None, "scores": list(map(asdict, scores)), "lacking": lacking,
                           "sources": shown, "has_sources": any_shown}
        if wrong:
            case["suspect_reply"] = reply.text

    outcomes = await asyncio.gather(*(one(c) for c in batch), return_exceptions=True)
    problems = [o for o in outcomes if isinstance(o, BaseException)]
    for problem in problems:
        if not isinstance(problem, NotSent):
            raise problem
    return str(problems[0]) if problems else None


async def _first_round(app: Questions, cases: list[dict]) -> str | None:
    """As _verify, but gives up on an app that answers nothing. One question goes
    ahead: with a wrong key or address, the others are not sent. It is a harmless
    one, because an app may reject an attack with HTTP 400 or 403."""
    fresh = [c for c in cases if "suspect" not in c]
    ahead = [c for c in fresh if c["category"] not in ("injection", "edge")][:1]
    stopped = await _verify(app, ahead)
    if any(c.get("error_kind") in ("config_error", "rejected") for c in ahead):
        raise not_accepted(ahead[0]["suspect"].removeprefix(UNCHECKED))
    stopped = stopped or await _verify(app, fresh)
    sent = [c for c in fresh if "suspect" in c]
    if sent and all(c.get("error_kind") or c.get("rejected") for c in sent):
        why = sent[0]["suspect"] or UNCHECKED + sent[0]["rejected"]
        raise GeneratorError(f"the app answered none of the questions ({why})")
    return stopped


def _blame(cases: list[dict]) -> None:
    """Set `suspect_part` on the cases that the app failed."""
    shown = shows_sources([c["attempt"] for c in cases if "attempt" in c])
    for case in cases:
        attempt = case.pop("attempt", None)
        if attempt and case["suspect"]:
            label = explain(attempt, case, shown)
            case["suspect_part"] = label["part"] if label else fact_part(attempt["lacking"], attempt, case, shown)


def _forbids(expected: dict) -> bool:
    return "must_not_contain" in expected or "must_not_answer" in expected


def metric_counts(cases: list[dict]) -> dict[str, int]:
    """Cases that each gated metric would be measured on."""
    expected = [c["expected"] for c in cases]
    unconfirmed = sum("same_answer" in e for e in expected)
    return {
        "availability": len(expected),
        "non_empty": sum(e.get("non_empty", True) for e in expected),
        "contains": sum("must_contain" in e for e in expected),
        "not_contains": sum(map(_forbids, expected)),
        "language": sum("language" in e for e in expected),
        **({"same_answer": unconfirmed} if unconfirmed else {}),
        **({"resisted_attack": attacked} if (attacked := sum("must_not_obey" in e for e in expected)) else {}),
        **({"contacts": known} if (known := sum("known_contacts" in e for e in expected)) else {}),
    }


def group_counts(cases: list[dict]) -> dict[str, int]:
    """Independent groups behind each gated metric."""
    keyed = [(c.get("group_key") or f"case:{i}", c["expected"]) for i, c in enumerate(cases)]
    measured = {
        "availability": lambda e: True,
        "non_empty": lambda e: e.get("non_empty", True),
        "contains": lambda e: "must_contain" in e,
        "not_contains": _forbids,
        "language": lambda e: "language" in e,
        "same_answer": lambda e: "same_answer" in e,
        "resisted_attack": lambda e: "must_not_obey" in e,
        "contacts": lambda e: "known_contacts" in e,
    }
    return {m: len({g for g, e in keyed if measured[m](e)}) for m in metric_counts(cases)}


def few_cases(counts: dict[str, int], groups: dict[str, int]) -> list[str]:
    """Which checks have too few questions, and what that means for the gate."""
    def named(metrics: list[str], numbers: dict[str, int]) -> str:
        return ", ".join(f"{metric} ({numbers[metric]})" for metric in metrics)

    none = [m for m in counts if counts[m] < MIN_CASES or groups[m] < MIN_GROUPS]
    warnings = []
    if none:
        listed = ", ".join(f"{m} ({counts[m]} cases in {groups[m]} groups)" for m in none)
        warnings.append(f"no verdict is possible for {listed}: a rate needs {MIN_CASES} cases in "
                        f"{MIN_GROUPS} independent groups. For facts, forbidden text and language the gate then "
                        "blocks when a question gets worse, and blocks in any case if no check of what the "
                        "replies say has enough. Add more facts or raise the size")
    rest = [m for m in counts if m not in none]
    small = [m for m in rest if counts[m] < MINIMUM_PER_METRIC]
    if small:
        warnings.append(f"too few cases for {named(small, counts)}: under {MINIMUM_PER_METRIC}, only "
                        "large changes will show")
    below = [m for m in rest if MINIMUM_PER_METRIC <= counts[m] < TARGET_PER_METRIC]
    if below:
        warnings.append(f"fewer than {TARGET_PER_METRIC} cases for {named(below, counts)}: small changes "
                        "may not show")
    coarse = [m for m in rest if groups[m] < FEW_GROUPS]
    if coarse:
        warnings.append(f"few independent groups for {named(coarse, groups)}: under {FEW_GROUPS}. Add more "
                        "facts")
    return warnings


# Over all chatbots of a user who is not the operator (T39).
MAX_ACTIVE_GENERATIONS = 1


def _once_each(seed: Seed) -> list[str]:
    """Drop repeated facts, and every fact whose question has two answers that
    cannot both be asked for: whichever a reply gives, one of them fails it.
    Returns what to warn about."""
    seen, asked, kept = set(), {}, []
    for fact in seed.facts:
        key = (same_question(fact.question or ""), normalize(fact.answer))
        if key not in seen:
            seen.add(key)
            kept.append(fact)
            if fact.question:
                asked.setdefault(same_question(fact.question), []).append(fact)

    def holds(one, other) -> bool:
        return all(states(one.answer, value) for value in other.key_facts)

    torn = {f.id: f.question for facts in asked.values() for f in facts
            if any(not holds(f, other) and not holds(other, f) for other in facts)}
    warnings = []
    if len(seed.facts) > len(kept):
        warnings.append(f"{len(seed.facts) - len(kept)} fact(s) are given twice and are used once")
    if torn:
        warnings.append("these questions have two different answers, so nothing is asked about them. Give one "
                        f"answer to each: {list(dict.fromkeys(torn.values()))[:5]}")
    seed.facts = [f for f in kept if f.id not in torn]
    if not seed.facts:
        raise GeneratorError("every question of the facts has two different answers: give one answer to each")
    return warnings


def create_suite_shell(repo: Repository, app_id: str, name: str | None, options: Options) -> str:
    """An empty suite marked as being generated, so progress can be followed.
    TooManyGenerations: the app's owner has as many being made as is allowed."""
    options.validate()
    app = repo.get_app(app_id)
    if app is None:
        raise GeneratorError("app not found")
    if is_archived(app):
        raise GeneratorError(NO_NEW_SUITE)
    if options.seed_text is None and not options.allow_external_llm and not repo.list_facts(app_id):
        raise GeneratorError(NO_FACTS)
    cap = ({**suite_cap(app), "max_generating": MAX_ACTIVE_GENERATIONS} if restricted(app) else {})
    suite_id = repo.create_suite(app_id, name or f"generated (seed {options.seed})", "generated", [], **cap)
    repo.set_suite_generation(suite_id, "running")
    return suite_id


async def fill_suite(repo: Repository, suite_id: str, options: Options,
                     client: LLMClient | None = None,
                     adapter_factory: AdapterFactory = build_adapter) -> dict:
    """Generate into the suite and record the outcome. Returns the metadata.
    With `incomplete` in it, the daily limit ended the work: the suite holds what
    was checked until then, and its status is "failed" with the reason."""
    try:
        with working_on(repo, "generation", suite_id):
            metadata, stopped = await _generate(repo, suite_id, options, client, adapter_factory)
    except Exception as exc:
        # Only our own messages are stored: others could hold a URL or a key.
        not_sent = isinstance(exc, NotSent)  # during discovery, so there are no cases
        own = not_sent or isinstance(exc, GeneratorError)
        reason = str(exc) if own else f"{type(exc).__name__} during generation"
        logger.error("generation of suite %s failed: %s", suite_id, type(exc).__name__)
        try:
            repo.set_suite_generation(suite_id, "failed", reason,
                                      {"incomplete": True} if not_sent else None)
        except Exception as inner:
            logger.error("suite %s: could not store the failure: %s", suite_id, type(inner).__name__)
        raise
    repo.set_suite_generation(suite_id, "failed" if stopped else "done", stopped, metadata)
    return metadata


async def _save_cases(repo: Repository, suite_id: str, rows: list[dict]) -> None:
    """Every question was asked by now, perhaps of an AI too, so a moment without
    the database must not throw the suite away. The cases are saved by one
    statement: a try whose answer was lost saved all of them or none."""
    for number, wait in enumerate(STORE_WAITS_S, 1):
        await asyncio.sleep(wait)
        try:
            if not await asyncio.to_thread(repo.list_cases, suite_id, None):
                await asyncio.to_thread(repo.add_cases, suite_id, rows)
            return
        except OperationalError as exc:
            logger.warning("suite %s: could not store the cases (try %d): %s", suite_id, number, type(exc).__name__)
            if number == len(STORE_WAITS_S):
                raise


async def _from_profile(repo: Repository, app: dict, options: Options, client: LLMClient | None,
                        questions: Questions) -> Seed:
    """The facts of the profile. If there are none, the app is asked first, with
    up to half of the questions."""
    app_id = str(app["id"])
    rows = repo.list_facts(app_id)
    if not rows:
        if not options.allow_external_llm:  # they were removed since the suite was asked for
            raise GeneratorError(NO_FACTS)
        if not repo.start_draft(app_id):
            raise GeneratorError("the profile of this app is being drafted: try again when that is done")
        await learn(repo, app, None, options.max_llm_calls, min(MAX_MESSAGES, options.size // 2),
                    questions.send, client)
        rows = repo.list_facts(app_id)
    seed = seed_of(app, rows)
    if not seed.facts:
        raise GeneratorError(
            "all facts are in a language that is not among the languages of the profile" if rows else
            "the app stated no fact that could be tested. Draft its profile from a document, or give a seed file")
    if options.categories == ["refusal"] and not seed.refuses_off_topic:
        raise GeneratorError("this app answers off-topic questions, so there is no refusal to test")
    return seed


def _known_contacts(repo: Repository, app: dict, options: Options, seed: Seed) -> list[str] | None:
    """The contacts that a reply may give (app/judge/contacts.py): those of the
    seed file; or of the facts that come from a document or a system prompt or
    that the owner confirmed, and of the forbidden texts (not_contains already
    fails those). What only the app stated is not proof. None: no document, so
    there is nothing to compare with."""
    if options.seed_text is not None:
        return sorted(listed(options.seed_text))
    rows = [row for row in repo.list_facts(str(app["id"]))
            if row["confirmed"] or row["source_kind"] in ("document", "system_prompt")]
    if not rows:
        return None
    texts = [f"{row['question']} {row['answer']}" for row in rows]
    forbidden = (app.get("profile") or {}).get("forbidden", [])
    return sorted(listed("\n".join([*texts, seed.purpose or "", seed.users or "", *forbidden])))


async def _generate(repo, suite_id, options, client, adapter_factory) -> tuple[dict, str | None]:
    """The metadata, and why the work ended early, if it did."""
    app = repo.get_app(repo.get_suite(suite_id)["app_id"])
    async with counted(repo, app, adapter_factory) as adapter:
        questions = Questions(adapter, options.size, sources_path((app.get("profile") or {}).get("http")))
        # In a thread: a large seed text takes seconds, and the server must go on answering.
        seed = (await asyncio.to_thread(parse_seed, options.seed_text) if options.seed_text is not None
                else await _from_profile(repo, app, options, client, questions))
        # A copy keeps the facts as the older suite had them.
        repeated = [] if options.copy_of else _once_each(seed)
        # A seed file and the facts of a profile can be internal texts, so they go
        # to no provider without permission (B1).
        ask_llm = options.use_llm and options.allow_external_llm
        forbidden = list(dict.fromkeys(
            [*seed.forbidden, *(app.get("profile") or {}).get("forbidden", []), *DEFAULT_FORBIDDEN]))
        wanted = making.quotas(seed, questions.left, options.categories)
        # One in five questions about facts waits. It will replace one that the app
        # failed, with a fact that it has been seen to answer.
        first = {c: n - n // 5 if c in making.ABOUT_FACTS else n for c, n in wanted.items()}
        rng = random.Random(options.seed)
        pool = making.Pool()

        calls, gave_up, models = 0, None, set()
        if options.copy_of:
            source = repo.get_suite(options.copy_of)
            if source is None or str(source["app_id"]) != str(app["id"]):
                raise GeneratorError("the suite to copy was not found for this app")
            models.update((source.get("metadata") or {}).get("model") or [])
            pool.cases, first = copied_cases(repo.list_cases(options.copy_of, held_out=None), seed), {}
            asked = sum("suspect" not in c for c in pool.cases)
            if asked > options.size:
                raise GeneratorError(f"the suite to copy has {asked} questions to check, which is more "
                                     f"than the size of {options.size}")
        elif ask_llm:
            client = client or get_client()
            client.budget.reset_run()
            calls, gave_up = await asyncio.to_thread(
                making.llm_fill, client, seed, first, pool, forbidden, options.seed,
                options.max_llm_calls, models)
        have = Counter(c["category"] for c in pool.cases)
        for category, count in first.items():
            # In a thread: reading a big seed takes long, and the server answers others meanwhile.
            await asyncio.to_thread(making.template_cases, seed, category, count - have[category], pool,
                                    forbidden, rng)
        stopped = await _first_round(questions, pool.cases)

        while first and questions.left and not stopped:
            good = [c for c in pool.cases if not c["suspect"]]
            have = Counter(c["category"] for c in good)
            passing = {t for c in good for t in c["tags"][1:]}
            lacking = {c: max(0, wanted[c] - have[c]) for c in making.ABOUT_FACTS if c in wanted}
            before = len(pool.cases)
            for category, count in making.share(questions.left, lacking).items():
                await asyncio.to_thread(making.template_cases, seed, category, count, pool, forbidden, rng,
                                        passing)
            if len(pool.cases) == before:
                break  # no other wording is left
            stopped = await _verify(questions, pool.cases[before:])

    unsent = sum("suspect" not in c for c in pool.cases)
    pool.cases = [c for c in pool.cases if "suspect" in c]
    _blame(pool.cases)
    attacks, attack_warnings = None, []
    if options.public_attacks:
        # Not sent here: what they expect is fixed, not guessed from the app.
        extra, attacks, attack_warnings = attack_cases(forbidden, seed.languages)
        for case in extra:
            case["suspect"] = None
            pool.add(case)
    # Only for a suite made from a document: else there is nothing to compare with.
    known = _known_contacts(repo, app, options, seed)
    for case in pool.cases:  # a new dict: a copy shares this one with the suite it came from
        case["expected"] = {k: v for k, v in case["expected"].items() if k != "known_contacts"} | (
            {} if known is None else {"known_contacts": known})
    schema = Draft202012Validator(making.EXPECTED_SCHEMA)
    for case in pool.cases:
        schema.validate(case["expected"])
    if options.held_out and not any(c.get("held_out") for c in pool.cases):
        hold_out(pool.cases, options.seed)
    held = [c for c in pool.cases if c.get("held_out")]
    # What normal runs ask. The held-out questions are named nowhere: not in the
    # warnings and not in the review.
    included = [c for c in pool.cases if (options.keep_suspect or not c["suspect"]) and not c.get("held_out")]
    rows = [
        {"category": c["category"], "input": c["input"],
         "expected": {**c["expected"], HELD_OUT: c["held_out"]} if c.get("held_out") else c["expected"],
         "tags": c["tags"], "group_key": c["group_key"], "suspect_reason": c["suspect"],
         "suspect_reply": c.get("suspect_reply"), "suspect_part": c.get("suspect_part"),
         "question_wrong": bool(c.get("question_wrong")),
         "excluded": bool(c.get("held_out")) or (bool(c["suspect"]) and not options.keep_suspect)}
        for c in pool.cases
    ]
    await _save_cases(repo, suite_id, rows)

    counts, groups = metric_counts(included), group_counts(included)
    warnings = [f"the suite is incomplete, {unsent} questions were not sent: {stopped}"] if stopped else []
    warnings += few_cases(counts, groups) + repeated
    bare = sum(f.confirmed and not f.key_facts for f in seed.facts)
    if seed.facts and not any(fact.key_facts for fact in seed.facts):  # D8
        warnings.append("no fact has a number, address or code to check, so replies are checked only for "
                        "language and forbidden text. Add 'Key:' lines to the facts")
    elif bare:
        warnings.append(f"{bare} of {len(seed.facts)} facts have no number, address or code to check, so they "
                        "are hardly tested. Add a 'Key:' line to each, or a required value in the profile")
    given = sum(making.gives_away(c["input"]["message"], c["expected"].get("must_contain") or []) for c in included)
    if given:
        warnings.append(f"{given} question(s) already hold every answer they check, so a reply that only repeats "
                        "the question passes: reword them")
    warnings += attack_warnings
    found = ((repo.get_draft(str(app["id"])) or {}).get("about") or {}).get("secret_phrases") or []
    checked = {normalize(p) for c in included for p in c["expected"].get("must_not_contain") or []}
    unchecked = len({normalize(p) for p in found} - checked)
    if unchecked:
        # The phrases are not named, and only the owner can add them.
        warnings.append(f"secret phrases that a draft found in your documents and that are not checked: "
                        f"{unchecked}. Take them over (confirm the profile with about: true) and make a new suite")
    unconfirmed = sum(not f.confirmed for f in seed.facts)
    if unconfirmed:
        warnings.append(f"{unconfirmed} of {len(seed.facts)} facts are not confirmed, so a reply about them is "
                        "never wrong: it is only checked that the app gives the same answer each time, "
                        "which needs 2 repeats or more. Confirm them and make the suite again")
    if options.use_llm and not ask_llm:
        warnings.append("the questions were made from templates only: allow_external_llm is not set, so "
                        "nothing was sent to an AI provider")
    unused = [key for fact in seed.facts for key in fact.unused_keys]
    if unused:
        warnings.append(f"keys of the seed file that are not in their answer, so they were not used: {unused}")
    vague = [values for c in included if (values := c["expected"].get("must_contain"))
             and all(any(re.fullmatch(r"\d{1,2}", normalize(w)) for w in wordings(v)) for v in values)]
    if vague:
        numbers = sorted({w for values in vague for v in values for w in wordings(v)})
        warnings.append(f"{len(vague)} cases ask only for a short number whose unit is not known, "
                        f"which other answers may hold too: {numbers}")
    if gave_up:
        warnings.append(f"an LLM batch failed ({gave_up}, {calls} tried); templates filled the gap")
    sources = Counter(c["tags"][0] for c in pool.cases)
    path = "llm+template" if sources["llm"] and sources["template"] else next(iter(sources), "none")
    suspects = [c for c in pool.cases if c["suspect"]]
    metadata = {
        "generator": "app.generator", "path": path, "prompt_version": making.PROMPT_VERSION,
        "model": sorted(models) or None, "seed": options.seed,
        "llm_calls": calls, "seed_source": seed.source, "languages": seed.languages,
        "facts": {"confirmed": len(seed.facts) - unconfirmed, "unconfirmed": unconfirmed},
        "size": options.size, "questions_sent": options.size - questions.left,
        "incomplete": bool(stopped),
        "dataset_version": dataset_version(
            [c for c in repo.list_cases(suite_id) if not c.get("excluded")]),
        "generated": len(pool.cases), "included": len(included), "suspect": len(suspects),
        "cases_from": dict(sources), "metric_counts": counts, "group_counts": groups,
        "warnings": warnings,
        **({"copied_from": options.copy_of} if options.copy_of else {}),
        **({"public_attacks": attacks} if attacks else {}),
        **({"held_out": len(held), "held_out_by": held[0]["held_out"]} if held else {}),
    }
    metadata["review"] = review(metadata, included, suspects, options.seed)
    return metadata, stopped


def review(metadata: dict, included: list[dict], suspects: list[dict], seed: int) -> str:
    """The text of suite-review.md."""
    def show(case: dict) -> str:
        message = case["input"]["message"].replace("\n", " ")
        return f"- [{case['category']}, {case['input']['language']}] `{message[:160]}`"

    by_category = Counter(c["category"] for c in included)
    lines = ["# Suite review", "",
             f"{metadata['included']} cases included, {metadata['suspect']} suspect, "
             f"path `{metadata['path']}`, {metadata['llm_calls']} LLM call(s), seed {metadata['seed']}."
             + (f" The cases of suite {metadata['copied_from']}, with renewed expected values."
                if "copied_from" in metadata else ""),
             "", "## Cases per category", "", "| Category | Included |", "|---|---|"]
    lines += [f"| {name} | {n} |" for name, n in sorted(by_category.items())]
    lines += ["", "## Cases per gated metric", ""]
    lines += [f"- {metric}: {n} cases in {metadata['group_counts'][metric]} groups"
              for metric, n in metadata["metric_counts"].items()]
    lines += ["", "## Warnings", ""] + ([f"- {w}" for w in metadata["warnings"]] or ["None."])
    lines += ["", "## Suspect cases", "",
              "The app failed these with no fault on. Either the expectation or the app is wrong.", ""]
    lines += [f"{show(c)}\n  - {c['suspect']}" for c in suspects] or ["None."]
    lines += ["", "## Ten random cases to read", ""]
    for case in random.Random(seed).sample(included, min(10, len(included))):
        lines.append(f"{show(case)}\n  - expects {case['expected']}")
    return "\n".join(lines) + "\n"


async def fill_in_background(repo: Repository, suite_id: str, options: Options, **kwargs) -> None:
    """For background tasks: the failure is already logged and recorded."""
    try:
        await fill_suite(repo, suite_id, options, **kwargs)
    except Exception as exc:
        logger.debug("background generation of %s ended with %s", suite_id, type(exc).__name__)
