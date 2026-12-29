"""Acceptance criteria for ch50 that run offline against the platform model."""

from app.agent import LoadDriverAgent, capacity_table
from app.tools import breaches, measure, throttling_drill


def _oracle_knee(turns, slo=2000.0, err=0.01):
    """Brute-force the largest session count that does not breach the SLO, for the test oracle."""
    last_ok = 0
    for n in range(1, 3000):
        if breaches(measure(n, turns), slo, err):
            return last_ok, n
        last_ok = n
    return last_ok, None


def test_knee_point_is_found_within_3_load_steps(agent, settings):
    for size, turns in (("small", 5), ("medium", 20), ("large", 50)):
        r = agent.benchmark(size, f"knee-{size}")
        assert len(r.steps) <= 3
        low, high = _oracle_knee(turns, settings.slo_p95_ms, settings.error_limit)
        assert r.knee_lower <= low + 1 and (r.knee_upper is None or r.knee_upper >= low)


def test_recovery_after_an_injected_throttling_fault_is_under_2_minutes(settings):
    drill = throttling_drill(fault_start=60, fault_end=240, horizon=600)
    assert drill["recovery_s"] is not None and drill["recovery_s"] < settings.recovery_budget_s


def test_capacity_table_covers_3_session_sizes(agent, store):
    for size in ("small", "medium", "large"):
        agent.benchmark(size, f"cap-{size}")
    assert {row["session_size"] for row in capacity_table(store)} == {"small", "medium", "large"}


def test_report_names_the_bottleneck_with_a_metric(agent):
    r = agent.benchmark("medium", "rep-1")
    assert "db_connections" in r.report and "%" in r.report


def test_every_run_is_stored(agent, store):
    agent.benchmark("small", "stored-1")
    agent.benchmark("large", "stored-2")
    assert {r["id"] for r in store.list("benchmark_run")} == {"stored-1", "stored-2"}
