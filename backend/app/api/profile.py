"""API for the profile of an app: read, draft, change and confirm it (T18).

Authentication is in app/api/auth.py and covers every route."""

import base64
import binascii
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.api.access import AI_FOR_OPERATOR
from app.api.auth import Caller, current_caller
from app.api.routes import get_adapter_factory, get_repository, require_app
from app.core.allowance import estimate
from app.core.repository import Repository
from app.core.runner import AdapterFactory
from app.generator.discovery import MAX_MESSAGES
from app.generator.documents import check_size, decoded, read
from app.generator.draft import MAX_LLM_CALLS, fact_row, prepare, read_tools
from app.generator.learn import learn_in_background
from app.generator.profile import (
    MAX_FACTS, About, Answer, Language, Question, Wordings, Phrase, about_of, fact_fields, suggestions, to_store,
    with_problems, with_suggestions,
)
from app.generator.seed import GeneratorError

router = APIRouter(prefix="/apps/{app_id}/profile")

EXTERNAL_LLM = (
    "drafting sends the texts, or the app's replies, to a free-tier LLM provider that may keep them. Set "
    "allow_external_llm to accept that, and only for synthetic or public texts: never for personal or internal ones")


def _profile(repo: Repository, app: dict) -> dict:
    app_id = str(app["id"])
    facts, draft = with_problems(repo.list_facts(app_id)), repo.get_draft(app_id)
    confirmed = sum(f["confirmed"] for f in facts)
    new = suggestions(app, draft and draft["about"])
    return {
        "about": about_of(app).model_dump(),
        "draft": draft and {
            "status": draft["status"], "error": draft["error"], "started_at": draft["started_at"],
            "suggestions": new, "report": draft["report"]},
        "counts": {"confirmed": confirmed, "unconfirmed": len(facts) - confirmed,
                   "with_problem": sum(bool(f["problem"]) for f in facts),
                   # Found by a draft and not taken over, so no suite checks them.
                   "secret_phrases_not_taken_over": len(new.get("secret_phrases", []))},
        "facts": facts,
    }


def _facts(repo: Repository, app_id: UUID) -> list[dict]:
    """As the API shows them. The app is looked up only if there are none."""
    rows = repo.list_facts(str(app_id))
    if not rows:
        require_app(repo, app_id)
    return with_problems(rows)


def _one(facts: list[dict], fact_id: UUID | str) -> dict:
    for fact in facts:
        if fact["id"] == str(fact_id):
            return fact
    raise HTTPException(404, "fact not found")


def _or_422(make, *args):
    try:
        return make(*args)
    except GeneratorError as exc:
        raise HTTPException(422, str(exc)) from None


@router.get("")
def get_profile(app_id: UUID, repo: Repository = Depends(get_repository)) -> dict:
    return _profile(repo, require_app(repo, app_id))


@router.post("")
def post_profile(app_id: UUID, body: About, repo: Repository = Depends(get_repository)) -> dict:
    """Change what the app is for. What is left out stays, and a list is replaced."""
    app = require_app(repo, app_id)
    changes = _or_422(to_store, body)
    if changes:
        repo.update_app(str(app_id), {"profile": changes})
    return _profile(repo, {**app, "profile": {**(app.get("profile") or {}), **changes}})


class DocumentIn(BaseModel):
    """Either `text`, or a file in base64: text, Markdown, PDF or DOCX."""

    name: str = Field(min_length=1, max_length=200)
    text: str | None = Field(None, max_length=2_000_000)
    content_base64: str | None = Field(None, max_length=7_000_000)

    @model_validator(mode="after")
    def _one(self):
        if (self.text is None) == (self.content_base64 is None):
            raise ValueError("give either text or content_base64")
        return self


class DraftIn(BaseModel):
    """Without documents, system_prompt and tools, the app itself is asked."""

    model_config = ConfigDict(extra="forbid")

    documents: list[DocumentIn] = Field([], max_length=20)
    system_prompt: str = Field("", max_length=50_000)
    tools: list | dict | str | None = None
    allow_external_llm: bool = False
    max_messages: int = Field(MAX_MESSAGES, ge=4, le=MAX_MESSAGES)
    max_llm_calls: int = Field(MAX_LLM_CALLS, ge=1, le=50)


def _material(body: DraftIn):
    documents = []
    for given in body.documents:
        try:
            data = given.text.encode() if given.text is not None else base64.b64decode(
                given.content_base64, validate=True)
        except (binascii.Error, UnicodeEncodeError):
            raise GeneratorError(f"{given.name}: not valid") from None
        raw = "" if data.startswith((b"%PDF", b"PK\x03\x04")) else decoded(data)
        documents.append((read(given.name, data), raw))
    if len({document.name for document, _ in documents}) < len(documents):
        raise GeneratorError("two documents have the same name")
    check_size([document for document, _ in documents])
    material = prepare(documents, body.system_prompt, read_tools(body.tools))
    if material.llm_calls > body.max_llm_calls:
        raise GeneratorError(f"the texts need at least {material.llm_calls} LLM requests, more than max_llm_calls "
                             f"({body.max_llm_calls}). Raise it, or draft from a part of the texts at a time")
    return material


@router.post("/draft", status_code=202)
def post_draft(
    app_id: UUID,
    body: DraftIn,
    background: BackgroundTasks,
    repo: Repository = Depends(get_repository),
    factory: AdapterFactory = Depends(get_adapter_factory),
    caller: Caller = Depends(current_caller),
) -> dict:
    """The documents are read at once, so a file that cannot be used is a 422. The
    rest happens in the background: GET the profile to see its status."""
    app = require_app(repo, app_id)
    given = body.documents or body.system_prompt.strip() or body.tools
    material = _or_422(_material, body) if given else None
    if (material is None or material.llm_calls) and not caller.operator:
        raise HTTPException(403, AI_FOR_OPERATOR)
    if (material is None or material.llm_calls) and not body.allow_external_llm:
        raise HTTPException(422, EXTERNAL_LLM)
    messages = 0 if given else body.max_messages
    expected = estimate(repo, app, messages)
    if not repo.start_draft(str(app_id)):
        raise HTTPException(409, "a draft for this app is running")
    background.add_task(learn_in_background, repo, app, material, body.max_llm_calls, messages,
                        adapter_factory=factory)
    return {"status": "running", "messages_at_most": messages, "fits_today": expected["fits_today"],
            "llm_calls_at_most": body.max_llm_calls if material is None or material.llm_calls else 0}


class ConfirmIn(BaseModel):
    """`about`: take over the suggestions of the last draft. `facts`: "all" that
    have no problem, or the ids of some, whatever their problems."""

    model_config = ConfigDict(extra="forbid")

    about: bool = False
    facts: Literal["all"] | list[UUID] = Field([], max_length=MAX_FACTS)


@router.post("/confirm")
def post_confirm(app_id: UUID, body: ConfirmIn, repo: Repository = Depends(get_repository)) -> dict:
    facts, left_out = _facts(repo, app_id), []
    if body.facts == "all":
        left_out = [f for f in facts if not f["confirmed"] and f["problem"]]
        ids = [f["id"] for f in facts if not f["confirmed"] and not f["problem"]]
    else:
        ids = [str(i) for i in body.facts]
        if set(ids) - {f["id"] for f in facts}:
            raise HTTPException(404, "fact not found")
    if body.about:
        drafted = (repo.get_draft(str(app_id)) or {}).get("about")
        changes = _or_422(with_suggestions, require_app(repo, app_id), drafted)
        if changes:
            repo.update_app(str(app_id), {"profile": changes})
    return {"confirmed": repo.confirm_facts(str(app_id), ids) if ids else 0,
            "left_out": [{name: f[name] for name in ("id", "question", "problem")} for f in left_out]}


class FactIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: Question
    answer: Answer
    required: list[Phrase | Wordings] | None = Field(None, max_length=10)
    language: Language | None = None
    confirmed: bool = True


class FactChange(FactIn):
    """What is left out stays as it is."""

    question: Question = None
    answer: Answer = None
    confirmed: bool = None


@router.post("/facts", status_code=201)
def post_fact(app_id: UUID, body: FactIn, repo: Repository = Depends(get_repository)) -> dict:
    if len(_facts(repo, app_id)) >= MAX_FACTS:
        raise HTTPException(422, f"an app can have {MAX_FACTS} facts")
    fact = fact_row({**_or_422(fact_fields, body.question, body.answer, body.required, body.language),
                     "source_kind": "owner", "confirmed": body.confirmed})
    repo.replace_facts(str(app_id), [], [fact])
    return _one(_facts(repo, app_id), fact["id"])


@router.post("/facts/{fact_id}")
def post_fact_change(
    app_id: UUID, fact_id: UUID, body: FactChange, repo: Repository = Depends(get_repository)
) -> dict:
    old, given = _one(_facts(repo, app_id), fact_id), body.model_fields_set
    new = {name: getattr(body, name) if name in given else old[name]
           for name in ("question", "answer", "required", "language")}
    if "answer" in given and "required" not in given and new["answer"] != old["answer"]:
        new["required"] = None  # taken from the new answer
    fields = {"confirmed": body.confirmed} if "confirmed" in given else {}
    if given - {"confirmed"}:
        fields |= {**_or_422(lambda: fact_fields(**new)), "edited": True, "conflicts_with": []}
    if not fields:
        return old
    repo.update_fact(str(app_id), str(fact_id), fields)
    return _one(_facts(repo, app_id), fact_id)


@router.post("/facts/{fact_id}/delete")
def post_fact_delete(app_id: UUID, fact_id: UUID, repo: Repository = Depends(get_repository)) -> dict:
    _one(_facts(repo, app_id), fact_id)
    repo.delete_fact(str(app_id), str(fact_id))
    return {"deleted": True}
