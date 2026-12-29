# ch52: Agent Policy Lifecycle Service

Policies that an agent is held to (scope, data use, approval rules) are kept as versioned text with tests. A
policy author submits a version, a different reviewer approves it, and it is published only if its tests pass.
Rollback restores the previous version in one step, the full history is kept, and an explainer agent describes
each change in plain language. The explainer cannot publish. Policies here are synthetic.

## Architecture and flow diagrams

Full versions with notes are in [`docs/`](docs/): [architecture](docs/architecture.md), [request flow](docs/request-flow.md), [agentic flow](docs/agentic-flow.md), and [MCP and tool invocations](docs/mcp-agent-invocations.md).

```mermaid
flowchart LR
  GW["Gateway"] --> API["FastAPI routes"]
  API --> TOOLS["Rules, tests, lifecycle"]
  API --> AGENT["PolicyExplainerAgent (read only)"]
  AGENT --> TOOLS
  AGENT --> LLM["Explainer (offline or Bedrock)"]
  TOOLS --> STORE["Store (memory or PostgreSQL)"]
```

```mermaid
sequenceDiagram
  participant C as "Client"
  participant API as "FastAPI"
  participant AG as "PolicyExplainerAgent"
  C->>API: POST /v1/policies/{name}/explain
  API->>AG: explain(name, proposed_text)
  AG-->>API: added, removed, plain-language text
  API-->>C: 200 ExplainOut
```

```mermaid
stateDiagram-v2
  [*] --> ParseProposed
  ParseProposed --> ReadCurrent: parsed
  ParseProposed --> Stopped: syntax error
  ReadCurrent --> DiffRules
  DiffRules --> Explain
  Explain --> [*]
```

```mermaid
sequenceDiagram
  participant H as "MCP host"
  participant MS as "MCP server"
  H->>MS: policy.publish(principal_id, name, version)
  MS-->>H: published, or refused (reviewer must differ from author)
```

## Architecture

- `app/tools.py`: a small rule language (`allow|deny <action> when key=value and ...`, first match wins, default
  deny), `run_tests`, the lifecycle (`create_version`, `submit`, `approve`, `publish`, `rollback`, `history`),
  the rule diff, and role checks.
- `app/agent.py`: `PolicyExplainerAgent`, a plain loop with read-only tools (no LangGraph; the approval gate is
  the reviewer, enforced by the lifecycle tools). It has no publish, approve, submit or rollback method.
- `app/llm.py`: explanation adapter. `OfflineExplainer` is deterministic. `BedrockExplainer` is used only with
  `POLICY_MODEL_PROVIDER=bedrock`.
- `app/mcp_server.py`: MCP tools: explain a change, evaluate a request, publish (reviewer only).
- `app/main.py`: FastAPI app.
- Roles: `policy_author` (create, submit), `reviewer` (approve, publish, rollback), `auditor` (history), `service`
  (evaluate). Authors and reviewers may explain a change.
- Store: records in PostgreSQL (`pgvector/pgvector:pg16`) via JSONB, or in memory for tests.

```
create (draft, tests run) -> submit (author only, tests must pass) -> approve (reviewer, not author)
  -> publish (reviewer, not author, approved, tests pass) -> current    rollback: current <-> previous
```

## Endpoints

| Method | Path | Role | Purpose |
|---|---|---|---|
| GET | `/health/live` | none | Liveness |
| GET | `/health/ready` | none | Readiness |
| POST | `/v1/policies` | policy_author | Create a draft version with its tests (422 on bad syntax) |
| GET | `/v1/policies` | any known role | Each policy with its published version |
| POST | `/v1/policies/{name}/versions/{n}/tests/run` | author, reviewer | Run a version's tests |
| POST | `/v1/policies/{name}/versions/{n}/submit` | the author | Submit for review (tests must pass) |
| POST | `/v1/policies/{name}/versions/{n}/approve` | reviewer, not the author | Approve a submitted version |
| POST | `/v1/policies/{name}/versions/{n}/publish` | reviewer, not the author | Publish an approved version with passing tests |
| POST | `/v1/policies/{name}/rollback` | reviewer | Roll back to the previous version in one step |
| GET | `/v1/policies/{name}/history` | auditor, reviewer, author | Every version with author, reviewer and status |
| POST | `/v1/policies/{name}/explain` | author, reviewer | Plain-language effect of a proposed text |
| POST | `/v1/policies/{name}/evaluate` | any known role | Decision for a request (default deny) |

Swagger UI: `/docs`. OpenAPI: `/openapi.json`. Errors use `{"code", "message"}`.

## MCP tools

- `policy.explain_change(principal_id, name, proposed_text)`: author or reviewer.
- `policy.evaluate(principal_id, name, action, attributes)`: any known role.
- `policy.publish(principal_id, name, version)`: reviewer only, never the version's author.

## Run with Docker Compose

```
docker compose up --build
curl http://localhost:19052/health/live
open http://localhost:19052/docs
```

Ports: API `19052`, Postgres `25052`. The demo database password is local-only. On start, version 1 of
`quality-data-access` is published through the real lifecycle (author-01 submits, reviewer-01 approves and publishes).

## Tests

```
python -m pytest -q tests/unit --cov=app --cov-report=term
```

Measured: **32 passed**, line coverage **88%** of `app/`.

Acceptance criteria covered offline (names in `tests/unit/test_acceptance.py`):
- `test_a_policy_cannot_be_published_with_its_own_author_as_reviewer` (a forged self-review is refused)
- `test_rollback_restores_the_previous_version_in_under_5_minutes`
- `test_every_policy_has_passing_tests_before_publish`
- `test_history_lists_every_version_and_its_reviewer`

Safety rules tested: an author cannot approve their own version, only the author submits, the explainer has no
publish capability and explaining does not change the published version, and default deny.

## Not exercised

- Amazon Verified Permissions (the policy store; evaluation here is a local rule engine), AWS CodePipeline (review
  and deploy), AWS CodeCommit or GitHub (version control), AWS Lambda (policy tests) and Amazon S3 (policy history)
  are not called. History is kept in the store.
- Amazon Bedrock (`BedrockExplainer`, only with `POLICY_MODEL_PROVIDER=bedrock`) is not called by any test.
- Criteria that need live AWS: publishing through a real pipeline, evaluation by Verified Permissions for live
  systems, and rollback on real deployments. Writing regulatory policy and production authorization are out of
  scope. Production readiness is not claimed.

## Docker check (recorded)

Run on this machine with `docker compose up -d --build`, then `docker compose down` (exit 0):

- `GET /health/live` returned `{"status":"ok"}` (HTTP 200).
- `POST /v1/policies` as `author-01` (a new draft `dock-check-policy`, version 1) returned HTTP 201, `tests_passed` true.
- `POST /v1/policies/dock-check-policy/versions/1/tests/run` returned HTTP 200: both synthetic test cases passed.
- `POST /v1/policies/quality-data-access/evaluate` as `agent-svc` returned HTTP 200: `read_record` for
  `data_class=internal, role=quality` was `allow` (line 4); `export` for `data_class=patient` was `deny` (line 2).
- `GET /v1/policies/quality-data-access/history` as `auditor-01` returned HTTP 200: version 1, published, with a
  reviewer different from the author.
- In the first pass, a policy draft that was never published was evaluated and returned the default `deny`,
  which is the intended deny-by-default behaviour.
