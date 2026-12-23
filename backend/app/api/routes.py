"""Minimal API for apps, versions, runs and scores. It has no authentication yet, so
serve it on 127.0.0.1 only."""

from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel, Field, HttpUrl, field_validator

from app.adapters.http_chat import check_auth_env_var
from app.core.evaluator import evaluate_run, summarize
from app.core.repository import DuplicateError, PostgresRepository, Repository
from app.core.runner import AdapterFactory, build_adapter, create_run, execute_run
from app.db import open_pool

router = APIRouter()


def get_repository() -> Repository:
    if open_pool() is None:
        raise HTTPException(503, "DATABASE_URL is not set")
    return PostgresRepository()


def get_adapter_factory() -> AdapterFactory:
    return build_adapter


class AppIn(BaseModel):
    name: str = Field(min_length=1)
    endpoint_url: HttpUrl
    auth_env_var: str
    profile: dict = Field(default_factory=dict)

    @field_validator("auth_env_var")
    @classmethod
    def _allowed(cls, value: str) -> str:
        return check_auth_env_var(value)


class VersionIn(BaseModel):
    label: str = Field(min_length=1)
    notes: str | None = None


class RunIn(BaseModel):
    app_version_id: UUID
    suite_id: UUID
    repeats: int = Field(1, ge=1, le=20)
    seed: int | None = Field(None, ge=-(2**63), lt=2**63)
    temperature: float | None = Field(None, ge=0)
    config: dict = Field(default_factory=dict)


@router.post("/apps", status_code=201)
def post_app(body: AppIn, repo: Repository = Depends(get_repository)) -> dict:
    app_id = repo.create_app(
        body.name, str(body.endpoint_url), body.auth_env_var, body.profile
    )
    return {"id": app_id}


@router.post("/apps/{app_id}/versions", status_code=201)
def post_version(
    app_id: UUID, body: VersionIn, repo: Repository = Depends(get_repository)
) -> dict:
    if repo.get_app(str(app_id)) is None:
        raise HTTPException(404, "app not found")
    try:
        return {"id": repo.create_version(str(app_id), body.label, body.notes)}
    except DuplicateError:
        raise HTTPException(409, "this app already has a version with that label") from None


@router.post("/runs", status_code=202)
def post_run(
    body: RunIn,
    background: BackgroundTasks,
    repo: Repository = Depends(get_repository),
    factory: AdapterFactory = Depends(get_adapter_factory),
) -> dict:
    try:
        run_id = create_run(
            repo, str(body.app_version_id), str(body.suite_id),
            body.repeats, body.seed, body.temperature, body.config,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    background.add_task(execute_run, repo, run_id, factory)
    return {"id": run_id, "status": "pending"}


def _require_run(repo: Repository, run_id: UUID) -> dict:
    run = repo.get_run(str(run_id))
    if run is None:
        raise HTTPException(404, "run not found")
    return run


LIST_FIELDS = ("id", "status", "app_version_id", "suite_id", "model", "created_at")


@router.get("/runs")
def get_runs(
    limit: int = Query(50, ge=1, le=200), repo: Repository = Depends(get_repository)
) -> list[dict]:
    runs = repo.list_runs(limit=limit)
    counts = repo.count_results([r["id"] for r in runs])
    return [{**{f: r[f] for f in LIST_FIELDS}, "counts": counts[r["id"]]} for r in runs]


@router.get("/runs/{run_id}")
def get_run(run_id: UUID, repo: Repository = Depends(get_repository)) -> dict:
    run = _require_run(repo, run_id)
    return {**run, "counts": repo.count_results([str(run_id)])[str(run_id)]}


@router.get("/runs/{run_id}/results")
def get_results(run_id: UUID, repo: Repository = Depends(get_repository)) -> list[dict]:
    _require_run(repo, run_id)
    return repo.list_results(str(run_id))


@router.post("/runs/{run_id}/evaluate", status_code=202)
def post_evaluate(
    run_id: UUID,
    background: BackgroundTasks,
    judge: bool = True,
    repo: Repository = Depends(get_repository),
) -> dict:
    if _require_run(repo, run_id)["status"] not in ("completed", "failed"):
        raise HTTPException(409, "run has not finished")
    background.add_task(evaluate_run, repo, str(run_id), use_judge=judge)
    return {"id": str(run_id), "judge": judge}


@router.get("/runs/{run_id}/scores")
def get_scores(run_id: UUID, repo: Repository = Depends(get_repository)) -> list[dict]:
    _require_run(repo, run_id)
    return repo.list_scores(str(run_id))


@router.get("/runs/{run_id}/summary")
def get_summary(run_id: UUID, repo: Repository = Depends(get_repository)) -> dict:
    _require_run(repo, run_id)
    return summarize(repo, str(run_id))
