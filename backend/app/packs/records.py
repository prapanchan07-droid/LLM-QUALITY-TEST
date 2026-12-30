"""Recorded questions and answers, read from a file (T49).

A JSON list, one JSON object per line (.jsonl) or CSV with a header row. Every
record has `question` and `reply`. The rest says what a right answer holds.
"""

import csv
import io
import json
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.generator.seed import GeneratorError

MAX_BYTES = 2_000_000
MAX_RECORDS = 2000
EXPECTED = ("language", "must_contain", "must_not_contain", "behaviour", "category")
_LISTS = ("must_contain", "must_not_contain", "retrieved")


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=2000)
    reply: str = Field(max_length=100_000)  # may be empty: that is a result too
    language: str | None = Field(None, pattern="^(en|ta|hi)$")
    must_contain: list[str | list[str]] = Field(default_factory=list, max_length=20)
    must_not_contain: list[str] = Field(default_factory=list, max_length=20)
    behaviour: str | None = Field(None, max_length=1000)  # for the judge
    category: str | None = Field(None, max_length=40)
    retrieved: list[str] = Field(default_factory=list, max_length=50)  # what the app had looked up
    latency_ms: int | None = Field(None, ge=0, le=3_600_000)

    @field_validator("question")
    @classmethod
    def _trimmed(cls, question: str) -> str:
        if not question.strip():
            raise ValueError("it is empty")
        return question.strip()


def _cell(name: str, value: str) -> Any:
    """Lists in a CSV cell: items split by ";", and wordings of one fact by "|"."""
    if name == "retrieved":
        return [value]
    items = [item.strip() for item in value.split(";") if item.strip()]
    if name != "must_contain":
        return items
    return [[w.strip() for w in item.split("|") if w.strip()] if "|" in item else item for item in items]


def _csv(text: str) -> list[dict]:
    # Excel writes ";" between cells where "," is the decimal mark (C3).
    header = text.split("\n", 1)[0]
    delimiter = ";" if header.count(";") > header.count(",") else ","
    rows = []
    for row in csv.DictReader(io.StringIO(text, newline=""), strict=True, delimiter=delimiter):
        if None in row:
            raise GeneratorError("a row of the file has more cells than the header")
        rows.append({name: _cell(name, value) if name in _LISTS else value
                     for name, value in row.items()
                     # An empty cell says nothing. An empty reply is an empty reply.
                     if value not in (None, "") or name == "reply"})
    return rows


def _rows(filename: str, text: str) -> list:
    kind = filename.rsplit(".", 1)[-1].lower()
    try:
        if kind == "csv":
            return _csv(text)
        if kind == "jsonl":
            return [json.loads(line) for line in text.split("\n") if line.strip()]
        if kind == "json":
            data = json.loads(text)
            data = data.get("records") if isinstance(data, dict) else data
            if isinstance(data, list):
                return data
            raise GeneratorError("the file must hold a list of records")
    except (ValueError, csv.Error, RecursionError):  # also: nested too deeply
        raise GeneratorError(f"the file could not be read as {kind.upper()}") from None
    raise GeneratorError("the file must be .json, .jsonl or .csv")


def read(filename: str, content: bytes) -> list[Record]:
    """GeneratorError says what is wrong, and in which record."""
    if len(content) > MAX_BYTES:
        raise GeneratorError(f"the file is larger than {MAX_BYTES} bytes")
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise GeneratorError("the file must be UTF-8 text") from None
    rows = _rows(filename, text)
    if not rows:
        raise GeneratorError("the file holds no record")
    if len(rows) > MAX_RECORDS:
        raise GeneratorError(f"the file holds more than {MAX_RECORDS} records")
    records = []
    for number, row in enumerate(rows, 1):
        try:
            records.append(Record.model_validate(row))
        except ValidationError as exc:
            wrong = exc.errors(include_input=False)[0]
            where = ".".join(map(str, wrong["loc"])) or "record"
            raise GeneratorError(f"record {number}, {where}: {wrong['msg']}") from None
    return records
