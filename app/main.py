"""HTTP API for the policy lifecycle service. Swagger UI at /docs, OpenAPI at /openapi.json.

Callers identify themselves with the X-Principal header set by the gateway; roles decide access.
Publishing needs a reviewer who did not write the version. PRD: PRD-CH52-AGENT-POLICY-LIFECYCLE.
"""

from __future__ import annotations

import time
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app import mcp_server
from app import tools as policy_tools
from app.agent import PolicyExplainerAgent
from app.config import Settings, get_settings
from app.llm import build_explainer
from app.seed import seed
from app.store import Store, build_store
from app.tools import AccessDenied, PolicyError

_state: dict[str, Any] = {}


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    store = build_store(settings.database_url)
    seed(store)
    _state.update(store=store, settings=settings, agent=PolicyExplainerAgent(store, build_explainer(settings)))
    mcp_server.bind_store(store)
    yield


app = FastAPI(
    title="Agent Policy Lifecycle Service (ch52)",
    version="0.1.0",
    description="Versioned policy text with tests, a second-reviewer publish step, one-step rollback, full history, "
                "a plain-language explanation of each change, and a default-deny evaluation. Synthetic policies only. "
                "PRD: PRD-CH52-AGENT-POLICY-LIFECYCLE.",
    lifespan=lifespan,
)


class ErrorOut(BaseModel):
    code: str
    message: str


class TestCaseIn(BaseModel):
    name: str = Field(min_length=3, max_length=80)
    action: str = Field(min_length=1, max_length=40)
    attributes: dict[str, str] = Field(default_factory=dict)
    expect: str = Field(pattern=r"^(allow|deny)$")


class PolicyIn(BaseModel):
    name: str = Field(min_length=3, max_length=60, pattern=r"^[a-z0-9-]+$", examples=["quality-data-access"])
    text: str = Field(min_length=3, max_length=4000)
    tests: list[TestCaseIn] = Field(min_length=1, max_length=50)


class VersionOut(BaseModel):
    id: str
    name: str
    version: int
    status: str
    author: str
    reviewer: str | None
    tests_passed: bool
    created_on: str


class PolicyOut(BaseModel):
    name: str
    current_version: int | None
    previous_version: int | None
    text: str


class TestRunOut(BaseModel):
    passed: bool
    results: list[dict[str, Any]]


class ExplainIn(BaseModel):
    text: str = Field(min_length=3, max_length=4000)


class ExplainOut(BaseModel):
    name: str
    added: list[str]
    removed: list[str]
    text: str
    trace: list[str]


class EvaluateIn(BaseModel):
    action: str = Field(min_length=1, max_length=40)
    attributes: dict[str, str] = Field(default_factory=dict)


class DecisionOut(BaseModel):
    decision: str
    rule_line: int | None
    rule: str


class RollbackOut(BaseModel):
    name: str
    current_version: int
    rolled_back_from: int
    elapsed_ms: int


class HistoryRow(BaseModel):
    version: int
    status: str
    author: str
    reviewer: str | None
    tests_passed: bool


def _principal(x_principal: str | None, roles: set[str]) -> dict[str, Any]:
    try:
        return policy_tools.authorize(_state["store"], x_principal, roles)
    except AccessDenied as exc:
        status = 401 if exc.code == "unauthenticated" else 403
        raise HTTPException(status_code=status, detail={"code": exc.code, "message": exc.message})


def _policy_error(exc: PolicyError) -> HTTPException:
    status = {"not_found": 404, "syntax": 422, "forbidden": 403}.get(exc.code, 409)
    return HTTPException(status_code=status, detail={"code": exc.code, "message": exc.message})


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
    detail = exc.detail if isinstance(exc.detail, dict) else {"code": "error", "message": str(exc.detail)}
    return JSONResponse(status_code=exc.status_code, content=detail)


@app.get("/health/live", tags=["health"], summary="Liveness probe")
def live() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/ready", tags=["health"], summary="Readiness probe")
def ready() -> dict[str, str]:
    s: Settings = _state["settings"]
    return {"status": "ok", "model": s.model_provider, "store": "postgres" if s.database_url else "memory"}


@app.post("/v1/policies", response_model=VersionOut, status_code=201, tags=["policies"],
          summary="Create a new draft version of a policy with its tests (policy author)",
          responses={403: {"model": ErrorOut}, 422: {"model": ErrorOut}})
def create(body: PolicyIn, x_principal: str | None = Header(default=None)) -> VersionOut:
    p = _principal(x_principal, policy_tools.ROLES_AUTHOR)
    try:
        v = policy_tools.create_version(_state["store"], body.name, body.text, [t.model_dump() for t in body.tests], p["id"])
    except PolicyError as exc:
        raise _policy_error(exc)
    return VersionOut(**{k: v[k] for k in VersionOut.model_fields})


@app.get("/v1/policies", response_model=list[PolicyOut], tags=["policies"],
         summary="Every policy with its published version", responses={401: {"model": ErrorOut}})
def list_policies(x_principal: str | None = Header(default=None)) -> list[PolicyOut]:
    _principal(x_principal, policy_tools.ROLES_ANY)
    return [PolicyOut(name=p["id"], current_version=p["current_version"], previous_version=p["previous_version"],
                      text=policy_tools.current_text(_state["store"], p["id"]))
            for p in _state["store"].list("policy")]


@app.post("/v1/policies/{name}/versions/{n}/tests/run", response_model=TestRunOut, tags=["policies"],
          summary="Run a version's tests against its text (author or reviewer)",
          responses={403: {"model": ErrorOut}, 404: {"model": ErrorOut}})
def run_tests(name: str, n: int, x_principal: str | None = Header(default=None)) -> TestRunOut:
    _principal(x_principal, policy_tools.ROLES_AUTHOR | policy_tools.ROLES_REVIEW)
    try:
        v = policy_tools._version(_state["store"], name, n)
    except PolicyError as exc:
        raise _policy_error(exc)
    return TestRunOut(**policy_tools.run_tests(v["text"], v["tests"]))


@app.post("/v1/policies/{name}/versions/{n}/submit", response_model=VersionOut, tags=["policies"],
          summary="Submit a draft for review. Only its author, and only with passing tests",
          responses={403: {"model": ErrorOut}, 409: {"model": ErrorOut}})
def submit(name: str, n: int, x_principal: str | None = Header(default=None)) -> VersionOut:
    p = _principal(x_principal, policy_tools.ROLES_AUTHOR)
    try:
        v = policy_tools.submit(_state["store"], name, n, p["id"])
    except PolicyError as exc:
        raise _policy_error(exc)
    return VersionOut(**{k: v[k] for k in VersionOut.model_fields})


@app.post("/v1/policies/{name}/versions/{n}/approve", response_model=VersionOut, tags=["policies"],
          summary="Approve a submitted version as a reviewer who is not its author",
          responses={403: {"model": ErrorOut}, 409: {"model": ErrorOut}})
def approve(name: str, n: int, x_principal: str | None = Header(default=None)) -> VersionOut:
    p = _principal(x_principal, policy_tools.ROLES_REVIEW)
    try:
        v = policy_tools.approve(_state["store"], name, n, p)
    except PolicyError as exc:
        raise _policy_error(exc)
    return VersionOut(**{k: v[k] for k in VersionOut.model_fields})


@app.post("/v1/policies/{name}/versions/{n}/publish", response_model=VersionOut, tags=["policies"],
          summary="Publish an approved version (reviewer; never its own author; tests must pass)",
          responses={403: {"model": ErrorOut}, 409: {"model": ErrorOut}, 422: {"model": ErrorOut}})
def publish(name: str, n: int, x_principal: str | None = Header(default=None)) -> VersionOut:
    p = _principal(x_principal, policy_tools.ROLES_REVIEW)
    try:
        v = policy_tools.publish(_state["store"], name, n, p)
    except PolicyError as exc:
        raise _policy_error(exc)
    return VersionOut(**{k: v[k] for k in VersionOut.model_fields})


@app.post("/v1/policies/{name}/rollback", response_model=RollbackOut, tags=["policies"],
          summary="Roll back to the previous version in one step (reviewer)",
          responses={403: {"model": ErrorOut}, 409: {"model": ErrorOut}})
def rollback(name: str, x_principal: str | None = Header(default=None)) -> RollbackOut:
    p = _principal(x_principal, policy_tools.ROLES_REVIEW)
    try:
        return RollbackOut(**policy_tools.rollback(_state["store"], name, p))
    except PolicyError as exc:
        raise _policy_error(exc)


@app.get("/v1/policies/{name}/history", response_model=list[HistoryRow], tags=["policies"],
         summary="Every version with its author, reviewer and status (auditor, reviewer or author)",
         responses={403: {"model": ErrorOut}})
def history(name: str, x_principal: str | None = Header(default=None)) -> list[HistoryRow]:
    _principal(x_principal, policy_tools.ROLES_HISTORY)
    return [HistoryRow(**h) for h in policy_tools.history(_state["store"], name)]


@app.post("/v1/policies/{name}/explain", response_model=ExplainOut, tags=["policies"],
          summary="Plain-language effect of a proposed text against the published version (author or reviewer)",
          responses={403: {"model": ErrorOut}, 422: {"model": ErrorOut}})
def explain(name: str, body: ExplainIn, x_principal: str | None = Header(default=None)) -> ExplainOut:
    _principal(x_principal, policy_tools.ROLES_AUTHOR | policy_tools.ROLES_REVIEW)
    try:
        r = _state["agent"].explain(name, body.text)
    except PolicyError as exc:
        raise _policy_error(exc)
    return ExplainOut(name=r.name, added=r.added, removed=r.removed, text=r.text, trace=r.trace)


@app.post("/v1/policies/{name}/evaluate", response_model=DecisionOut, tags=["policies"],
          summary="Decision for a request against the published policy (default deny)",
          responses={401: {"model": ErrorOut}})
def evaluate(name: str, body: EvaluateIn, x_principal: str | None = Header(default=None)) -> DecisionOut:
    _principal(x_principal, policy_tools.ROLES_ANY)
    rules = policy_tools.parse(policy_tools.current_text(_state["store"], name))
    return DecisionOut(**policy_tools.decide(rules, body.action, body.attributes))

