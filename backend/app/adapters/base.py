"""Interface between the runner and an app under test.

A case input is a plain dict, so later adapters (OpenAI-compatible, audio,
agent trace) can read their own keys from it.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class AdapterResponse:
    text: str = ""
    raw: dict = field(default_factory=dict)
    debug: dict = field(default_factory=dict)
    latency_ms: int = 0
    error: str | None = None
    tries: int = 1  # requests it took to get this outcome


class NotSent(Exception):
    """A question was not sent, or not sent again, so it has no result. That is
    not a failure of the app. The text is safe to show."""


class Adapter(ABC):
    async def ask_ahead(self, case_input: dict):
        """`send` for one question that does not wait behind the others."""
        return await self.send(case_input)

    async def before_request(self) -> None:
        """Awaited before every request to the app. The job that uses the adapter
        replaces it to count and space them (app/core/allowance.py)."""

    @abstractmethod
    async def send(self, case_input: dict) -> AdapterResponse:
        """Send one case. Failures go in `error`; only NotSent is raised."""

    async def aclose(self) -> None:
        """Release connections."""
