"""MCP server exposing the policy tools (Model Context Protocol, official Python SDK / FastMCP).

Run over stdio for an MCP client:  python -m app.mcp_server
The caller is identified by `principal_id`, set by the MCP host from its verified session.
Publishing needs a reviewer and cannot be done by the author; the explainer tool is read only.
"""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from app import tools as policy_tools
from app.agent import PolicyExplainerAgent
from app.config import get_settings
from app.llm import build_explainer
from app.store import Store, build_store

mcp = FastMCP("agent-policy")
_state: dict[str, Any] = {}


def bind_store(store: Store) -> None:
    _state.update(store=store, agent=PolicyExplainerAgent(store, build_explainer(get_settings())))


def _ensure() -> None:
    if "store" not in _state:
        bind_store(build_store(get_settings().database_url))


@mcp.tool(name="policy.explain_change")
def explain_change(principal_id: str, name: str, proposed_text: str) -> dict[str, Any]:
    """Plain-language effect of a proposed policy text against the published version. Author or reviewer."""
    _ensure()
    policy_tools.authorize(_state["store"], principal_id, policy_tools.ROLES_AUTHOR | policy_tools.ROLES_REVIEW)
    r = _state["agent"].explain(name, proposed_text)
    return {"added": r.added, "removed": r.removed, "text": r.text}


@mcp.tool(name="policy.evaluate")
def evaluate(principal_id: str, name: str, action: str, attributes: dict[str, str]) -> dict[str, Any]:
    """Decision for a request against the published policy. Default deny."""
    _ensure()
    policy_tools.authorize(_state["store"], principal_id, policy_tools.ROLES_ANY)
    rules = policy_tools.parse(policy_tools.current_text(_state["store"], name))
    return policy_tools.decide(rules, action, attributes)


@mcp.tool(name="policy.publish")
def publish(principal_id: str, name: str, version: int) -> dict[str, Any]:
    """Publish an approved version. Reviewer role only, and never the version's own author."""
    _ensure()
    reviewer = policy_tools.authorize(_state["store"], principal_id, policy_tools.ROLES_REVIEW)
    return policy_tools.publish(_state["store"], name, version, reviewer)


if __name__ == "__main__":
    mcp.run()
