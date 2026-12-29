# Agentic flow: ch52 PolicyExplainerAgent

This state diagram shows the explainer agent's loop in `app/agent.py`. It is a plain loop with read-only tools and no approval gate; the approval gate is the reviewer, enforced by the lifecycle tools. The agent parses the proposed text, reads the current version, diffs the rules and explains the change. It has no publish, approve, submit or rollback step, so it cannot publish a policy.

```mermaid
stateDiagram-v2
  [*] --> ParseProposed
  ParseProposed: parse(proposed_text)
  ParseProposed --> Stopped: syntax error
  ParseProposed --> ReadCurrent: parsed
  ReadCurrent: current_text(name)
  ReadCurrent --> DiffRules
  DiffRules: diff_rules(current, proposed)
  DiffRules --> Explain
  Explain: explainer.explain(explanation_facts)
  Explain --> Done
  Done: Explanation returned (read only)
  Done --> [*]
  Stopped --> [*]
```
