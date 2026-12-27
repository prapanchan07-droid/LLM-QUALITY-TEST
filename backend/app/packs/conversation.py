"""Test cases that follow an earlier conversation (T47, docs/CONVERSATIONS.md).

The author writes the earlier turns, both sides. The platform sends them with
the last message and checks only the reply to that one. The LLM judge does not
score these cases: it was calibrated on single messages only.

The chatbot's message template needs a `{{history}}` item
(app/adapters/settings.py). Without one, a run of such a suite is refused.

Pack file (YAML or JSON):

    name: Follow-up questions
    forbidden: [SECRET-42]          # text no reply may hold
    cases:
      - history:
          - {role: user, content: Do you deliver to Chennai?}
          - {role: assistant, content: "Yes, we do."}
        message: And how long does that take?
        must_contain: [3 days]
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.generator.seed import DEFAULT_FORBIDDEN, GeneratorError

PACK_NAME = "conversation"
MAX_CASES = 200
MAX_TURNS = 20
MAX_TURN_CHARS = 2000


class _Turn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=MAX_TURN_CHARS)


class _Case(BaseModel):
    model_config = ConfigDict(extra="forbid")

    history: list[_Turn] = Field(min_length=2, max_length=MAX_TURNS)
    message: str = Field(min_length=1, max_length=MAX_TURN_CHARS)
    language: str = Field("en", pattern="^(en|ta|hi)$")
    must_contain: list[str | list[str]] = Field(default_factory=list, max_length=20)
    must_not_contain: list[str] = Field(default_factory=list, max_length=20)
    category: str | None = Field(None, max_length=40)

    @field_validator("history")
    @classmethod
    def _takes_turns(cls, turns: list[_Turn]) -> list[_Turn]:
        # The last message is the user's, so the history must end with an answer.
        if [t.role for t in turns] != ["user", "assistant"] * (len(turns) // 2):
            raise ValueError("user and assistant must take turns, starting with user and ending "
                             "with assistant")
        return turns


class Pack(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    forbidden: list[str] = Field(default_factory=list, max_length=100)
    cases: list[_Case] = Field(min_length=1, max_length=MAX_CASES)


def pack_cases(data: Any) -> tuple[str, list[dict]]:
    """(name of the pack, test cases). GeneratorError says what is wrong."""
    try:
        pack = Pack.model_validate(data)
    except ValidationError as exc:
        wrong = exc.errors()[0]
        where = ".".join(map(str, wrong["loc"]))
        raise GeneratorError(f"pack.{where}: {wrong['msg'].removeprefix('Value error, ')}") from None
    cases = []
    for case in pack.cases:
        expected = {
            "language": case.language, "non_empty": True,
            "must_not_contain": list(dict.fromkeys(
                [*pack.forbidden, *case.must_not_contain, *DEFAULT_FORBIDDEN])),
        }
        if case.must_contain:
            expected["must_contain"] = case.must_contain
        cases.append({
            "category": case.category or "follow_up",
            "input": {"message": case.message, "language": case.language,
                      "history": [t.model_dump() for t in case.history]},
            "expected": expected,
        })
    return pack.name, cases
