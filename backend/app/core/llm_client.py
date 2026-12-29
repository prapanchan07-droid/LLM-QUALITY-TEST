"""The single route for every platform LLM call (FR-24, FR-25, NFR-4).

    from app.core.llm_client import complete
    result = complete("...", json_schema={...}, purpose="judge")

Order of work: cache, then each provider of the purpose in turn (budget check,
rate limit, request, backoff on failure). `order` in models.yaml says which
providers serve a purpose. A paid provider is used only when a caller names it,
never as a fallback, and stops at its spending cap. Only synthetic or public data
may be sent (NFR-11).
"""

import hashlib
import json
import logging
import os
import sqlite3
import tempfile
import threading
import time
from collections import deque
from collections.abc import Callable
from contextlib import closing
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml
from jsonschema import ValidationError
from jsonschema.validators import validator_for

from app.config import get_settings
from app.core.providers import PROVIDERS, Provider, ProviderError, Reply, Request

logger = logging.getLogger(__name__)

CONFIG_PATH = Path(__file__).with_name("models.yaml")
CACHE_DIR = Path(__file__).resolve().parents[2] / ".llm_cache"

Purpose = Literal["judge", "generate"]


class LLMError(Exception):
    pass


class BudgetExceeded(LLMError):
    pass


class AllProvidersFailed(LLMError):
    pass


class InvalidJSON(LLMError):
    pass


class NotCached(LLMError):
    pass


class ModelRefused(LLMError):
    """The model would not answer this text. The next text may be answered."""


@dataclass(frozen=True)
class LLMResult:
    text: str
    data: Any  # parsed JSON when json_schema was given, else None
    provider: str
    model: str
    temperature: float
    input_tokens: int | None
    output_tokens: int | None
    cached: bool


class Budget:
    """Caps on requests. Daily counts (UTC) persist in SQLite; the run count
    lives as long as this object, or until reset_run()."""

    def __init__(
        self,
        path: Path,
        per_run: int,
        per_day: int,
        today: Callable[[], str] = lambda: datetime.now(timezone.utc).date().isoformat(),
    ):
        self.path, self.per_run, self.per_day = path, per_run, per_day
        self._today = today
        self.run_count = 0
        self._lock = threading.Lock()
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db:
            db.execute(
                "create table if not exists calls "
                "(day text, provider text, n integer, primary key (day, provider))"
            )
            db.execute("create table if not exists spend (provider text primary key, usd real)")

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=30, isolation_level=None)

    def reset_run(self) -> None:
        self.run_count = 0

    def spent_usd(self, provider: str) -> float:
        with closing(self._connect()) as db:
            row = db.execute("select usd from spend where provider = ?", (provider,)).fetchone()
        return row[0] if row else 0.0

    def reserve_usd(self, provider: str, most: float, cap: float) -> None:
        """Set money aside for a request before it is sent, at its highest possible
        price. BudgetExceeded if that could pass the cap. The total is kept for
        good: it is not reset each day."""
        with self._lock, closing(self._connect()) as db:
            db.execute("begin immediate")  # atomic across processes
            row = db.execute("select usd from spend where provider = ?", (provider,)).fetchone()
            spent = row[0] if row else 0.0
            if spent + most > cap:
                db.execute("rollback")
                raise BudgetExceeded(
                    f"{provider}: spending cap of ${cap:.2f} reached (${spent:.2f} used, and the next "
                    f"request could cost ${most:.2f}). Raise spend_cap_usd in models.yaml to go on")
            db.execute("insert into spend values (?, ?) on conflict (provider) do update set usd = usd + ?",
                       (provider, most, most))
            db.execute("commit")

    def settle_usd(self, provider: str, reserved: float, actual: float) -> None:
        """Replace a reservation by what the request cost."""
        with self._lock, closing(self._connect()) as db:
            db.execute("update spend set usd = max(0, usd + ?) where provider = ?", (actual - reserved, provider))

    def spend(self, provider: str, provider_per_day: int | None = None) -> bool:
        """Count one request. False if this provider's daily cap is used up;
        BudgetExceeded if the overall run or day cap is."""
        with self._lock, closing(self._connect()) as db:
            if self.run_count >= self.per_run:
                raise BudgetExceeded(f"run budget of {self.per_run} requests used up")
            day = self._today()
            db.execute("begin immediate")  # atomic across processes
            rows = dict(
                db.execute("select provider, n from calls where day = ?", (day,))
            )
            if sum(rows.values()) >= self.per_day:
                db.execute("rollback")
                raise BudgetExceeded(f"daily budget of {self.per_day} requests used up")
            if provider_per_day is not None and rows.get(provider, 0) >= provider_per_day:
                db.execute("rollback")
                return False
            db.execute(
                "insert into calls values (?, ?, 1) "
                "on conflict (day, provider) do update set n = n + 1",
                (day, provider),
            )
            db.execute("commit")
            self.run_count += 1
            return True


class RateLimiter:
    """At most `rpm` requests in any 60 seconds, within this process."""

    def __init__(
        self, rpm: int, clock: Callable[[], float], sleep: Callable[[float], None]
    ):
        self.rpm, self._clock, self._sleep = rpm, clock, sleep
        self._sent: deque[float] = deque()
        self._lock = threading.Lock()

    def acquire(self) -> None:
        with self._lock:
            while True:
                now = self._clock()
                while self._sent and now - self._sent[0] >= 60:
                    self._sent.popleft()
                if len(self._sent) < self.rpm:
                    self._sent.append(now)
                    return
                self._sleep(60 - (now - self._sent[0]))


class TokenLimiter:
    """Keeps a provider's requests under its tokens per minute. A request needs as
    many free tokens as its prompt and the longest allowed answer have."""

    def __init__(
        self, per_minute: int, clock: Callable[[], float], sleep: Callable[[float], None]
    ):
        self.per_minute, self._clock, self._sleep = per_minute, clock, sleep
        self._used, self._at = 0.0, clock()
        self._lock = threading.Lock()

    def _level(self) -> float:
        """Tokens that still count. They run out evenly over a minute."""
        now = self._clock()
        self._used = max(0.0, self._used - (now - self._at) * self.per_minute / 60)
        self._at = now
        return self._used

    def acquire(self, needed: int) -> None:
        with self._lock:
            over = self._level() + min(needed, self.per_minute) - self.per_minute
            if over > 0:
                self._sleep(over * 60 / self.per_minute)

    def spent(self, tokens: int) -> None:
        with self._lock:
            self._used = self._level() + tokens


def _parse_json(text: str, schema: dict) -> Any:
    body = text.strip()
    if body.startswith("```"):
        body = body.split("\n", 1)[-1].rsplit("```", 1)[0]
    data = json.loads(body)
    validator_for(schema)(schema).validate(data)
    return data


class LLMClient:
    def __init__(
        self,
        providers: list[Provider],
        budget: Budget,
        cache_dir: Path,
        temperature: dict[str, float] | None = None,
        max_retries: int = 2,
        base_delay_s: float = 1.0,
        max_delay_s: float = 30.0,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        order: dict[str, list[str]] | None = None,
    ):
        """`order` names the providers of a purpose; without it, all of
        `providers` serve it, in their own order."""
        self.providers = providers
        self.order = order or {}
        self.budget = budget
        self.cache_dir = cache_dir
        self.temperature = temperature or {"judge": 0.0, "generate": 0.7}
        self.max_retries = max_retries
        self.base_delay_s, self.max_delay_s = base_delay_s, max_delay_s
        self._sleep = sleep
        self._limiters = {
            p.name: RateLimiter(p.requests_per_minute, clock, sleep) for p in providers
        }
        self._tokens = {
            p.name: TokenLimiter(p.tokens_per_minute, clock, sleep)
            for p in providers if p.tokens_per_minute
        }

    def _providers_for(self, purpose: str, named: str | None = None) -> list[Provider]:
        by_name = {p.name: p for p in self.providers}
        if named is not None:
            if named not in by_name:
                raise ValueError(f"unknown provider: {named}")
            if purpose not in by_name[named].purposes:
                raise ValueError(f"{named} is not used to {purpose}")
            return [by_name[named]]
        chosen = self.providers if purpose not in self.order else [
            by_name[name] for name in self.order[purpose] if name in by_name]
        # A paid provider, and one that asks for its own consent, only ever on request.
        return [p for p in chosen if not p.paid and not p.only_named and purpose in p.purposes]

    def serving(self, purpose: Purpose) -> list[dict]:
        """The providers that a request of this purpose may go to, in their order."""
        return [{"name": p.name, "model": p.models[purpose], "ready": p.available}
                for p in self._providers_for(purpose)]

    def ready(self, provider: str) -> bool:
        """Whether this provider is set up and has a key."""
        return any(p.name == provider and p.available for p in self.providers)

    def complete(
        self,
        prompt: str,
        system: str | None = None,
        json_schema: dict | None = None,
        purpose: Purpose = "judge",
        seed: int | None = None,
        variant: str | None = None,
        cached_only: bool = False,
        temperature: float | None = None,
        effort: str | None = None,
        provider: str | None = None,
        store: bool = True,
    ) -> LLMResult:
        """`variant` only separates cache entries, e.g. for a second judge.
        `cached_only` raises NotCached instead of sending a request.
        `temperature` replaces that of the purpose, and `effort` says how much a
        reasoning model may think. Both are not part of the cache key.
        `provider` asks that one provider and no other, with a cache of its own.
        `store=False` neither reads nor writes the cache: for text that must not
        be kept on disk."""
        if purpose not in ("judge", "generate"):
            raise ValueError(f"unknown purpose: {purpose}")
        if json_schema is not None:
            validator_for(json_schema).check_schema(json_schema)

        providers = self._providers_for(purpose, provider)
        own = [f"{provider}:{providers[0].models[purpose]}"] if provider else []
        path = self._cache_path(
            prompt, system, json_schema, seed, *([variant] if variant else []), *own
        )
        cached = self._read_cache(path) if store else None
        # A provider that no longer serves this purpose must not answer from the cache.
        if cached and cached.provider in {p.name for p in providers}:
            return cached
        if cached_only:
            raise NotCached("no stored reply")

        failures, refused = [], False
        for provider in providers:
            if not provider.available:
                failures.append(f"{provider.name}: no API key")
                continue
            request = Request(
                prompt=prompt,
                model=provider.models[purpose],
                system=system,
                json_schema=json_schema,
                seed=seed,
                temperature=self.temperature[purpose] if temperature is None else temperature,
                effort=effort,
            )
            try:
                result = self._ask(provider, request)
            except ProviderError as exc:
                logger.warning("LLM provider failed, trying next: %s", exc)
                failures.append(str(exc))
                refused = refused or exc.refused
                continue
            if store:
                self._write_cache(path, result)
            return result
        if refused:
            raise ModelRefused("; ".join(failures))
        raise AllProvidersFailed("; ".join(failures) or "no providers configured")

    def _ask(self, provider: Provider, request: Request) -> LLMResult:
        """One provider, including the single retry on invalid JSON."""
        for attempt in range(2):
            reply = self._call(provider, request)
            data = None
            if request.json_schema is not None:
                try:
                    data = _parse_json(reply.text, request.json_schema)
                except (json.JSONDecodeError, ValidationError) as exc:
                    if attempt == 0:
                        continue
                    raise InvalidJSON(
                        f"{provider.name}: invalid JSON twice ({type(exc).__name__})"
                    ) from None
            return LLMResult(
                text=reply.text,
                data=data,
                provider=provider.name,
                model=reply.model,
                temperature=request.temperature,
                input_tokens=reply.input_tokens,
                output_tokens=reply.output_tokens,
                cached=False,
            )

    def _call(self, provider: Provider, request: Request) -> Reply:
        """Request with backoff. Every attempt counts against the budget."""
        tokens = self._tokens.get(provider.name)
        booked = request.prompt_tokens + provider.output_tokens(request)
        for attempt in range(self.max_retries + 1):
            reserved = self._reserve(provider, request)
            try:
                if not self.budget.spend(provider.name, provider.requests_per_day):
                    raise ProviderError(f"{provider.name}: daily cap reached")
            except (BudgetExceeded, ProviderError):
                self._settle(provider, reserved, 0.0)
                raise
            self._limiters[provider.name].acquire()
            if tokens:
                tokens.acquire(booked)
            try:
                reply = provider.generate(request)
                if reply.input_tokens is not None and reply.output_tokens is not None:
                    self._settle(provider, reserved, self._cost(provider, request.model,
                                                                reply.input_tokens, reply.output_tokens))
                if tokens:
                    tokens.spent((reply.input_tokens or 0) + (reply.output_tokens or 0) or booked)
                return reply
            except ProviderError as exc:
                if exc.usage:
                    self._settle(provider, reserved, self._cost(provider, request.model, *exc.usage))
                elif not exc.may_be_billed:  # refused at the door: nothing was charged
                    self._settle(provider, reserved, 0.0)
                if exc.broken:  # maybe cut off, because the model thought for too long
                    request = replace(request, effort="low")
                    if tokens:
                        tokens.spent(booked)
                delay = exc.retry_after
                if delay is None:
                    delay = min(self.base_delay_s * 2**attempt, self.max_delay_s)
                if (
                    not exc.retryable
                    or attempt == self.max_retries
                    or delay > self.max_delay_s
                ):
                    raise
                self._sleep(delay)

    def _cost(self, provider: Provider, model: str, input_tokens: int, output_tokens: int) -> float:
        return provider.cost_usd(model, input_tokens, output_tokens) if provider.paid else 0.0

    def _reserve(self, provider: Provider, request: Request) -> float:
        """The highest price of one request, set aside before it is sent. The
        prompt is counted half as large again as the free providers need."""
        if not provider.paid:
            return 0.0
        most = self._cost(provider, request.model, request.prompt_tokens * 3 // 2,
                          provider.output_tokens(request))
        self.budget.reserve_usd(provider.name, most, provider.spend_cap_usd)
        return most

    def _settle(self, provider: Provider, reserved: float, actual: float) -> None:
        if provider.paid:
            self.budget.settle_usd(provider.name, reserved, actual)

    def _cache_path(self, *key: Any) -> Path:
        digest = hashlib.sha256(json.dumps(key, sort_keys=True).encode()).hexdigest()
        return self.cache_dir / f"{digest}.json"

    def _read_cache(self, path: Path) -> LLMResult | None:
        try:
            stored = json.loads(path.read_text(encoding="utf-8"))
            return replace(LLMResult(**stored), cached=True)
        except (OSError, ValueError, TypeError):
            return None  # missing or damaged: treat as a miss

    def _write_cache(self, path: Path, result: LLMResult) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        handle, temp = tempfile.mkstemp(dir=self.cache_dir, suffix=".tmp")
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            json.dump(asdict(result), file)
        os.replace(temp, path)


def build_client(config_path: Path = CONFIG_PATH, cache_dir: Path = CACHE_DIR) -> LLMClient:
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    settings = get_settings()
    keys = {
        "gemini": settings.gemini_api_key,
        "groq": settings.groq_api_key,
        "openrouter": settings.openrouter_api_key,
        "claude": settings.qe_anthropic_key,
        "nvidia": settings.nvidia_api_key,
    }
    providers = []
    for entry in config["providers"]:
        entry = dict(entry)
        name = entry.pop("name")
        key = keys.get(name)
        providers.append(
            PROVIDERS[name](api_key=key.get_secret_value() if key else None, **entry)
        )
    unknown = {n for names in config["order"].values() for n in names} - {
        p.name for p in providers}
    if unknown:
        raise ValueError(f"models.yaml: order names unknown provider(s) {sorted(unknown)}")
    budget = Budget(
        cache_dir / "budget.sqlite",
        per_run=config["budget"]["max_calls_per_run"],
        per_day=config["budget"]["max_calls_per_day"],
    )
    return LLMClient(
        providers,
        budget,
        cache_dir,
        temperature=config["temperature"],
        order=config["order"],
        **config["retry"],
    )


@lru_cache
def get_client() -> LLMClient:
    return build_client()


def complete(
    prompt: str,
    system: str | None = None,
    json_schema: dict | None = None,
    purpose: Purpose = "judge",
    seed: int | None = None,
    variant: str | None = None,
) -> LLMResult:
    return get_client().complete(prompt, system, json_schema, purpose, seed, variant)
