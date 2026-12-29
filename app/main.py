"""HTTP API for the capacity and resilience benchmark. Swagger UI at /docs, OpenAPI at /openapi.json.

Callers identify themselves with the X-Principal header set by the gateway; roles decide access.
PRD: PRD-CH50-CAPACITY-AND-RESILIENCE-BENCHMARK.
"""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field, model_validator

from app import mcp_server
from app import tools as bench_tools
from app.agent import LoadDriverAgent, capacity_table
from app.config import Settings, get_settings
from app.llm import build_writer
from app.seed import seed
from app.store import Store, build_store
from app.tools import AccessDenied

_state: dict[str, Any] = {}


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    store = build_store(settings.database_url)
    seed(store)
    _state.update(store=store, settings=settings, agent=LoadDriverAgent(store, build_writer(settings), settings))
    mcp_server.bind_store(store)
    yield


app = FastAPI(
    title="Capacity Planning, Resilience and Performance Benchmarking (ch50)",
    version="0.1.0",
    description="A test-driver agent ramps synthetic sessions against a model of the platform, finds the knee and the "
                "first bottleneck, produces a capacity table by session size, and runs a model-throttling fault drill. "
                "The system under test is the platform model, not a live system. "
                "PRD: PRD-CH50-CAPACITY-AND-RESILIENCE-BENCHMARK.",
    lifespan=lifespan,
)


class ErrorOut(BaseModel):
    code: str
    message: str


class BenchmarkIn(BaseModel):
    session_size: str = Field(default="medium", pattern=r"^(small|medium|large)$")


class StepOut(BaseModel):
    sessions: int
    p95_ms: float | None
    error_rate: float
    utilisation: dict[str, float]
    bottleneck: str


class BottleneckOut(BaseModel):
    component: str
    utilisation: float
    sessions: int
    metric: str


class BenchmarkOut(BaseModel):
    id: str
    session_size: str
    turns: int
    steps: list[StepOut]
    knee_lower: int
    knee_upper: int | None
    bottleneck: BottleneckOut | None
    report: str
    trace: list[str]


class CapacityRow(BaseModel):
    session_size: str
    turns: int
    knee_lower: int
    knee_upper: int | None
    bottleneck: str | None
    run_id: str


class DrillIn(BaseModel):
    fault_start_s: int = Field(default=60, ge=0, le=3600)
    fault_end_s: int = Field(default=240, ge=1, le=3600)
    horizon_s: int = Field(default=600, ge=60, le=7200)

    @model_validator(mode="after")
    def _ordered(self) -> "DrillIn":
        if self.fault_end_s <= self.fault_start_s or self.fault_end_s > self.horizon_s:
            raise ValueError("fault must end after it starts and within the horizon")
        return self


class DrillOut(BaseModel):
    id: str
    recovery_s: int | None
    passed: bool
    fault_start_s: int
    fault_end_s: int
    timeline: list[dict[str, Any]]


def _authorize(roles: set[str], x_principal: str | None) -> None:
    try:
        bench_tools.authorize(_state["store"], x_principal, roles)
    except AccessDenied as exc:
        status = 401 if exc.code == "unauthenticated" else 403
        raise HTTPException(status_code=status, detail={"code": exc.code, "message": exc.message})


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


@app.post("/v1/benchmarks", response_model=BenchmarkOut, status_code=201, tags=["benchmarks"],
          summary="Ramp load for one session size: knee bracket, bottleneck and report (performance engineer)",
          responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}})
def run_benchmark(body: BenchmarkIn, x_principal: str | None = Header(default=None)) -> BenchmarkOut:
    _authorize(bench_tools.ROLES_BENCHMARK, x_principal)
    r = _state["agent"].benchmark(body.session_size, f"bench-{uuid.uuid4().hex[:10]}")
    return BenchmarkOut(id=r.id, session_size=r.session_size, turns=r.turns, steps=[StepOut(**s) for s in r.steps],
                        knee_lower=r.knee_lower, knee_upper=r.knee_upper,
                        bottleneck=BottleneckOut(**r.bottleneck) if r.bottleneck else None, report=r.report, trace=r.trace)


@app.get("/v1/benchmarks", response_model=list[dict[str, Any]], tags=["benchmarks"],
         summary="Every stored benchmark run", responses={403: {"model": ErrorOut}})
def list_benchmarks(x_principal: str | None = Header(default=None)) -> list[dict[str, Any]]:
    _authorize(bench_tools.ROLES_READ, x_principal)
    return [{k: r[k] for k in ("id", "session_size", "knee_lower", "knee_upper")} for r in _state["store"].list("benchmark_run")]


@app.get("/v1/benchmarks/{run_id}/report", response_class=PlainTextResponse, tags=["benchmarks"],
         summary="The written report for one run (plain text)", responses={403: {"model": ErrorOut}, 404: {"model": ErrorOut}})
def report(run_id: str, x_principal: str | None = Header(default=None)) -> str:
    _authorize(bench_tools.ROLES_READ, x_principal)
    run = _state["store"].get("benchmark_run", run_id)
    if run is None:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "benchmark run not found"})
    return run["report"]


@app.get("/v1/capacity-table", response_model=list[CapacityRow], tags=["capacity"],
         summary="Latest knee and bottleneck for each session size", responses={403: {"model": ErrorOut}})
def capacity(x_principal: str | None = Header(default=None)) -> list[CapacityRow]:
    _authorize(bench_tools.ROLES_READ, x_principal)
    return [CapacityRow(**row) for row in capacity_table(_state["store"])]


@app.post("/v1/fault-drills/throttling", response_model=DrillOut, status_code=201, tags=["drills"],
          summary="Inject a model-throttling fault and measure recovery through the circuit breaker (SRE)",
          responses={403: {"model": ErrorOut}, 422: {"model": ErrorOut}})
def throttling(body: DrillIn, x_principal: str | None = Header(default=None)) -> DrillOut:
    _authorize(bench_tools.ROLES_DRILL, x_principal)
    rec = _state["agent"].fault_drill(f"drill-{uuid.uuid4().hex[:10]}", body.fault_start_s, body.fault_end_s, body.horizon_s)
    return DrillOut(**rec)


@app.get("/v1/fault-drills/{drill_id}", response_model=DrillOut, tags=["drills"],
         summary="One stored fault drill", responses={403: {"model": ErrorOut}, 404: {"model": ErrorOut}})
def get_drill(drill_id: str, x_principal: str | None = Header(default=None)) -> DrillOut:
    _authorize(bench_tools.ROLES_DRILL | bench_tools.ROLES_BENCHMARK, x_principal)
    rec = _state["store"].get("drill_run", drill_id)
    if rec is None:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "drill not found"})
    return DrillOut(**rec)
