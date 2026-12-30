"""What a user who is not the operator may have (T75). The operator, and everybody
while sign-in is off, has no such limit.

Each is a setting of the server (.env or the environment), the same for every
user. A day is a UTC day.
"""

import logging

from app.adapters.keys import restricted
from app.config import get_secret

logger = logging.getLogger(__name__)

MAX_APPS = 10            # QE_USER_MAX_APPS; archived apps count too
MAX_SUITES = 50          # QE_USER_MAX_SUITES: test sets over all apps of one user
DAILY_MESSAGES = 2_000   # QE_USER_DAILY_MESSAGES: fits a suite of 240 cases and two runs with 3 repeats


def _number(name: str, default: int) -> int:
    text = (get_secret(name) or "").strip()
    if not text:
        return default
    if text.isdecimal():
        return int(text)
    logger.warning("%s is not a whole number, so %d is used", name, default)
    return default


def max_apps() -> int:
    return _number("QE_USER_MAX_APPS", MAX_APPS)


def max_suites() -> int:
    return _number("QE_USER_MAX_SUITES", MAX_SUITES)


def daily_messages() -> int:
    return _number("QE_USER_DAILY_MESSAGES", DAILY_MESSAGES)


def suite_cap(app: dict) -> dict:
    """For `Repository.create_suite`: empty unless the owner has a limit."""
    return {"owner_id": str(app["owner_id"]), "max_suites": max_suites()} if restricted(app) else {}
