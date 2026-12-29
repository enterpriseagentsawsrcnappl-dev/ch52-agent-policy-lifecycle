import asyncio

from app import mcp_server
from app.seed import seed
from app.store import MemoryStore


def _bind():
    s = MemoryStore()
    seed(s)
    mcp_server.bind_store(s)


def test_mcp_server_exposes_three_policy_tools():
    names = {t.name for t in asyncio.run(mcp_server.mcp.list_tools())}
    assert names == {"policy.explain_change", "policy.evaluate", "policy.publish"}


def test_mcp_evaluate_is_default_deny():
    _bind()
    out = asyncio.run(mcp_server.mcp.call_tool("policy.evaluate", {"principal_id": "agent-svc", "name": "quality-data-access",
                                                                   "action": "delete_record", "attributes": {}}))
    assert "deny" in str(out)
