"""The connection settings each run was sent with (T17b).

They are stored when a run starts. A comparison lists what differs, for example
the prompt or the model, and a run that is continued on another day asks its
remaining questions the same way as the first ones.

The app's key is never stored. Its address is stored as a fingerprint, which only
tells whether it changed, and the API does not return that either.
"""

import hashlib
from collections.abc import Iterator
from os.path import commonprefix
from typing import Any

from app.adapters.http_chat import REDACTED, scrub
from app.adapters.settings import connection

# How fast to send, and an address: not a part of what the app is asked, so a
# continued run takes them from today's settings.
PACE = {"max_parallel", "requests_per_minute"}
ADDRESS = "endpoint_url"

# Of a long text only the part that changed is shown.
MAX_TEXT = 300
CONTEXT = 60

_MISSING = object()


def _fingerprint(address: str) -> str:
    return hashlib.sha256(address.encode()).hexdigest()[:12]


def snapshot(app: dict, key: str | None) -> dict:
    """What to store with a run that starts now, defaults included. `key`: the
    app's, so that it is not stored with them."""
    own = connection(app).model_dump(mode="json", exclude={"health_url"})
    # Listed only for a stream, so that runs from before T48 show no difference.
    if own["stream_path"] is None:
        del own["stream_path"], own["stream_end"]
    return {ADDRESS: _fingerprint(app["endpoint_url"]), **scrub(own, key or "")}


def without_address(stored: dict | None) -> dict | None:
    return stored and {name: value for name, value in stored.items() if name != ADDRESS}


def why_not_again(app: dict, stored: dict | None) -> str | None:
    """Why the app cannot be asked with these settings again, or None."""
    if stored is None:
        return None
    if stored[ADDRESS] != _fingerprint(app["endpoint_url"]):
        return "the app has another address than when the run started"
    if REDACTED in str(stored):
        return "its connection settings held the app's key, which is never stored"
    return None


def as_started(app: dict, stored: dict | None) -> dict:
    """The app with the settings its run began with, but sent to at today's pace."""
    if stored is None:
        return app
    today = connection(app).model_dump(mode="json", include={*PACE, "health_url"})
    return {**app, "profile": {**(app.get("profile") or {}),
                               "http": {**without_address(stored), **today}}}


def _parts(value: Any) -> dict:
    if isinstance(value, list):
        return {str(i): part for i, part in enumerate(value)}
    return value if isinstance(value, dict) else {}


def _changes(before: Any, after: Any, path: tuple = ()) -> Iterator[tuple]:
    """(path, before, after) of each single value that differs."""
    if before == after:
        return
    old, new = _parts(before), _parts(after)
    if not old and not new:
        yield path, before, after
        return
    if not old and before not in (None, _MISSING, {}, []):  # a value became a structure
        yield path, before, None
    if not new and after not in (None, _MISSING, {}, []):
        yield path, None, after
    for name in {**old, **new}:
        yield from _changes(old.get(name, _MISSING), new.get(name, _MISSING), (*path, name))


def _excerpt(text: Any, same_before: int, same_after: int) -> Any:
    if not isinstance(text, str) or len(text) <= MAX_TEXT:
        return text
    first = max(0, same_before - CONTEXT)
    last = min(len(text) - max(0, same_after - CONTEXT), first + MAX_TEXT)
    return ("…" if first else "") + text[first:last] + ("…" if last < len(text) else "")


def _shown(before: Any, after: Any) -> tuple:
    before, after = (None if value is _MISSING else value for value in (before, after))
    start = end = 0
    if isinstance(before, str) and isinstance(after, str):
        start = len(commonprefix([before, after]))
        end = len(commonprefix([before[start:][::-1], after[start:][::-1]]))
    return _excerpt(before, start, end), _excerpt(after, start, end)


def differences(baseline: dict | None, candidate: dict | None) -> list[dict] | None:
    """[{"setting", "baseline", "candidate"}], or None if the settings of a run are
    not known. A value is None if it was not set. Both are None for the address:
    it changed, but is not shown."""
    if baseline is None or candidate is None:
        return None
    found = []
    for path, before, after in _changes(baseline, candidate):
        before, after = (None, None) if path == (ADDRESS,) else _shown(before, after)
        found.append({"setting": ".".join(path), "baseline": before, "candidate": after})
    return found
