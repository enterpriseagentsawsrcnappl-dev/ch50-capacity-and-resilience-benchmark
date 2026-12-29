"""System-under-test model, load steps, knee search, bottleneck report and the throttling drill.

The system under test is the agent platform (sessions, model quota, DB connections, session store), not the agent.
The model is deterministic and analytic so the test driver's conclusions can be checked. It is not a measurement
of any real platform. Plain Python; the REST API, the MCP server and the test-driver agent all call these.
"""

from __future__ import annotations

from typing import Any

from app.store import Store

ROLES_BENCHMARK = {"perf_engineer"}
ROLES_DRILL = {"sre"}
ROLES_READ = {"perf_engineer", "sre", "capacity_planner"}

CAPACITY = {"model_quota_tokens_s": 6000.0, "db_connections": 160.0, "session_store_ops_s": 1200.0}
THINK_S = 20.0           # seconds between a session's turns
BASE_MS = 400.0          # unloaded p95 latency
SESSION_SIZES = {"small": 5, "medium": 20, "large": 50}   # turns per session


class AccessDenied(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def authorize(store: Store, principal_id: str | None, roles: set[str]) -> dict[str, Any]:
    principal = store.get("principal", principal_id) if principal_id else None
    if principal is None:
        raise AccessDenied("unauthenticated", "X-Principal header is missing or unknown")
    if principal["role"] not in roles:
        raise AccessDenied("forbidden", f"role '{principal['role']}' may not perform this action")
    return principal


def demand(sessions: int, turns: int) -> dict[str, float]:
    """Steady-state demand for N concurrent sessions of a given length."""
    return {
        "model_quota_tokens_s": sessions * (200 + 4 * turns) / THINK_S,   # context grows with turns
        "db_connections": sessions * turns * 0.02,
        "session_store_ops_s": sessions * turns * 2 / THINK_S,
    }


def measure(sessions: int, turns: int, fault_quota_scale: float = 1.0) -> dict[str, Any]:
    """p95 latency, error rate and per-component utilisation for one load level."""
    caps = dict(CAPACITY, model_quota_tokens_s=CAPACITY["model_quota_tokens_s"] * fault_quota_scale)
    d = demand(sessions, turns)
    util = {k: (d[k] / caps[k] if caps[k] > 0 else float("inf")) for k in caps}
    worst = max(util, key=util.get)
    u = util[worst]
    p95 = BASE_MS / (1 - min(u, 0.99)) if u < 1 else float("inf")
    error = 0.0 if u <= 1 else round(1 - 1 / u, 4)
    return {"sessions": sessions, "p95_ms": round(p95, 1) if p95 != float("inf") else None, "error_rate": error,
            "utilisation": {k: round(v, 3) for k, v in util.items()}, "bottleneck": worst}


def breaches(level: dict[str, Any], slo_p95_ms: float, error_limit: float) -> bool:
    return level["error_rate"] > error_limit or level["p95_ms"] is None or level["p95_ms"] > slo_p95_ms


def next_level(history: list[dict[str, Any]], slo_p95_ms: float, error_limit: float) -> int:
    """Test-driver plan: 100, then x4, then bisect the bracket between the last OK and the first breach."""
    if not history:
        return 100
    ok = [h["sessions"] for h in history if not breaches(h, slo_p95_ms, error_limit)]
    bad = [h["sessions"] for h in history if breaches(h, slo_p95_ms, error_limit)]
    if not bad:
        return history[-1]["sessions"] * 4
    if not ok:
        return max(1, min(bad) // 4)
    return (max(ok) + min(bad)) // 2


def knee_bracket(history: list[dict[str, Any]], slo_p95_ms: float, error_limit: float) -> tuple[int, int | None]:
    ok = [h["sessions"] for h in history if not breaches(h, slo_p95_ms, error_limit)]
    bad = [h["sessions"] for h in history if breaches(h, slo_p95_ms, error_limit)]
    return (max(ok) if ok else 0), (min(bad) if bad else None)


def bottleneck_report(level: dict[str, Any]) -> dict[str, Any]:
    comp = level["bottleneck"]
    return {"component": comp, "utilisation": level["utilisation"][comp], "sessions": level["sessions"],
            "metric": f"{comp} at {level['utilisation'][comp]:.0%} utilisation with {level['sessions']} sessions"}


def throttling_drill(fault_start: int, fault_end: int, horizon: int, tick: int = 10) -> dict[str, Any]:
    """Model-throttling fault with a circuit breaker: open after 3 failed ticks, half-open probes with
    exponential backoff (30 s doubling to 120 s). Returns the timeline and seconds from fault end to CLOSED."""
    state, fails, open_until, backoff = "closed", 0, 0, 30
    timeline, recovered_at = [], None
    for t in range(0, horizon, tick):
        faulted = fault_start <= t < fault_end
        if state == "open" and t >= open_until:
            state = "half_open"
        if state == "open":
            pass
        elif state == "half_open":
            if not faulted:
                state, fails, backoff = "closed", 0, 30
            else:
                state, open_until, backoff = "open", t + backoff, min(120, backoff * 2)
        else:
            if not faulted:
                fails = 0
            else:
                fails += 1
                if fails >= 3:
                    state, open_until, fails = "open", t + backoff, 0
        if state == "closed" and t >= fault_end and recovered_at is None:
            recovered_at = t
        timeline.append({"t_s": t, "faulted": faulted, "breaker": state})
    recovery = None if recovered_at is None else recovered_at - fault_end
    return {"fault_start_s": fault_start, "fault_end_s": fault_end, "recovery_s": recovery, "timeline": timeline}

