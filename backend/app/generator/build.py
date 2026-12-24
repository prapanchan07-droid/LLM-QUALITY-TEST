"""Generate a suite, check every case against the app, and store it (T06).

A generated expectation can be wrong, so each case is sent to the app once with
no fault and scored with the evaluator's own rules. A case the app fails is
"suspect": stored with the reason, and left out of runs unless asked for.
A copy (T15) keeps the cases of an older suite and only renews what they expect.
"""

import asyncio
import logging
import random
import re
from collections import Counter
from dataclasses import dataclass, field

from jsonschema import Draft202012Validator

from app.core.jobs import working_on
from app.core.llm_client import LLMClient, get_client
from app.core.repository import Repository
from app.core.runner import AdapterFactory, build_adapter, dataset_version
from app.generator import cases as making
from app.generator.seed import (
    DEFAULT_FORBIDDEN, GeneratorError, Seed, discover, in_full, parse_seed,
)
from app.judge.rules import check, classify_error, normalize

logger = logging.getLogger(__name__)

# Q8: per gated metric.
TARGET_PER_METRIC, MINIMUM_PER_METRIC = 100, 50
TOP_UP_ROUNDS = 3
# Under this many groups a metric's interval is coarse (under 10 gives no verdict).
FEW_GROUPS = 30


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
        if not 20 <= self.size <= 1000:
            raise GeneratorError("size must be between 20 and 1000")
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
            if fact is None or old.get("behaviour") != f"states this: {fact.answer}":
                raise GeneratorError("the seed file is not the one this suite was made from")
            values = in_full(old.get("must_contain") or fact.key_facts, fact.answer)
            kept = {k: v for k, v in old.items() if not k.startswith("must_contain")}
            copy["expected"] = kept | making.fact_checks(seed, fact, values)
        copies.append(copy)
    return copies


async def _verify(adapter, batch: list[dict]) -> None:
    """Set `suspect` on every case the app does not pass. Cases that have it
    already, such as the excluded ones of a copied suite, stay as they are."""
    batch = [c for c in batch if "suspect" not in c]

    async def one(case: dict) -> None:
        reply = await adapter.send(case["input"])
        kind = classify_error(reply.error)
        if kind:
            case["suspect"], case["error_kind"] = f"could not be checked: {reply.error}", kind
            return
        failed = [s for s in check(case["expected"], reply.text, reply.latency_ms) if not s.passed]
        case["suspect"] = "; ".join(f"{s.metric}: {s.rationale}" for s in failed) or None

    await asyncio.gather(*(one(c) for c in batch))
    if batch and all(c.get("error_kind") for c in batch):
        raise GeneratorError(f"the app answered none of the cases ({batch[0]['suspect']})")


def metric_counts(cases: list[dict]) -> dict[str, int]:
    """Cases that each gated metric would be measured on."""
    expected = [c["expected"] for c in cases]
    return {
        "availability": len(expected),
        "non_empty": sum(e.get("non_empty", True) for e in expected),
        "contains": sum("must_contain" in e for e in expected),
        "not_contains": sum("must_not_contain" in e for e in expected),
        "language": sum("language" in e for e in expected),
    }


def group_counts(cases: list[dict]) -> dict[str, int]:
    """Independent groups behind each gated metric."""
    keyed = [(c.get("group_key") or f"case:{i}", c["expected"]) for i, c in enumerate(cases)]
    measured = {
        "availability": lambda e: True,
        "non_empty": lambda e: e.get("non_empty", True),
        "contains": lambda e: "must_contain" in e,
        "not_contains": lambda e: "must_not_contain" in e,
        "language": lambda e: "language" in e,
    }
    return {m: len({g for g, e in keyed if wants(e)}) for m, wants in measured.items()}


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
    """Generate into the suite and record the outcome. Returns the metadata."""
    try:
        with working_on(repo, "generation", suite_id):
            metadata = await _generate(repo, suite_id, options, client, adapter_factory)
    except Exception as exc:
        # Only our own messages are stored: others could hold a URL or a key.
        reason = str(exc) if isinstance(exc, GeneratorError) else f"{type(exc).__name__} during generation"
        logger.error("generation of suite %s failed: %s", suite_id, type(exc).__name__)
        try:
            repo.set_suite_generation(suite_id, "failed", reason)
        except Exception as inner:
            logger.error("suite %s: could not store the failure: %s", suite_id, type(inner).__name__)
        raise
    repo.set_suite_generation(suite_id, "done", metadata=metadata)
    return metadata


async def _generate(repo, suite_id, options, client, adapter_factory) -> dict:
    app = repo.get_app(repo.get_suite(suite_id)["app_id"])
    adapter = adapter_factory(app)
    try:
        seed = (parse_seed(options.seed_text) if options.seed_text is not None
                else await discover(adapter))
        forbidden = list(dict.fromkeys(
            [*seed.forbidden, *(app.get("profile") or {}).get("forbidden", []), *DEFAULT_FORBIDDEN]))
        wanted = making.quotas(seed, options.size, options.categories)
        rng = random.Random(options.seed)
        pool = making.Pool()

        calls, gave_up, models = 0, None, set()
        if options.copy_of:
            source = repo.get_suite(options.copy_of)
            if source is None or str(source["app_id"]) != str(app["id"]):
                raise GeneratorError("the suite to copy was not found for this app")
            models.update((source.get("metadata") or {}).get("model") or [])
            pool.cases, wanted = copied_cases(repo.list_cases(options.copy_of), seed), {}
        elif options.use_llm:
            client = client or get_client()
            client.budget.reset_run()
            calls, gave_up = await asyncio.to_thread(
                making.llm_fill, client, seed, wanted, pool, forbidden, options.seed,
                options.max_llm_calls, models)
        have = Counter(c["category"] for c in pool.cases)
        for category, count in wanted.items():
            making.template_cases(seed, category, count - have[category], pool, forbidden, rng)
        await _verify(adapter, pool.cases)

        # Replace suspects with template cases until each metric has enough.
        for _ in range(TOP_UP_ROUNDS):
            good = [c for c in pool.cases if not c["suspect"]]
            short = max(TARGET_PER_METRIC - metric_counts(good)["contains"],
                        min(options.size, 200) - len(good))
            if short <= 0:
                break
            before = len(pool.cases)
            keyed = [c for c in ("grounded", "consistency", "multilingual") if c in wanted]
            # Only facts the app has been seen to answer.
            passing = {t for c in good for t in c["tags"][1:]}
            for category in keyed:
                making.template_cases(seed, category, short // len(keyed) + 5, pool, forbidden,
                                      rng, only=passing)
            if len(pool.cases) == before:
                break
            await _verify(adapter, pool.cases[before:])
    finally:
        await adapter.aclose()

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

    counts = metric_counts(included)
    warnings = [
        f"only {n} cases for '{metric}' ({'below the minimum of ' + str(MINIMUM_PER_METRIC) if n < MINIMUM_PER_METRIC else 'target ' + str(TARGET_PER_METRIC)})"
        for metric, n in counts.items() if n < TARGET_PER_METRIC
    ]
    groups = group_counts(included)
    warnings += [
        f"only {n} independent groups for '{metric}' (under {FEW_GROUPS}): add more facts "
        "to the seed file" + (", or no verdict is possible" if n < 10 else "")
        for metric, n in groups.items() if n < FEW_GROUPS
    ]
    vague = [values for c in included if (values := c["expected"].get("must_contain"))
             and all(re.fullmatch(r"\d{1,2}", normalize(v)) for v in values)]
    if vague:
        warnings.append(f"{len(vague)} cases ask only for a short number whose unit is not known, "
                        f"which other answers may hold too: {sorted({v for vs in vague for v in vs})}")
    if gave_up:
        warnings.append(f"an LLM batch failed ({gave_up}, {calls} tried); templates filled the gap")
    sources = Counter(c["tags"][0] for c in pool.cases)
    path = "llm+template" if sources["llm"] and sources["template"] else next(iter(sources), "none")
    suspects = [c for c in pool.cases if c["suspect"]]
    metadata = {
        "generator": "app.generator", "path": path, "prompt_version": making.PROMPT_VERSION,
        "model": sorted(models) or None, "seed": options.seed,
        "llm_calls": calls, "seed_source": seed.source, "languages": seed.languages,
        "dataset_version": dataset_version(
            [c for c in repo.list_cases(suite_id) if not c.get("excluded")]),
        "generated": len(pool.cases), "included": len(included), "suspect": len(suspects),
        "cases_from": dict(sources), "metric_counts": counts, "group_counts": groups,
        "warnings": warnings,
        **({"copied_from": options.copy_of} if options.copy_of else {}),
    }
    metadata["review"] = review(metadata, included, suspects, options.seed)
    return metadata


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
