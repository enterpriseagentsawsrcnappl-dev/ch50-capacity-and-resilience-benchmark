# Request flow: ch50 benchmark run

This sequence follows one call to `POST /v1/benchmarks` through the role check, the load driver's step loop, the platform model and the store. The agent runs at most three load steps, reads the knee from the results, names the bottleneck, asks the writer for a report, and stores the run. The response carries the steps, the knee bracket, the bottleneck and the report.

```mermaid
sequenceDiagram
  participant C as "Client"
  participant API as "app/main.py"
  participant AG as "app/agent.py LoadDriverAgent"
  participant T as "app/tools.py"
  participant W as "app/llm.py ReportWriter"
  participant S as "app/store.py Store"
  C->>API: POST /v1/benchmarks (X-Principal, session_size)
  API->>T: authorize(principal, ROLES_BENCHMARK)
  alt missing or unknown principal, or wrong role
    API-->>C: 401 or 403 {code, message}
  else perf_engineer
    API->>AG: benchmark(session_size, run_id)
    loop up to 3 load steps
      AG->>T: next_level(steps, SLO, error limit)
      AG->>T: measure(sessions, turns)
      AG->>T: breaches(level) and knee_bracket(steps)
    end
    AG->>T: bottleneck_report(level at knee)
    AG->>W: write(facts)
    W-->>AG: report text
    AG->>S: put benchmark_run
    AG-->>API: BenchmarkResult
    API-->>C: 201 BenchmarkOut
  end
```
