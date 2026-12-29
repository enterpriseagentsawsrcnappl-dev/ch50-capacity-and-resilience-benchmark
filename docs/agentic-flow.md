# Agentic flow: ch50 LoadDriverAgent

This state diagram shows the test-driver agent's loop in `app/agent.py`. It is a plain loop with no approval gate and at most three load steps per benchmark. Each step plans a level, measures it, and checks whether the knee bracket is narrow enough to stop. The agent drives the system under test and records what it saw; it never changes the platform, the quota or any setting.

```mermaid
stateDiagram-v2
  [*] --> PlanLevel
  PlanLevel: next_level (100, then x4, then bisect)
  PlanLevel --> Measure
  Measure: measure(sessions, turns)
  Measure --> Evaluate
  Evaluate: breaches and knee_bracket
  Evaluate --> PlanLevel: steps below 3 and bracket not narrow
  Evaluate --> Report: bracket narrow or 3 steps used
  Report: bottleneck_report, then writer.write(facts)
  Report --> Stored
  Stored: store.put("benchmark_run")
  Stored --> [*]
```
