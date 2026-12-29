"""MCP server exposing the benchmark tools (Model Context Protocol, official Python SDK / FastMCP).

Run over stdio for an MCP client:  python -m app.mcp_server
The caller is identified by `principal_id`, set by the MCP host from its verified session.
"""

from __future__ import annotations

import uuid
from typing import Any

from mcp.server.fastmcp import FastMCP

from app import tools as bench_tools
from app.agent import LoadDriverAgent, capacity_table
from app.config import get_settings
from app.llm import build_writer
from app.store import Store, build_store

mcp = FastMCP("capacity-benchmark")
_state: dict[str, Any] = {}


def bind_store(store: Store) -> None:
    settings = get_settings()
    _state.update(store=store, agent=LoadDriverAgent(store, build_writer(settings), settings))


def _ensure() -> None:
    if "agent" not in _state:
        bind_store(build_store(get_settings().database_url))


@mcp.tool(name="benchmark.run")
def benchmark_run(principal_id: str, session_size: str = "medium") -> dict[str, Any]:
    """Ramp load for one session size (small, medium, large) and record the knee. Performance engineer only."""
    _ensure()
    bench_tools.authorize(_state["store"], principal_id, bench_tools.ROLES_BENCHMARK)
    if session_size not in bench_tools.SESSION_SIZES:
        raise ValueError("session_size must be small, medium or large")
    r = _state["agent"].benchmark(session_size, f"bench-{uuid.uuid4().hex[:10]}")
    return {"id": r.id, "knee_lower": r.knee_lower, "knee_upper": r.knee_upper, "bottleneck": r.bottleneck}


@mcp.tool(name="capacity.table")
def capacity(principal_id: str) -> list[dict[str, Any]]:
    """Latest knee and bottleneck per session size. Performance engineer, SRE or capacity planner."""
    _ensure()
    bench_tools.authorize(_state["store"], principal_id, bench_tools.ROLES_READ)
    return capacity_table(_state["store"])


if __name__ == "__main__":
    mcp.run()
