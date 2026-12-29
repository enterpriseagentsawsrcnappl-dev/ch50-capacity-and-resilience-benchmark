"""Test-driver agent: plans load steps, reads the results, and writes the benchmark report.

A plain loop with at most three load steps per benchmark (no approval gate, so no LangGraph). The agent drives
the system under test and records what it saw; it does not change the platform, the quota or any setting.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.config import Settings
from app.llm import ReportWriter
from app.store import Store
from app.tools import (
    SESSION_SIZES, bottleneck_report, breaches, knee_bracket, measure, next_level, throttling_drill,
)

MAX_STEPS = 3


@dataclass
class BenchmarkResult:
    id: str
    session_size: str
    turns: int
    steps: list[dict[str, Any]]
    knee_lower: int
    knee_upper: int | None
    bottleneck: dict[str, Any] | None
    report: str
    trace: list[str] = field(default_factory=list)


class LoadDriverAgent:
    def __init__(self, store: Store, writer: ReportWriter, settings: Settings) -> None:
        self._store = store
        self._writer = writer
        self._settings = settings

    def benchmark(self, session_size: str, run_id: str) -> BenchmarkResult:
        turns = SESSION_SIZES[session_size]
        steps: list[dict[str, Any]] = []
        trace: list[str] = []
        for i in range(MAX_STEPS):
            level = next_level(steps, self._settings.slo_p95_ms, self._settings.error_limit)
            result = measure(level, turns)
            steps.append(result)
            trace.append(f"step{i + 1}:sessions={level}:breach={breaches(result, self._settings.slo_p95_ms, self._settings.error_limit)}")
            low, high = knee_bracket(steps, self._settings.slo_p95_ms, self._settings.error_limit)
            if high is not None and low > 0 and high - low <= max(1, low // 10):
                break
        low, high = knee_bracket(steps, self._settings.slo_p95_ms, self._settings.error_limit)
        at_knee = next((s for s in steps if s["sessions"] == low), steps[-1])
        bottleneck = bottleneck_report(at_knee)
        facts = [
            f"Session size {session_size} ({turns} turns): knee between {low} and {high if high else 'above the tested range'} "
            f"sessions after {len(steps)} load steps.",
            f"Bottleneck: {bottleneck['metric']}.",
            f"p95 at the knee: {at_knee['p95_ms']} ms against an SLO of {self._settings.slo_p95_ms:.0f} ms.",
        ]
        report = self._writer.write(facts)
        self._store.put("benchmark_run", {"id": run_id, "session_size": session_size, "turns": turns, "steps": steps,
                                          "knee_lower": low, "knee_upper": high, "bottleneck": bottleneck,
                                          "report": report, "trace": trace})
        return BenchmarkResult(run_id, session_size, turns, steps, low, high, bottleneck, report, trace)

    def fault_drill(self, run_id: str, fault_start: int, fault_end: int, horizon: int) -> dict[str, Any]:
        drill = throttling_drill(fault_start, fault_end, horizon)
        passed = drill["recovery_s"] is not None and drill["recovery_s"] < self._settings.recovery_budget_s
        record = {"id": run_id, "recovery_s": drill["recovery_s"], "passed": passed,
                  "fault_start_s": fault_start, "fault_end_s": fault_end, "timeline": drill["timeline"]}
        self._store.put("drill_run", record)
        return record


def capacity_table(store: Store) -> list[dict[str, Any]]:
    """Latest benchmark per session size: knee bracket and bottleneck."""
    latest: dict[str, dict[str, Any]] = {}
    for run in sorted(store.list("benchmark_run"), key=lambda r: r["id"]):
        latest[run["session_size"]] = run
    return [{"session_size": k, "turns": v["turns"], "knee_lower": v["knee_lower"], "knee_upper": v["knee_upper"],
             "bottleneck": v["bottleneck"]["component"] if v["bottleneck"] else None,
             "run_id": v["id"]} for k, v in latest.items()]
