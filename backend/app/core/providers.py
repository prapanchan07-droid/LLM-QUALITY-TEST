"""LLM providers behind one interface. To add one: subclass Provider and
register it in PROVIDERS, then list it in models.yaml."""

import json
import re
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


@dataclass(frozen=True)
class Reply:
    text: str
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None


class ProviderError(Exception):
    def __init__(
        self, message: str, *, retryable: bool = True, retry_after: float | None = None
    ):
        super().__init__(message)
        self.retryable = retryable
        self.retry_after = retry_after


class Provider(ABC):
    name: str

    def __init__(
        self,
        models: dict[str, str],
        requests_per_minute: int,
        requests_per_day: int | None = None,
        api_key: str | None = None,
    ):
        self.models = models
        self.requests_per_minute = requests_per_minute
        self.requests_per_day = requests_per_day
        self._api_key = api_key

    @property
    def available(self) -> bool:
        return bool(self._api_key)

    @abstractmethod
    def generate(self, request: Request) -> Reply:
        """Make exactly one request. Raise ProviderError on failure."""


def _schema_instruction(schema: dict) -> str:
    return "Reply with only a JSON value matching this JSON Schema:\n" + json.dumps(schema)


def _quota(response: httpx.Response) -> tuple[str, float | None]:
    """Which quota a Google 429 names, and the wait it asks for. Only the
    quota's id, its number and the delay are taken from the body."""
    names, delay = [], None
    try:
        for detail in response.json()["error"]["details"]:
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
    try:
        response = httpx.post(url, headers=headers, json=body, timeout=120)
    except httpx.HTTPError as exc:
        raise ProviderError(f"{name}: {type(exc).__name__}") from None
    status = response.status_code
    if status != 200:
        try:
            retry_after = float(response.headers.get("retry-after", ""))
        except ValueError:
            retry_after = None
        quota = ""
        if status == 429:
            quota, delay = _quota(response)
            retry_after = delay if retry_after is None else retry_after
        raise ProviderError(
            f"{name}: HTTP {status}{quota}",
            retryable=status in (408, 429) or status >= 500,
            retry_after=retry_after,
        )
    try:
        return response.json()
    except ValueError:
        raise ProviderError(f"{name}: response was not JSON") from None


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
        }
        if request.seed is not None:
            body["seed"] = request.seed
        if request.json_schema is not None:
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


PROVIDERS: dict[str, type[Provider]] = {
    p.name: p for p in (GeminiProvider, GroqProvider, OpenRouterProvider)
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
    ):
        models = {"judge": f"{name}-judge", "generate": f"{name}-generate"}
        super().__init__(models, requests_per_minute, requests_per_day, api_key="fake")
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
