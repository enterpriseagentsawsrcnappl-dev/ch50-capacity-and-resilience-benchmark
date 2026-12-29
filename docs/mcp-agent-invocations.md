# MCP and tool invocations: ch50

This sequence shows how an MCP host calls the tools in `app/mcp_server.py`. Each tool identifies the caller by `principal_id` and runs `authorize` with its allowed roles before any work. `benchmark.run` starts the load driver, and `capacity.table` only reads the latest results. Neither tool changes the platform model.

```mermaid
sequenceDiagram
  participant H as "MCP host"
  participant MS as "app/mcp_server.py"
  participant T as "app/tools.py"
  participant AG as "app/agent.py LoadDriverAgent"
  participant S as "app/store.py Store"
  H->>MS: benchmark.run(principal_id, session_size)
  MS->>T: authorize(principal_id, ROLES_BENCHMARK)
  alt not perf_engineer
    MS-->>H: AccessDenied forbidden
  else perf_engineer
    MS->>AG: benchmark(session_size, run_id)
    AG->>S: put benchmark_run
    MS-->>H: id, knee_lower, knee_upper, bottleneck
  end
  H->>MS: capacity.table(principal_id)
  MS->>T: authorize(principal_id, ROLES_READ)
  MS->>S: list benchmark_run
  MS-->>H: latest knee and bottleneck per size
```
