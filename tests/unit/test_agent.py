from app.agent import capacity_table


def test_benchmark_writes_a_run_with_its_steps_and_bottleneck(agent, store):
    r = agent.benchmark("medium", "run-1")
    assert len(r.steps) <= 3 and r.bottleneck is not None
    assert store.get("benchmark_run", "run-1")["steps"]


def test_report_names_the_bottleneck_with_a_metric(agent):
    r = agent.benchmark("large", "run-2")
    assert r.bottleneck["component"] in r.report and "%" in r.report


def test_fault_drill_is_stored_with_pass_or_fail(agent, store):
    rec = agent.fault_drill("drill-1", 60, 240, 600)
    assert rec["passed"] is True and store.get("drill_run", "drill-1")["recovery_s"] == rec["recovery_s"]


def test_capacity_table_keeps_the_latest_run_per_size(agent, store):
    agent.benchmark("small", "run-a")
    agent.benchmark("small", "run-b")
    rows = {r["session_size"]: r for r in capacity_table(store)}
    assert rows["small"]["run_id"] == "run-b"
