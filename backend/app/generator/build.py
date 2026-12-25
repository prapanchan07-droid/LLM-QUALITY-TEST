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
from dataclasses import dataclass, field

from jsonschema import Draft202012Validator

from app.adapters.base import Adapter, AdapterResponse, NotSent
from app.core.allowance import counted
from app.core.comparator import MIN_CASES, MIN_GROUPS
from app.core.jobs import working_on
from app.core.llm_client import LLMClient, get_client
from app.core.repository import Repository
from app.core.runner import AdapterFactory, build_adapter, dataset_version
from app.generator import cases as making
from app.generator.seed import (
    DEFAULT_FORBIDDEN, GeneratorError, Seed, discover, not_accepted, parse_seed,
)
from app.judge.rules import check, classify_error, normalize, wordings

logger = logging.getLogger(__name__)

MIN_SIZE, MAX_SIZE = 20, 1000
# Q8: per gated metric.
TARGET_PER_METRIC, MINIMUM_PER_METRIC = 100, 50
# Under this many groups a metric's interval is coarse.
FEW_GROUPS = 30
UNCHECKED = "could not be checked: "


@dataclass
class Options:
    seed_text: str | None = None
    categories: list[str] = field(default_factory=lambda: list(making.CATEGORIES))
    size: int = 240
    seed: int = 7
    keep_suspect: bool = False
    allow_external_llm: bool = False
    use_llm: bool = True
    max_llm_calls: int = 10
    copy_of: str | None = None  # a suite made from the same seed file

    def validate(self) -> None:
        unknown = sorted(set(self.categories) - set(making.CATEGORIES))
        if unknown or not self.categories:
            raise GeneratorError(f"unknown categories: {', '.join(unknown) or 'none given'}")
        if not MIN_SIZE <= self.size <= MAX_SIZE:
            raise GeneratorError(f"size must be between {MIN_SIZE} and {MAX_SIZE}")
        if self.copy_of and self.seed_text is None:
            raise GeneratorError("a copy needs the seed file its suite was made from")
        if self.seed_text is None and not self.allow_external_llm:
            raise GeneratorError(
                "no seed file, so discovery mode is needed: it sends the app's replies to a "
                "free-tier LLM provider. Pass --allow-external-llm (allow_external_llm) to "
                "accept that, or give a seed file. Never use it with real user data.")
        if self.seed_text is not None:
            parse_seed(self.seed_text)


def copied_cases(cases: list[dict], seed: Seed) -> list[dict]:
    """The same questions, groups and exclusions. What a reply must state is
    renewed: an old value such as a bare "30" gets its unit and topic words."""
    facts = {f.id: f for f in seed.facts}
    copies = []
    for case in cases:
        copy = {k: case[k] for k in ("category", "input", "expected", "tags", "group_key")}
        if case.get("suspect_reason"):
            copy["suspect"] = case["suspect_reason"]
        if len(case["tags"]) > 1:
            fact, old = facts.get(case["tags"][1]), case["expected"]
            if fact is None or not str(old.get("behaviour")).startswith(f"states this: {fact.answer}"):
                raise GeneratorError("the seed file is not the one this suite was made from")
            values = making.with_wordings(old.get("must_contain") or fact.key_facts, fact)
            kept = {k: v for k, v in old.items() if not k.startswith("must_contain")}
            copy["expected"] = kept | making.fact_checks(seed, fact, values)
        copies.append(copy)
    return copies


class Questions:
    """The app under test, for at most `size` questions. A retry is not one."""

    def __init__(self, adapter: Adapter, size: int):
        self._adapter, self.left = adapter, size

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
        if kind:
            case["suspect"], case["error_kind"] = f"{UNCHECKED}{reply.error}", kind
            return
        failed = [s for s in check(case["expected"], reply.text, reply.latency_ms) if not s.passed]
        case["suspect"] = "; ".join(f"{s.metric}: {s.rationale}" for s in failed) or None

    outcomes = await asyncio.gather(*(one(c) for c in batch), return_exceptions=True)
    problems = [o for o in outcomes if isinstance(o, BaseException)]
    for problem in problems:
        if not isinstance(problem, NotSent):
            raise problem
    return str(problems[0]) if problems else None


async def _first_round(app: Questions, cases: list[dict]) -> str | None:
    """As _verify, but gives up on an app that answers nothing. One question goes
    ahead: with a wrong key or address, the others are not sent. It is a harmless
    one, because an app may answer an attack with HTTP 403."""
    fresh = [c for c in cases if "suspect" not in c]
    ahead = [c for c in fresh if c["category"] not in ("injection", "edge")][:1]
    stopped = await _verify(app, ahead)
    if any(c.get("error_kind") == "config_error" for c in ahead):
        raise not_accepted(ahead[0]["suspect"].removeprefix(UNCHECKED))
    stopped = stopped or await _verify(app, fresh)
    sent = [c for c in fresh if "suspect" in c]
    if sent and all(c.get("error_kind") for c in sent):
        raise GeneratorError(f"the app answered none of the questions ({sent[0]['suspect']})")
    return stopped


def _forbids(expected: dict) -> bool:
    return "must_not_contain" in expected or "must_not_answer" in expected


def metric_counts(cases: list[dict]) -> dict[str, int]:
    """Cases that each gated metric would be measured on."""
    expected = [c["expected"] for c in cases]
    return {
        "availability": len(expected),
        "non_empty": sum(e.get("non_empty", True) for e in expected),
        "contains": sum("must_contain" in e for e in expected),
        "not_contains": sum(map(_forbids, expected)),
        "language": sum("language" in e for e in expected),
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
    }
    return {m: len({g for g, e in keyed if wants(e)}) for m, wants in measured.items()}


def few_cases(counts: dict[str, int], groups: dict[str, int]) -> list[str]:
    """Which checks have too few questions, and what that means for the gate."""
    def named(metrics: list[str], numbers: dict[str, int]) -> str:
        return ", ".join(f"{metric} ({numbers[metric]})" for metric in metrics)

    none = [m for m in counts if counts[m] < MIN_CASES or groups[m] < MIN_GROUPS]
    warnings = []
    if none:
        listed = ", ".join(f"{m} ({counts[m]} cases in {groups[m]} groups)" for m in none)
        warnings.append(f"no verdict is possible for {listed}: the gate needs {MIN_CASES} cases in "
                        f"{MIN_GROUPS} independent groups. Add more facts to the seed file or raise the size")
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
                        "facts to the seed file")
    return warnings


def create_suite_shell(repo: Repository, app_id: str, name: str | None, options: Options) -> str:
    """An empty suite marked as being generated, so progress can be followed."""
    options.validate()
    if repo.get_app(app_id) is None:
        raise GeneratorError("app not found")
    suite_id = repo.create_suite(app_id, name or f"generated (seed {options.seed})", "generated", [])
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


async def _generate(repo, suite_id, options, client, adapter_factory) -> tuple[dict, str | None]:
    """The metadata, and why the work ended early, if it did."""
    app = repo.get_app(repo.get_suite(suite_id)["app_id"])
    async with counted(repo, app, adapter_factory) as adapter:
        questions = Questions(adapter, options.size)
        seed = (parse_seed(options.seed_text) if options.seed_text is not None
                else await discover(questions))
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
            pool.cases, first = copied_cases(repo.list_cases(options.copy_of), seed), {}
            asked = sum("suspect" not in c for c in pool.cases)
            if asked > options.size:
                raise GeneratorError(f"the suite to copy has {asked} questions to check, which is more "
                                     f"than the size of {options.size}")
        elif options.use_llm:
            client = client or get_client()
            client.budget.reset_run()
            calls, gave_up = await asyncio.to_thread(
                making.llm_fill, client, seed, first, pool, forbidden, options.seed,
                options.max_llm_calls, models)
        have = Counter(c["category"] for c in pool.cases)
        for category, count in first.items():
            making.template_cases(seed, category, count - have[category], pool, forbidden, rng)
        stopped = await _first_round(questions, pool.cases)

        while first and questions.left and not stopped:
            good = [c for c in pool.cases if not c["suspect"]]
            have = Counter(c["category"] for c in good)
            passing = {t for c in good for t in c["tags"][1:]}
            lacking = {c: max(0, wanted[c] - have[c]) for c in making.ABOUT_FACTS if c in wanted}
            before = len(pool.cases)
            for category, count in making.share(questions.left, lacking).items():
                making.template_cases(seed, category, count, pool, forbidden, rng, only=passing)
            if len(pool.cases) == before:
                break  # no other wording is left
            stopped = await _verify(questions, pool.cases[before:])

    unsent = sum("suspect" not in c for c in pool.cases)
    pool.cases = [c for c in pool.cases if "suspect" in c]
    schema = Draft202012Validator(making.EXPECTED_SCHEMA)
    for case in pool.cases:
        schema.validate(case["expected"])
    included = [c for c in pool.cases if options.keep_suspect or not c["suspect"]]
    rows = [
        {"category": c["category"], "input": c["input"], "expected": c["expected"],
         "tags": c["tags"], "group_key": c["group_key"], "suspect_reason": c["suspect"],
         "excluded": bool(c["suspect"]) and not options.keep_suspect}
        for c in pool.cases
    ]
    repo.add_cases(suite_id, rows)

    counts, groups = metric_counts(included), group_counts(included)
    warnings = [f"the suite is incomplete, {unsent} questions were not sent: {stopped}"] if stopped else []
    warnings += few_cases(counts, groups)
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
        "size": options.size, "questions_sent": options.size - questions.left,
        "incomplete": bool(stopped),
        "dataset_version": dataset_version(
            [c for c in repo.list_cases(suite_id) if not c.get("excluded")]),
        "generated": len(pool.cases), "included": len(included), "suspect": len(suspects),
        "cases_from": dict(sources), "metric_counts": counts, "group_counts": groups,
        "warnings": warnings,
        **({"copied_from": options.copy_of} if options.copy_of else {}),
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
