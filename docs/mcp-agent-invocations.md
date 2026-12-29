# MCP and tool invocations: ch52

This sequence shows how an MCP host calls the tools in `app/mcp_server.py`. Each tool identifies the caller by `principal_id` and runs `authorize` first. `policy.explain_change` is read only. `policy.evaluate` returns a default-deny decision from the published rules. `policy.publish` is the approval check: it needs a reviewer and refuses a version whose author is the reviewer.

```mermaid
sequenceDiagram
  participant H as "MCP host"
  participant MS as "app/mcp_server.py"
  participant T as "app/tools.py"
  participant AG as "app/agent.py PolicyExplainerAgent"
  participant S as "app/store.py Store"
  H->>MS: policy.explain_change(principal_id, name, proposed_text)
  MS->>T: authorize (policy_author or reviewer)
  MS->>AG: explain(name, proposed_text)
  AG-->>MS: added, removed, text (read only)
  MS-->>H: explanation
  H->>MS: policy.publish(principal_id, name, version)
  MS->>T: authorize (reviewer)
  MS->>T: publish(name, version, reviewer)
  alt reviewer is the version's author
    T-->>MS: PolicyError conflict
    MS-->>H: refused
  else version not approved, or tests fail
    T-->>MS: PolicyError conflict or tests_failed
    MS-->>H: refused
  else approved and tests pass
    T->>S: mark previous version superseded, set current
    MS-->>H: published version
  end
```
