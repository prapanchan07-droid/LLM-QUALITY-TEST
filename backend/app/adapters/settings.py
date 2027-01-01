"""How to talk to an app: its connection settings, in `apps.profile["http"]` (T17).

Every default is how all apps were called before T17. The API returns these
settings, so they must not hold a secret. The key comes from the environment only.
"""

import json
import re
from typing import Any, Literal

from pydantic import (
    BaseModel, ConfigDict, Field, HttpUrl, ValidationError, field_validator, model_validator,
)

from app.adapters.secret_names import SECRET_NAME
from app.repo_analysis.masking import holds_secret

# case_input key -> request field, and result part -> dotted path in the reply.
DEFAULT_REQUEST_MAP = {"message": "message", "language": "language"}
DEFAULT_RESPONSE_MAP = {"reply": "reply", "debug": "debug"}
# `sources` is the text that the app had retrieved for its reply. Without it, that
# is `retrieved_chunks` in `debug`. `tool_calls` is the list of the tools that the
# reply called; without it, `tool_calls` in `debug`.
RESPONSE_PARTS = {*DEFAULT_RESPONSE_MAP, "sources", "tool_calls"}

PLACEHOLDERS = {"question": "message", "language": "language"}  # -> case_input key
_PLACEHOLDER = re.compile(r"\{\{\s*(\w*)\s*\}\}")
# An item of a list in the body that stands for the earlier turns of a
# conversation (T47). It becomes one {"role", "content"} entry per turn.
HISTORY = "history"
_HISTORY_ITEM = re.compile(r"\{\{\s*history\s*\}\}")
NO_HISTORY = ("the suite has conversations, and the chatbot's message template has no {{history}} "
              "item for the earlier turns, so they cannot be sent")
MAX_BODY_CHARS = 20_000

_HEADER_NAME = re.compile(r"[A-Za-z0-9!#$%&'*+.^_`|~-]{1,100}")
# The HTTP client sets these itself.
_CLIENT_HEADERS = {"host", "content-length", "content-type", "transfer-encoding", "connection"}


def _printable(text: str) -> bool:
    return text.isascii() and text.isprintable()


def _header_name(name: str) -> str:
    if not _HEADER_NAME.fullmatch(name):
        raise ValueError("not a valid header name")
    if name.lower() in _CLIENT_HEADERS:
        raise ValueError(f"{name} is set by the platform")
    return name


def _is_history(value: Any) -> bool:
    return isinstance(value, str) and bool(_HISTORY_ITEM.fullmatch(value))


def _misplaced_history(template: Any) -> bool:
    if isinstance(template, str):
        return bool(_HISTORY_ITEM.search(template))
    if isinstance(template, dict):
        return any(_misplaced_history(part) for pair in template.items() for part in pair)
    if isinstance(template, list):
        return any(_misplaced_history(value) for value in template if not _is_history(value))
    return False


def takes_history(template: Any) -> bool:
    """Whether the body of a request has a place for earlier turns."""
    if isinstance(template, dict):
        return any(takes_history(value) for value in template.values())
    if isinstance(template, list):
        return any(_is_history(value) or takes_history(value) for value in template)
    return False


class Connection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # The JSON to send. Without it, a flat object made from `request`.
    body: dict[str, Any] | None = None
    request: dict[str, str] = DEFAULT_REQUEST_MAP
    response: dict[str, str] = DEFAULT_RESPONSE_MAP
    # For a reply that is streamed (T48): where each piece of text is in an
    # event, such as choices.0.delta.content. "close": the stream has no end
    # marker, so its end is where the connection closes.
    stream_path: str | None = Field(None, min_length=1, max_length=200)
    stream_end: Literal["marker", "close"] = "marker"
    key_header: str = "Authorization"
    key_prefix: str = Field("Bearer", max_length=50)
    headers: dict[str, str] = Field({}, max_length=20)
    max_parallel: int = Field(4, ge=1, le=20)  # of one job
    requests_per_minute: int | None = Field(None, ge=1, le=6000)  # of all jobs together
    timeout_s: float = Field(30, ge=1, le=600)
    health_url: HttpUrl | None = None  # an address, so the API never returns it

    @field_validator("body")
    @classmethod
    def _asks_the_question(cls, body: dict | None) -> dict | None:
        if body is None:
            return None
        text = json.dumps(body, ensure_ascii=False)
        used = set(_PLACEHOLDER.findall(text))
        if len(text) > MAX_BODY_CHARS:
            raise ValueError(f"longer than {MAX_BODY_CHARS} characters")
        if used - set(PLACEHOLDERS) - {HISTORY}:
            raise ValueError("the only placeholders are {{question}}, {{language}} and {{history}}")
        if _misplaced_history(body):
            raise ValueError("{{history}} must be a whole item of a list, such as "
                             '"messages": ["{{history}}", ...]')
        if "question" not in used:
            raise ValueError("it needs the placeholder {{question}}")
        return body

    @field_validator("request")
    @classmethod
    def _sends_the_question(cls, fields: dict) -> dict:
        if set(fields) - set(DEFAULT_REQUEST_MAP) or not all(fields.values()):
            raise ValueError("it maps message and language to the names of the app's fields")
        if "message" not in fields:
            raise ValueError("it needs message, which is the question")
        return fields

    @field_validator("response")
    @classmethod
    def _finds_the_reply(cls, paths: dict) -> dict:
        if set(paths) - RESPONSE_PARTS or not all(paths.values()):
            raise ValueError("it has reply, debug, sources and tool_calls, each a path such as choices.0.message.content")
        return DEFAULT_RESPONSE_MAP | paths

    @field_validator("key_header")
    @classmethod
    def _valid_name(cls, name: str) -> str:
        return _header_name(name)

    @field_validator("key_prefix")
    @classmethod
    def _valid_prefix(cls, prefix: str) -> str:
        if not _printable(prefix):
            raise ValueError("only plain characters are possible in a header")
        return prefix

    @field_validator("headers")
    @classmethod
    def _not_secret(cls, headers: dict) -> dict:
        for name, value in headers.items():
            _header_name(name)
            if SECRET_NAME.search(name):
                raise ValueError(f"{name} looks like a secret. Only the app's key may be secret, and "
                                 "it comes from the environment: see key_header and key_prefix")
            if not _printable(value) or len(value) > 1000:
                raise ValueError(f"the value of {name} has characters that a header cannot hold")
        if len({name.lower() for name in headers}) < len(headers):
            raise ValueError("a header is given twice")
        return headers

    @model_validator(mode="after")
    def _one_key_header(self) -> "Connection":
        if self.key_header.lower() in {name.lower() for name in self.headers}:
            raise ValueError(f"{self.key_header} is the header of the key, so it cannot be in headers")
        return self


def connection(app: dict) -> Connection:
    return Connection(**((app.get("profile") or {}).get("http") or {}))


def _secret_in(value: Any, where: str) -> str | None:
    """The first field or header that holds a secret, as settings.where.name."""
    if isinstance(value, list):
        return next(filter(None, (_secret_in(item, where) for item in value)), None)
    if not isinstance(value, dict):
        return None
    for name, item in value.items():
        if isinstance(item, str) and holds_secret(str(name), item):
            return f"{where}.{name}"
        found = _secret_in(item, f"{where}.{name}")
        if found:
            return found
    return None


def changed(stored: dict | None, changes: dict) -> dict:
    """What to store after a change. None puts a setting back to its default.
    Raises ValueError with a text that does not repeat any value."""
    # Only what is written now: what is stored already must go on working.
    name = _secret_in(changes.get("body"), "body") or _secret_in(changes.get("headers"), "headers")
    if name:
        raise ValueError(f"{name} looks like a secret. Only the app's key may be secret, and it comes "
                         "from the environment: see key_header and key_prefix")
    merged = {k: v for k, v in {**(stored or {}), **changes}.items() if v is not None}
    try:
        return Connection(**merged).model_dump(mode="json", include=set(merged))
    except ValidationError as exc:
        raise ValueError("; ".join(
            f"{'.'.join(map(str, error['loc'])) or 'settings'}: "
            + error["msg"].removeprefix("Value error, ")
            for error in exc.errors(include_input=False, include_url=False))) from None


def filled(template: Any, case_input: dict) -> Any:
    """The body for one question. A single pass: a question that itself holds
    {{language}} is sent as it is."""
    if isinstance(template, str):
        return _PLACEHOLDER.sub(
            lambda found: str(case_input.get(PLACEHOLDERS[found[1]]) or ""), template)
    if isinstance(template, dict):
        return {key: filled(value, case_input) for key, value in template.items()}
    if isinstance(template, list):
        items = []
        for value in template:
            if _is_history(value):  # sent as written: nothing in a turn is filled in
                items.extend(case_input.get(HISTORY) or [])
            else:
                items.append(filled(value, case_input))
        return items
    return template
