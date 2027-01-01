"""Finds background jobs whose server has stopped (T14).

A run, an evaluation, a suite generation or the draft of a profile would stay
"running" in the database if its server stopped. So the repository keeps a row in
`jobs` for every unfinished one, whoever works on it renews that row every BEAT_S
seconds, and every API server watches all rows. A row that has not changed in
MISSED_CHECKS checks in a row belongs to a server that is gone, and its job is
marked as failed. A run that has every reply saved is marked as completed
instead (T91): only the word that it was done is missing.

Several servers can share the database, so a job that is still being worked on
must never be failed. That is why checks are counted, not minutes: when a
computer wakes up or the database comes back, a live server renews its rows
before enough checks have passed.
"""

import logging
import threading
from collections.abc import Iterator
from contextlib import contextmanager

from app.core.repository import Repository

logger = logging.getLogger(__name__)

BEAT_S = 10
CHECK_S, MISSED_CHECKS = 20, 6  # two minutes
MAX_WAIT_S = 600  # between checks while the database is away

_CAUSE = "interrupted: the server stopped, or lost the database, before the"
REASONS = {
    "run": f"{_CAUSE} run was finished. Stored results are kept, and the run can be continued",
    "evaluation": f"{_CAUSE} evaluation was finished. Evaluate the run again",
    "generation": f"{_CAUSE} suite was finished. Generate it again",
    "profile": f"{_CAUSE} draft was finished. Draft it again, with the same documents if there were any",
}


@contextmanager
def working_on(repo: Repository, kind: str, target_id: str) -> Iterator[None]:
    """Keep the job's row fresh while the work goes on. It never blocks and never
    fails, so it can be used in async code."""
    done = threading.Event()

    def renew() -> None:
        while not done.wait(BEAT_S):
            try:
                repo.renew_job(kind, target_id)
            except Exception as exc:  # what a lost database means is for the work to decide
                logger.warning("%s %s: sign of life not stored: %s", kind, target_id, type(exc).__name__)

    threading.Thread(target=renew, name=f"{kind} beat", daemon=True).start()
    try:
        yield
    finally:
        done.set()


class Watcher:
    """Marks interrupted jobs as failed. One per API server."""

    def __init__(self, repo: Repository):
        self.repo = repo
        self._seen: dict[tuple, tuple] = {}  # {(kind, target): (beat_at, checks without a change)}
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="job watcher", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(CHECK_S)

    def _loop(self) -> None:
        wait = CHECK_S
        while not self._stop.wait(wait):
            try:
                self.check()
                wait = CHECK_S
            except Exception as exc:
                wait = min(wait * 2, MAX_WAIT_S)
                logger.warning("could not look for interrupted jobs: %s", type(exc).__name__)

    def check(self) -> None:
        seen = {}
        for job in self.repo.list_jobs():
            if job["kind"] not in REASONS:  # of a newer server, which looks after it
                continue
            key, beat_at = (job["kind"], job["target_id"]), job["beat_at"]
            last, missed = self._seen.get(key, (None, 0))
            missed = missed + 1 if beat_at == last else 0
            if missed < MISSED_CHECKS:
                seen[key] = (beat_at, missed)
            elif self.repo.fail_job(*key, beat_at, REASONS[job["kind"]]):
                logger.warning("%s %s was interrupted", *key)
        self._seen = seen
