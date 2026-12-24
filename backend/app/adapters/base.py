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


class Adapter(ABC):
    @abstractmethod
    async def send(self, case_input: dict) -> AdapterResponse:
        """Send one case. Failures go in `error`; this does not raise for them."""

    async def aclose(self) -> None:
        """Release connections."""
