"""A reply that arrives piece by piece (T48): server-sent events or one JSON
text per line.

The owner says where each piece of text is (`stream_path`). A stream counts only
if it says that it is complete, so that half an answer is never scored as one.
"""

import json
import re
from typing import Any

# Error texts, classified in app/judge/rules.py. The first is a setup error.
NO_TEXT = "reply field missing in the stream"
ENDED_EARLY = "stream ended early"
REPORTED = "the stream reported an error"
UNREADABLE = "stream could not be read"

END_WORD = "[DONE]"
# A line of a stream ends only so. A reply may hold U+2028 and the like as they are
# inside its JSON, which str.splitlines would cut apart.
_LINE_END = re.compile(r"\r\n|\r|\n")


def lines_of(body: str) -> list[str]:
    """Without the byte-order mark that a stream may start with."""
    return _LINE_END.split(body.removeprefix("\ufeff"))


class StreamError(Exception):
    pass


def _event(text: str) -> dict:
    try:
        event = json.loads(text)
    except (ValueError, RecursionError):
        raise StreamError(UNREADABLE) from None
    if not isinstance(event, dict):
        raise StreamError(UNREADABLE)
    return event


def parse(body: str) -> tuple[list[dict], bool]:
    """(events, whether the stream ended with `[DONE]`)."""
    lines = lines_of(body)
    if not "\n".join(lines).lstrip().startswith(("data:", "event:", ":", "id:", "retry:")):
        return [_event(line) for line in lines if line.strip()], False
    events, data = [], []
    for line in [*lines, ""]:  # an empty line ends an event
        if line.startswith("data:"):
            data.append(line[5:].removeprefix(" "))
        elif not line.strip() and data:
            text, data = "\n".join(data), []
            if text.strip() == END_WORD:
                return events, True
            events.append(_event(text))
    return events, False


def _says_done(event: dict, lookup) -> bool:
    return (event.get("type") == "message_stop" or event.get("done") is True
            or lookup(event, "choices.0.finish_reason") is not None)


def assemble(body: str, path: str, end: str, lookup) -> tuple[str, dict]:
    """(the whole reply, the fields of all events). Raises StreamError.

    A field of a later event replaces the same field of an earlier one, so that
    `response.sources`, `debug` and `tool_calls` can be read as from one reply.
    `end`: "marker" for a stream that says when it is complete, "close" for one
    that only stops.
    """
    events, done = parse(body)
    if any(event.get("error") or event.get("type") == "error" for event in events):
        raise StreamError(REPORTED)
    if end == "marker" and not (done or any(_says_done(event, lookup) for event in events)):
        raise StreamError(ENDED_EARLY)
    pieces = [piece for event in events if isinstance(piece := lookup(event, path), str)]
    if not pieces:
        raise StreamError(NO_TEXT)
    merged: dict[str, Any] = {}
    for event in events:
        merged.update({name: value for name, value in event.items() if value is not None})
    return "".join(pieces), {**merged, "stream_events": len(events)}
