import pytest

from app.tools import AccessDenied, authorize, breaches, bottleneck_report, demand, knee_bracket, measure, next_level, throttling_drill


def test_low_load_is_within_slo_and_has_no_errors():
    level = measure(50, 20)
    assert not breaches(level, 2000, 0.01) and level["error_rate"] == 0.0


def test_overload_produces_errors_and_breaches():
    level = measure(2000, 20)
    assert level["error_rate"] > 0.01 and breaches(level, 2000, 0.01)


def test_demand_grows_with_session_length():
    assert demand(100, 50)["model_quota_tokens_s"] > demand(100, 5)["model_quota_tokens_s"]


def test_planner_starts_at_100_then_quadruples_then_bisects():
    steps = []
    for _ in range(3):
        steps.append(measure(next_level(steps, 2000, 0.01), 20))
    assert [s["sessions"] for s in steps] == [100, 400, 250]


def test_knee_bracket_is_the_last_ok_and_first_breach():
    steps = [measure(100, 20), measure(400, 20), measure(250, 20)]
    low, high = knee_bracket(steps, 2000, 0.01)
    assert low == 250 and high == 400


def test_bottleneck_report_names_component_and_metric():
    rep = bottleneck_report(measure(250, 20))
    assert rep["component"] in rep["metric"] and "utilisation" in rep["metric"]


def test_throttling_drill_opens_the_breaker_and_recovers_in_under_two_minutes():
    drill = throttling_drill(60, 240, 600)
    states = {t["breaker"] for t in drill["timeline"]}
    assert "open" in states and drill["recovery_s"] is not None and drill["recovery_s"] < 120


def test_drill_with_no_recovery_within_horizon_reports_none():
    assert throttling_drill(60, 600, 600)["recovery_s"] is None


def test_authorize_denies_unknown_and_wrong_roles(store):
    with pytest.raises(AccessDenied):
        authorize(store, "nobody", {"sre"})
    with pytest.raises(AccessDenied) as e:
        authorize(store, "perf-01", {"sre"})
    assert e.value.code == "forbidden"
