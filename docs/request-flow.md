# Request flow: ch52 explain a proposed change

This sequence follows one call to `POST /v1/policies/{name}/explain` through the role check, the explainer agent, the rule diff and the store. The agent parses the proposed text first, so a syntax error stops the explanation. It reads the published text, diffs the rules and asks the explainer for a plain-language summary. It only reads; it does not write a version.

```mermaid
sequenceDiagram
  participant C as "Client"
  participant API as "app/main.py"
  participant AG as "app/agent.py PolicyExplainerAgent"
  participant T as "app/tools.py"
  participant E as "app/llm.py Explainer"
  participant S as "app/store.py Store"
  C->>API: POST /v1/policies/{name}/explain (X-Principal, proposed text)
  API->>T: authorize (policy_author or reviewer)
  alt missing or unknown principal, or wrong role
    API-->>C: 401 or 403 {code, message}
  else allowed
    API->>AG: explain(name, proposed_text)
    AG->>T: parse(proposed_text)
    alt syntax error
      AG-->>API: error, nothing explained
      API-->>C: 4xx {code, message}
    else parsed
      AG->>T: current_text(name)
      T->>S: get current policy version
      AG->>T: diff_rules(current, proposed)
      AG->>E: explain(explanation_facts)
      E-->>AG: plain-language text
      AG-->>API: Explanation (added, removed, text)
      API-->>C: 200 ExplainOut
    end
  end
```
