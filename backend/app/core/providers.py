"""LLM providers behind one interface. To add one: subclass Provider and
register it in PROVIDERS, then list it in models.yaml."""

import json
import re
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass

import httpx


@dataclass(frozen=True)
class Request:
    prompt: str
    model: str
    system: str | None = None
    json_schema: dict | None = None
    seed: int | None = None
    temperature: float = 0.0
    effort: str | None = None  # how much a reasoning model may think: low, medium or high

    @property
    def prompt_tokens(self) -> int:
        """Rather too many: about 3 bytes for a token."""
        sent = (self.prompt, self.system or "", json.dumps(self.json_schema or ""))
        return sum(len(text.encode()) for text in sent) // 3


@dataclass(frozen=True)
class Reply:
    text: str
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None


class ProviderError(Exception):
    def __init__(
        self, message: str, *, retryable: bool = True, retry_after: float | None = None, broken: bool = False,
        usage: tuple[int, int] | None = None, may_be_billed: bool = False, refused: bool = False,
    ):
        super().__init__(message)
        self.retryable = retryable
        self.retry_after = retry_after
        self.broken = broken  # the model did answer, but with JSON that is wrong or cut off
        # For a paid provider: the tokens that the failed request used, or that
        # nobody knows whether it was charged (no answer came).
        self.usage = usage
        self.may_be_billed = may_be_billed
        self.refused = refused  # the model would not answer this text


class Provider(ABC):
    name: str
    # A paid provider costs money for each request. It is never used unless a
    # caller names it, and it has a spending cap (llm_client).
    paid = False
    spend_cap_usd: float | None = None
    # Never used unless a caller names it, though it costs nothing.
    only_named = False
    purposes: tuple[str, ...] = ("judge", "generate")

    def __init__(
        self,
        models: dict[str, str],
        requests_per_minute: int,
        requests_per_day: int | None = None,
        api_key: str | None = None,
        tokens_per_minute: int | None = None,
        max_output_tokens: int | None = None,
    ):
        self.models = models
        self.requests_per_minute = requests_per_minute
        self.requests_per_day = requests_per_day
        self.tokens_per_minute = tokens_per_minute
        self.max_output_tokens = max_output_tokens
        self._api_key = api_key

    def output_tokens(self, request: Request) -> int:
        """The most an answer may have: what fits in a minute next to the prompt."""
        most = self.max_output_tokens or 3000
        return max(500, min(most, (self.tokens_per_minute or 10**6) - request.prompt_tokens))

    @property
    def available(self) -> bool:
        return bool(self._api_key)

    @abstractmethod
    def generate(self, request: Request) -> Reply:
        """Make exactly one request. Raise ProviderError on failure."""


def _schema_instruction(schema: dict) -> str:
    return "Reply with only a JSON value matching this JSON Schema:\n" + json.dumps(schema)


# For a whole answer. OpenRouter sends blanks while it waits for a model, so a
# limit between two bytes alone would let a request hang for ever.
TIMEOUT_S = 120


def _quota(body: object) -> tuple[str, float | None]:
    """Which quota a Google 429 names, and the wait it asks for. Only the
    quota's id, its number and the delay are taken from the body."""
    names, delay = [], None
    try:
        for detail in body["error"]["details"]:
            for violation in detail.get("violations", []):
                quota = re.fullmatch(r"[\w-]{1,100}", str(violation.get("quotaId", "")))
                value = re.fullmatch(r"\d{1,12}", str(violation.get("quotaValue", "")))
                if quota:
                    names.append(quota[0] + (f"={value[0]}" if value else ""))
            wait = re.fullmatch(r"(\d+(?:\.\d+)?)s", str(detail.get("retryDelay", "")))
            if wait:
                delay = float(wait[1])
    except (ValueError, KeyError, TypeError, AttributeError):
        pass  # not Google's error format
    return (f" ({', '.join(dict.fromkeys(names))})" if names else ""), delay


def _post(name: str, url: str, headers: dict, body: dict) -> dict:
    # Error messages carry no headers or bodies, so keys cannot leak into logs.
    ends, content = time.monotonic() + TIMEOUT_S, b""
    try:
        with httpx.stream("POST", url, headers=headers, json=body, timeout=TIMEOUT_S) as response:
            for part in response.iter_bytes():
                content += part
                if time.monotonic() > ends:
                    raise ProviderError(f"{name}: no answer within {TIMEOUT_S} s", retryable=False)
    except httpx.HTTPError as exc:
        raise ProviderError(f"{name}: {type(exc).__name__}") from None
    try:
        data = json.loads(content)
    except ValueError:
        data = None
    status = response.status_code
    if status != 200:
        try:
            retry_after = float(response.headers.get("retry-after", ""))
        except ValueError:
            retry_after = None
        # Groq's answer if the model itself wrote broken JSON: the next try can be right.
        error = data.get("error") if isinstance(data, dict) else None
        broken = isinstance(error, dict) and error.get("code") == "json_validate_failed"
        quota = ""
        if status == 429:
            quota, delay = _quota(data)
            retry_after = delay if retry_after is None else retry_after
        raise ProviderError(
            f"{name}: HTTP {status}{' (the model wrote broken JSON)' if broken else quota}",
            retryable=broken or status in (408, 429) or status >= 500,
            retry_after=retry_after,
            broken=broken,
        )
    if data is None:
        raise ProviderError(f"{name}: response was not JSON")
    return data


class GeminiProvider(Provider):
    name = "gemini"
    base_url = "https://generativelanguage.googleapis.com/v1beta/models"

    def generate(self, request: Request) -> Reply:
        config: dict = {"temperature": request.temperature}
        if request.seed is not None:
            config["seed"] = request.seed
        if request.json_schema is not None:
            config["responseMimeType"] = "application/json"
            config["responseJsonSchema"] = request.json_schema
        body: dict = {
            "contents": [{"role": "user", "parts": [{"text": request.prompt}]}],
            "generationConfig": config,
        }
        if request.system:
            body["systemInstruction"] = {"parts": [{"text": request.system}]}
        data = _post(
            self.name,
            f"{self.base_url}/{request.model}:generateContent",
            {"x-goog-api-key": self._api_key},
            body,
        )
        try:
            parts = data["candidates"][0]["content"]["parts"]
            text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        except (KeyError, IndexError, TypeError):
            raise ProviderError("gemini: no text in response", retryable=False) from None
        usage = data.get("usageMetadata", {})
        return Reply(
            text,
            data.get("modelVersion", request.model),
            usage.get("promptTokenCount"),
            usage.get("candidatesTokenCount"),
        )


class OpenAICompatibleProvider(Provider):
    url: str
    # Whether the service takes `response_format` and `seed`. Without the first, the
    # schema is only asked for in the prompt; the client checks the JSON either way.
    json_mode = True
    takes_seed = True

    def options(self, request: Request) -> dict:
        return {}

    def generate(self, request: Request) -> Reply:
        system = request.system or ""
        if request.json_schema is not None:
            system = f"{system}\n\n{_schema_instruction(request.json_schema)}".strip()
        messages = [{"role": "system", "content": system}] if system else []
        messages.append({"role": "user", "content": request.prompt})
        body: dict = {
            "model": request.model,
            "messages": messages,
            "temperature": request.temperature,
            **self.options(request),
        }
        if request.seed is not None and self.takes_seed:
            body["seed"] = request.seed
        if request.json_schema is not None and self.json_mode:
            body["response_format"] = {"type": "json_object"}
        data = _post(
            self.name, self.url, {"Authorization": f"Bearer {self._api_key}"}, body
        )
        try:
            text = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            text = None
        if text is None:
            raise ProviderError(f"{self.name}: no text in response")
        usage = data.get("usage") or {}
        return Reply(
            text,
            data.get("model", request.model),
            usage.get("prompt_tokens"),
            usage.get("completion_tokens"),
        )


class GroqProvider(OpenAICompatibleProvider):
    name = "groq"
    url = "https://api.groq.com/openai/v1/chat/completions"

    def options(self, request: Request) -> dict:
        """Without a limit of our own, an answer ended after 3,072 tokens, hidden
        thoughts included, and JSON that stops in the middle is an HTTP 400."""
        thinks = request.effort and "gpt-oss" in request.model
        return {"max_completion_tokens": self.output_tokens(request),
                **({"reasoning_effort": request.effort} if thinks else {})}


class OpenRouterProvider(OpenAICompatibleProvider):
    name = "openrouter"
    url = "https://openrouter.ai/api/v1/chat/completions"

    def __init__(self, models: dict[str, str], *args, **kwargs):
        paid = [
            m for m in models.values()
            if m != "openrouter/free" and not m.endswith(":free")
        ]
        if paid:
            raise ValueError(f"OpenRouter models must be free, got: {paid}")
        super().__init__(models, *args, **kwargs)



class ClaudeProvider(Provider):
    """Claude, through Anthropic's SDK. Paid: used only when named. Current
    models take no temperature and no seed, so two answers can differ."""

    name = "claude"
    paid = True
    base_url = "https://api.anthropic.com"

    def __init__(
        self,
        models: dict[str, str],
        requests_per_minute: int,
        requests_per_day: int | None = None,
        api_key: str | None = None,
        tokens_per_minute: int | None = None,
        max_output_tokens: int | None = None,
        *,
        prices_usd_per_mtok: dict[str, list[float]],
        spend_cap_usd: float,
        effort: str = "medium",
        http_client=None,
    ):
        super().__init__(models, requests_per_minute, requests_per_day, api_key,
                         tokens_per_minute, max_output_tokens)
        unpriced = sorted(set(models.values()) - set(prices_usd_per_mtok))
        if unpriced:  # without a price there is no cap
            raise ValueError(f"claude: no price for {unpriced}")
        self.prices = prices_usd_per_mtok
        self.spend_cap_usd = float(spend_cap_usd)
        self.effort = effort
        self._http_client = http_client

    def cost_usd(self, model: str, input_tokens: int, output_tokens: int) -> float:
        input_price, output_price = self.prices[model]
        return (input_tokens * input_price + output_tokens * output_price) / 1_000_000

    def generate(self, request: Request) -> Reply:
        try:  # imported here, so that the platform runs without it until it is used
            import anthropic
        except ImportError:
            raise ProviderError("claude: the anthropic package is not installed "
                                "(pip install -r backend/requirements.txt)", retryable=False) from None
        output_config: dict = {"effort": request.effort or self.effort}
        if request.json_schema is not None:
            # Claude's schemas know no limits on numbers or lengths. llm_client checks them.
            output_config["format"] = {"type": "json_schema",
                                       "schema": anthropic.transform_schema(request.json_schema)}
        params: dict = {
            "model": request.model,
            "max_tokens": self.output_tokens(request),
            "messages": [{"role": "user", "content": request.prompt}],
            "output_config": output_config,
        }
        if request.system:
            params["system"] = request.system
        # The address is given, so that no environment variable can change it. The
        # SDK does not retry: llm_client counts and pays for every attempt.
        client = anthropic.Anthropic(api_key=self._api_key, base_url=self.base_url, max_retries=0,
                                     timeout=TIMEOUT_S, http_client=self._http_client)
        try:
            message = client.messages.create(**params)
        except anthropic.APIStatusError as exc:
            status = exc.status_code
            try:
                retry_after = float(exc.response.headers.get("retry-after", ""))
            except ValueError:
                retry_after = None
            # Never the body of the answer: it may repeat what was sent.
            raise ProviderError(f"claude: HTTP {status}", retryable=status in (408, 409, 429) or status >= 500,
                                retry_after=retry_after) from None
        except anthropic.AnthropicError as exc:  # no connection, a timeout, an unreadable answer
            raise ProviderError(f"claude: {type(exc).__name__}", may_be_billed=True) from None

        usage = message.usage
        used = (usage.input_tokens + (usage.cache_creation_input_tokens or 0) + (usage.cache_read_input_tokens or 0),
                usage.output_tokens)
        stop = message.stop_reason
        if stop == "refusal":
            raise ProviderError("claude: refused to answer", retryable=False, usage=used, refused=True)
        if stop == "max_tokens":
            raise ProviderError("claude: the answer was cut off at max_tokens", broken=True, usage=used)
        if stop not in ("end_turn", "stop_sequence"):
            raise ProviderError(f"claude: stopped with {stop}", broken=True, usage=used)
        text = "".join(block.text for block in message.content if block.type == "text")
        return Reply(text, message.model, *used)


class NvidiaProvider(OpenAICompatibleProvider):
    """build.nvidia.com (docs/REPO_ANALYSIS.md, section 8). Its terms are for trial
    use: they keep and train on what is sent, and rule out production. So it is off
    without a key, used only when a caller names it, never a judge, and may get
    synthetic or public text only. Not tried against the real service yet."""

    name = "nvidia"
    url = "https://integrate.api.nvidia.com/v1/chat/completions"
    only_named = True
    purposes = ("generate",)
    json_mode = False  # not listed by the service, which refuses fields it does not know
    takes_seed = False

    def options(self, request: Request) -> dict:
        return {"max_tokens": self.output_tokens(request)}


PROVIDERS: dict[str, type[Provider]] = {
    p.name: p for p in (GeminiProvider, GroqProvider, OpenRouterProvider, ClaudeProvider, NvidiaProvider)
}


class FakeProvider(Provider):
    """Scripted provider for tests. Each call consumes the next item of `replies`:
    a string is returned as the reply, an exception is raised."""

    def __init__(
        self,
        replies: list | None = None,
        name: str = "fake",
        requests_per_minute: int = 1000,
        requests_per_day: int | None = None,
        tokens_per_minute: int | None = None,
    ):
        models = {"judge": f"{name}-judge", "generate": f"{name}-generate"}
        super().__init__(models, requests_per_minute, requests_per_day, "fake", tokens_per_minute)
        self.name = name
        self.replies = list(replies or [])
        self.calls: list[Request] = []

    @staticmethod
    def rate_limited(retry_after: float | None = None) -> ProviderError:
        return ProviderError("fake: HTTP 429", retry_after=retry_after)

    def generate(self, request: Request) -> Reply:
        self.calls.append(request)
        if not self.replies:
            raise AssertionError(f"{self.name}: no scripted reply left")
        item = self.replies.pop(0)
        if isinstance(item, Exception):
            raise item
        return Reply(item, request.model, 1, 1)
