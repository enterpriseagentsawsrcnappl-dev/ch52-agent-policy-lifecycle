# Architecture: ch52 Agent Policy Lifecycle Service

This diagram shows the policy service's components. The FastAPI routes and the MCP server both call the lifecycle and rule functions in `app/tools.py`. The explainer agent reads the current and proposed text and can only describe a change. Policies are stored as versions in the store, and the explanation adapter defaults to an offline stand-in that calls Amazon Bedrock only when `POLICY_MODEL_PROVIDER=bedrock`.

```mermaid
flowchart LR
  GW["Gateway (X-Principal header)"] --> API["app/main.py FastAPI routes"]
  MCPH["MCP host"] --> MCP["app/mcp_server.py FastMCP tools"]
  API --> TOOLS["app/tools.py rules, tests, lifecycle, roles"]
  MCP --> TOOLS
  API --> AGENT["app/agent.py PolicyExplainerAgent (read only)"]
  MCP --> AGENT
  AGENT --> TOOLS
  AGENT --> LLM["app/llm.py Explainer"]
  LLM --> OFF["OfflineExplainer (default stand-in)"]
  LLM --> BED["BedrockExplainer (Amazon Bedrock, optional)"]
  TOOLS --> STORE["app/store.py Store"]
  STORE --> MEM["MemoryStore (tests and demo)"]
  STORE --> PG["PostgreSQL JSONB (pgvector image in compose)"]
```
