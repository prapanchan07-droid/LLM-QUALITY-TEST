"""One message to an app, and in plain words what is wrong with its settings (T17).

Nothing here returns the key, the address or the name of the key's variable.
"""

import json
import socket
import ssl
import time
from typing import Any

import httpx

from app.adapters.http_chat import (
    MAX_REPLY_BYTES,
    MAX_STREAM_BYTES,
    HttpChatAdapter,
    TooLarge,
    lookup,
    scrub,
    sources_in,
)
from app.adapters.public import REFUSED, NotPublic
from app.adapters.streams import NO_TEXT, StreamError, assemble, lines_of, parse
from app.core.root_cause import source_texts

CONNECT_LIMIT_S = 10.0
SHOWN_CHARS, SHOWN_FIELDS, MAX_DEPTH = 300, 20, 30
STREAM_TYPES = ("text/event-stream", "application/x-ndjson", "application/stream+json")

STREAMED = (
    "The app sends its reply piece by piece (a stream). Set stream_path to where each piece of "
    "text is, such as choices.0.delta.content, or turn streaming off. Often that is "
    '"stream": false in the body template.')


def result(problem: str | None, message: str, **details) -> dict:
    return {"ok": problem is None, "problem": problem, "message": message, "http_status": None,
            "latency_ms": None, "reply": None, "sources": None, "fields": [], "answer": None, **details}


def text_fields(data: Any) -> list[str]:
    """Paths of the texts in a reply, the longest text first: most likely that
    is the one a user would read."""
    found: list[tuple[int, str]] = []

    def walk(value: Any, path: list[str]) -> None:
        if len(path) > MAX_DEPTH:
            return
        if isinstance(value, str) and value.strip():
            name = ".".join(path)
            if lookup(data, name) == value:  # not if a name holds a dot itself
                found.append((-len(value), name))
        elif isinstance(value, dict):
            for key, inner in value.items():
                walk(inner, [*path, str(key)])
        elif isinstance(value, list):
            for index, inner in enumerate(value):
                walk(inner, [*path, str(index)])

    walk(data, [])
    return [path for _, path in sorted(found, key=lambda x: x[0])[:SHOWN_FIELDS]]


def _shown(text: str, key: str) -> str | None:
    """The start of what the app sent, unless a part of the key is in it."""
    if any(key[i:i + 8] in text for i in range(max(1, len(key) - 7))):
        return None
    return " ".join(scrub(text, key).split())[:SHOWN_CHARS] or None


def _no_answer(exc: Exception, adapter: HttpChatAdapter) -> tuple[str, str]:
    causes, cause = [], exc
    while cause is not None and cause not in causes:
        causes.append(cause)
        cause = cause.__cause__ or cause.__context__
    is_a = lambda *types: any(isinstance(c, types) for c in causes)

    if is_a(NotPublic):
        return "wrong_address", f"Nothing was sent: {REFUSED}."
    if is_a(socket.gaierror):
        return "wrong_address", ("There is no server with this name. Check the address for typing "
                                 "errors.")
    if is_a(ssl.SSLError):
        return "wrong_address", ("The secure connection failed. Either the server's certificate is "
                                 "not valid, or the address must start with http:// and not https://.")
    if isinstance(exc, httpx.ConnectTimeout):
        return "wrong_address", (f"The server could not be reached within {CONNECT_LIMIT_S:g} s. "
                                 "Check the address, and that this computer may connect to it.")
    if isinstance(exc, httpx.ConnectError):
        return "wrong_address", ("Nothing answers at this address. Check the server name and the "
                                 "port, and that the app is running.")
    if isinstance(exc, (TimeoutError, httpx.TimeoutException)):
        return "too_slow", (f"The app did not finish its reply within {adapter.timeout_s:g} s. If it "
                            "needs longer, raise timeout_s.")
    if isinstance(exc, (UnicodeEncodeError, httpx.LocalProtocolError)):
        return "wrong_key", ("The key has characters that cannot be sent, such as a line break. "
                             "Check it in .env.")
    return "app_error", "The app closed the connection without an answer."


def _refused(status: int, adapter: HttpChatAdapter) -> tuple[str, str]:
    if status in (401, 403):
        return "wrong_key", (f"The app refused the key (HTTP {status}). Check the key in .env, and how "
                             f"it is sent. Now that is: {adapter.key_header}: {adapter.key_line('<key>')}")
    if 300 <= status < 400:
        return "wrong_address", (f"The address leads to another one (HTTP {status}). Use the final "
                                 "address, for example with https:// or without a / at the end.")
    if status in (404, 410):
        return "wrong_address", (f"The server answers, but there is nothing at this path (HTTP {status}). "
                                 "Check the part of the address after the server name.")
    if status == 405:
        return "wrong_address", ("There is something at this address, but it does not take messages "
                                 "(HTTP 405). Check the part after the server name.")
    if status == 429:
        return "busy", ("The app takes no more messages at the moment (HTTP 429). Set "
                        "requests_per_minute to what it allows, wait a minute and test again.")
    if status in (400, 413, 415, 422):
        return "format_refused", (f"The app did not accept the message (HTTP {status}). Check the body "
                                  "template.")
    return "app_error", f"The app answered with an error (HTTP {status})."


def _is_stream(text: str) -> bool:
    """Events ("data: ..."), or several JSON texts one after the other."""
    lines = [line for line in lines_of(text) if line.strip()]
    if lines and lines[0].lstrip().startswith(("data:", "event:", ":")):
        return True
    try:
        return len(lines) > 1 and all(isinstance(json.loads(line), dict) for line in lines)
    except ValueError:
        return False


def _tried_stream(adapter: HttpChatAdapter, text: str, key: str, seen: dict) -> dict:
    """The outcome of one message to an app whose reply is read as a stream."""
    path = adapter.stream_path
    try:
        reply, _ = assemble(text, path, adapter.stream_end, lookup)
    except StreamError as exc:
        if str(exc) != NO_TEXT:
            why = {"stream ended early": " It never says that it is complete. If it has no end "
                   'marker, set stream_end to "close".'}.get(str(exc), "")
            return result("bad_stream", f"The {str(exc).removeprefix('the ')}.{why}", **seen)
        found = [name for event in parse(text)[0][:100] for name in text_fields(event)]
        fields = scrub(list(dict.fromkeys(found))[:SHOWN_FIELDS], key)
        where = (f"There is text at: {', '.join(fields)}. Set stream_path to the one that holds the "
                 "pieces of the reply." if fields else "There is no other text in it either.")
        return result("reply_not_found", f"The app streams, but there is no text at {path}. {where}",
                      fields=fields, **seen)
    if not reply.strip():
        return result("empty_reply", f"The app streams, but the text at {path} is empty.", **seen)
    return result(None, f"The connection works. The app answered in {seen['latency_ms'] / 1000:.1f} s.",
                  reply=scrub(reply, key)[:SHOWN_CHARS], **{**seen, "answer": None})


async def try_out(adapter: HttpChatAdapter, case_input: dict) -> dict:
    """Send exactly one message, without a warm-up or a retry. Raises NotSent
    if the daily limit is used up."""
    key = adapter.read_key()
    if not key:
        why = "no key is stored for it" if adapter.public_only else "its variable is empty in .env"
        return result("key_not_set", f"The server has no key for this app: {why}. Nothing was sent.")
    await adapter.before_request()
    started = time.perf_counter()

    async def one_exchange() -> tuple[httpx.Response, bool]:
        limits = httpx.Timeout(adapter.timeout_s, connect=CONNECT_LIMIT_S)
        response = await adapter.start(adapter.request(case_input, key, timeout=limits))
        try:
            kind = response.headers.get("content-type", "").lower()
            streamed = (not adapter.stream_path and response.is_success
                        and kind.startswith(STREAM_TYPES))
            # A stream may never end, so it is not read.
            return response if streamed else await adapter.read(response), streamed
        finally:
            await response.aclose()

    try:
        response, streamed = await adapter.in_time(one_exchange())
    except TooLarge:
        limit = MAX_STREAM_BYTES if adapter.stream_path else MAX_REPLY_BYTES
        return result("reply_too_large", f"The app's reply is larger than {limit} bytes, which "
                      "is more than the platform reads. Make the reply smaller, for example without the "
                      "retrieved documents in full.")
    except Exception as exc:
        return result(*_no_answer(exc, adapter))
    seen = {"http_status": response.status_code,
            "latency_ms": int((time.perf_counter() - started) * 1000)}
    if streamed:
        return result("streamed_reply", STREAMED, **seen)
    text = response.text
    if response.status_code not in (401, 403):  # those may quote a part of the key
        seen["answer"] = _shown(text, key)

    def failed(problem: str, message: str, **details) -> dict:
        hint = " What the app sent is in answer." if seen.get("answer") else ""
        return result(problem, message + hint, **details, **seen)

    if not response.is_success:
        return failed(*_refused(response.status_code, adapter))
    if adapter.stream_path:
        return _tried_stream(adapter, text, key, seen)
    try:
        data = response.json()
    except (ValueError, RecursionError):  # also JSON that is nested too deeply
        if _is_stream(text):
            return failed("streamed_reply", STREAMED)
        if text.lstrip()[:200].lower().startswith(("<!doctype html", "<html")):
            return failed("wrong_address", "The address returns a web page and not the reply of an "
                                           "app. Use the address of the app's API.")
        return failed("not_json", "The app answered, but not with JSON. The platform needs a JSON reply.")

    path = adapter.response_map["reply"]
    reply = lookup(data, path)
    if isinstance(reply, str) and reply.strip():
        where = adapter.response_map.get("sources")
        found, _ = sources_in({"raw": data, "debug": lookup(data, adapter.response_map["debug"])}, where)
        count = len(source_texts(found))
        message = f"The connection works. The app answered in {seen['latency_ms'] / 1000:.1f} s."
        if where and not count:
            message += (f" There is no text at {where}, though, where the retrieved text should be. That is "
                        "right only if the app finds nothing for this message.")
        return result(None, message, reply=scrub(reply, key)[:SHOWN_CHARS], sources=count,
                      **{**seen, "answer": None})
    fields = scrub(text_fields(data), key)
    if isinstance(reply, str):
        return failed("empty_reply", f"The app answered, but the text at {path} is empty.",
                      fields=fields)
    where = (f"There is text at: {', '.join(fields)}. Set response.reply to the one that holds the reply."
             if fields else "There is no other text in it either.")
    return failed("reply_not_found", f"The app answered, but there is no text at {path}. {where}",
                  fields=fields)
