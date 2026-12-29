# ch50: Capacity Planning, Resilience and Performance Benchmarking

A test-driver agent ramps synthetic sessions against a model of the agent platform, finds the knee (the load
level where the platform breaches its SLO), names the first bottleneck with a metric, writes the capacity
table for three session sizes, and runs a model-throttling fault drill to measure recovery. The system under
test is the platform, not the agent. Every run is stored.

**Important:** the platform is a deterministic analytic model (`app/tools.py`), not a live system. The numbers
show how the driver plans and reads results. They are not measurements of any real platform.

## Architecture and flow diagrams

Full versions with notes are in [`docs/`](docs/): [architecture](docs/architecture.md), [request flow](docs/request-flow.md), [agentic flow](docs/agentic-flow.md), and [MCP and tool invocations](docs/mcp-agent-invocations.md).

```mermaid
flowchart LR
  GW["Gateway"] --> API["FastAPI routes"]
  API --> AGENT["LoadDriverAgent"]
  AGENT --> TOOLS["Planner and measure"]
  TOOLS --> SUT["System under test (analytic model)"]
  AGENT --> LLM["ReportWriter (offline or Bedrock)"]
  AGENT --> STORE["Store (memory or PostgreSQL)"]
```

```mermaid
sequenceDiagram
  participant C as "Client"
  participant API as "FastAPI"
  participant AG as "LoadDriverAgent"
  C->>API: POST /v1/benchmarks
  API->>AG: benchmark(session_size)
  AG-->>API: knee bracket, bottleneck, report
  API-->>C: 201 BenchmarkOut
```

```mermaid
stateDiagram-v2
  [*] --> PlanLevel
  PlanLevel --> Measure
  Measure --> Evaluate
  Evaluate --> PlanLevel: bracket not narrow, steps below 3
  Evaluate --> Report: bracket narrow or 3 steps used
  Report --> [*]
```

```mermaid
sequenceDiagram
  participant H as "MCP host"
  participant MS as "MCP server"
  H->>MS: benchmark.run(principal_id, session_size)
  MS-->>H: authorize (perf_engineer only), then run
```

## Architecture

- `app/tools.py`: the system-under-test model (`measure`): demand for N sessions of a given length on three
  components (model quota in tokens/s, DB connections, session-store ops/s), utilisation, an M/M/1-style p95
  (`400 ms / (1 - utilisation)`), error rate above capacity. The planner (`next_level`): 100, then x4, then
  bisect the bracket. `throttling_drill`: circuit breaker (open after 3 failed 10 s ticks, half-open probes with
  backoff 30 s doubling to 120 s).
- `app/agent.py`: `LoadDriverAgent`, a plain loop of at most three load steps per benchmark (no LangGraph).
  It records each run and writes the report from measured facts. It cannot change the platform.
- `app/llm.py`: report-writer adapter. `OfflineWriter` is deterministic. `BedrockWriter` is used only when
  `BENCH_MODEL_PROVIDER=bedrock`, and never calls the model under test.
- `app/mcp_server.py`: MCP tools for runs and the capacity table.
- `app/main.py`: FastAPI app.
- Roles: `perf_engineer` (benchmarks), `sre` (fault drills), `capacity_planner` (read). Also `sre` and
  `perf_engineer` may read a drill.
- Store: records in PostgreSQL (`pgvector/pgvector:pg16`) via JSONB, or in memory for tests.

## Endpoints

| Method | Path | Role | Purpose |
|---|---|---|---|
| GET | `/health/live` | none | Liveness |
| GET | `/health/ready` | none | Readiness |
| POST | `/v1/benchmarks` | perf_engineer | Ramp one session size; returns steps, knee bracket, bottleneck, report |
| GET | `/v1/benchmarks` | perf_engineer, sre, capacity_planner | Every stored run (summary) |
| GET | `/v1/benchmarks/{id}/report` | same | The written report (plain text) |
| GET | `/v1/capacity-table` | same | Latest knee and bottleneck per session size |
| POST | `/v1/fault-drills/throttling` | sre | Inject a model-throttling fault; returns recovery seconds and pass/fail |
| GET | `/v1/fault-drills/{id}` | sre, perf_engineer | One stored drill with its timeline |

Swagger UI: `/docs`. OpenAPI: `/openapi.json`. Errors use `{"code", "message"}`.

## MCP tools

- `benchmark.run(principal_id, session_size)`: performance engineer only.
- `capacity.table(principal_id)`: performance engineer, SRE or capacity planner.

## Run with Docker Compose

```
docker compose up --build
curl http://localhost:19050/health/live
open http://localhost:19050/docs
```

Ports: API `19050`, Postgres `25050`. The demo database password is local-only.

## Tests

```
python -m pytest -q tests/unit --cov=app --cov-report=term
```

Measured: **28 passed**, line coverage **91%** of `app/`.

Acceptance criteria covered offline (names in `tests/unit/test_acceptance.py`):
- `test_knee_point_is_found_within_3_load_steps`: the bracket contains the knee found by brute force on the model.
- `test_recovery_after_an_injected_throttling_fault_is_under_2_minutes`: 80 s with the default drill.
- `test_capacity_table_covers_3_session_sizes`
- `test_report_names_the_bottleneck_with_a_metric`
- `test_every_run_is_stored`

Measured results of the default run (synthetic model, offline writer):

| Session size | Turns | Knee bracket (sessions) | Bottleneck at the knee |
|---|---|---|---|
| small | 5 | 400 to 1,600 | model quota tokens/s |
| medium | 20 | 250 to 400 | DB connections |
| large | 50 | 100 to 250 | DB connections |

Fault drill: fault from 60 s to 240 s; the breaker closes at 320 s, so recovery is 80 s (budget 120 s).

## Not exercised

- Distributed Load Testing on AWS, Amazon CloudWatch, AWS Fault Injection Service, AWS Lambda (system under
  test), Amazon Bedrock (model under test) and Amazon S3 (reports) are not called. The fault is simulated in
  the model; nothing is injected into a real service.
- Criteria that need live AWS or real load: a knee found on a real platform, recovery after a real throttling
  fault, the bottleneck evidence from CloudWatch metrics, and reports stored in S3. Production load tests are out
  of scope, and production readiness is not claimed.

## Docker check (recorded)

Run on this machine with `docker compose up -d --build`, then `docker compose down` (exit 0):

- `GET /health/live` returned `{"status":"ok"}` (HTTP 200).
- `POST /v1/benchmarks` as `perf-01` with `{"session_size": "small"}` returned HTTP 201 with a run id and per-step results
  (for example 100 sessions: bottleneck `model_quota_tokens_s`); the capacity knee was 400 to 1600 sessions.
- `GET /v1/capacity-table` as `cap-01` returned HTTP 200 with one row for the small run.
- `POST /v1/fault-drills/throttling` as `sre-01` returned HTTP 201: recovery 80 s, passed true (fault 60 s to 240 s).
- These are simulated results from the deterministic model in the app, not load tests on real infrastructure.
