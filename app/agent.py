"""Policy-explainer agent: tells a reviewer what a proposed change does, in plain language.

A plain function-calling loop (the approval gate is the reviewer, handled by the lifecycle tools, so no LangGraph).
The agent has read-only tools: it diffs rules, describes them, and reads the current text. It has no publish,
approve or rollback capability, so it cannot publish a policy.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.llm import Explainer
from app.store import Store
from app.tools import current_text, diff_rules, explanation_facts, parse


@dataclass
class Explanation:
    name: str
    added: list[str]
    removed: list[str]
    text: str
    trace: list[str] = field(default_factory=list)


class PolicyExplainerAgent:
    def __init__(self, store: Store, explainer: Explainer) -> None:
        self._store = store
        self._explainer = explainer

    def explain(self, name: str, proposed_text: str) -> Explanation:
        trace = ["read:current_version"]
        parse(proposed_text)                       # a syntax error stops the explanation, it is not guessed at
        current = current_text(self._store, name)
        trace.append("diff:rules")
        d = diff_rules(current, proposed_text)
        text = self._explainer.explain(explanation_facts(self._store, name, proposed_text))
        trace.append("explained")
        return Explanation(name=name, added=d["added"], removed=d["removed"], text=text, trace=trace)
