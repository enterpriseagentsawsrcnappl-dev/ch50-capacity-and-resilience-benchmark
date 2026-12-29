import asyncio

from app import mcp_server
from app.config import Settings
from app.llm import OfflineWriter
from app.agent import LoadDriverAgent
from app.seed import seed
from app.store import MemoryStore


def _bind():
    s = MemoryStore()
    seed(s)
    mcp_server.bind_store(s)


def test_mcp_server_exposes_benchmark_and_capacity_tools():
    names = {t.name for t in asyncio.run(mcp_server.mcp.list_tools())}
    assert names == {"benchmark.run", "capacity.table"}


def test_mcp_benchmark_run_for_perf_engineer_and_capacity_table():
    _bind()
    out = asyncio.run(mcp_server.mcp.call_tool("benchmark.run", {"principal_id": "perf-01", "session_size": "small"}))
    assert "knee_lower" in str(out)
    assert "small" in str(asyncio.run(mcp_server.mcp.call_tool("capacity.table", {"principal_id": "cap-01"})))
