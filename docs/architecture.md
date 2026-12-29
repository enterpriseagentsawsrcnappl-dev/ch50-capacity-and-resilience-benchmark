# Architecture: ch50 Capacity Planning, Resilience and Performance Benchmarking

This diagram shows how the benchmark service drives load against an analytic model of the agent platform. The FastAPI routes and the MCP server both call the load-driver agent, which uses the planner and measurement functions in `app/tools.py`. The system under test is that model, a local stand-in for a live platform. The report writer defaults to an offline stand-in and calls Amazon Bedrock only when configured, never the system under test.

```mermaid
flowchart LR
  GW["Gateway (X-Principal header)"] --> API["app/main.py FastAPI routes"]
  MCPH["MCP host"] --> MCP["app/mcp_server.py FastMCP tools"]
  API --> AGENT["app/agent.py LoadDriverAgent"]
  MCP --> AGENT
  AGENT --> TOOLS["app/tools.py planner, measure, knee, drill"]
  TOOLS --> SUT["System under test (analytic model, local stand-in)"]
  AGENT --> LLM["app/llm.py ReportWriter"]
  LLM --> OFF["OfflineWriter (default)"]
  LLM --> BED["BedrockWriter (Amazon Bedrock, optional)"]
  AGENT --> STORE["app/store.py Store"]
  STORE --> MEM["MemoryStore (tests and demo)"]
  STORE --> PG["PostgreSQL JSONB (pgvector image in compose)"]
  CFG["app/config.py Settings"] --> AGENT
```
