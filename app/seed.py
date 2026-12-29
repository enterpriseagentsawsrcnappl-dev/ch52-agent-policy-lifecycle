"""Demo data: synthetic principals and one synthetic pharmaceutical-quality data-access policy. No real data."""

from __future__ import annotations

from app.store import Store

PRINCIPALS = [
    {"id": "author-01", "role": "policy_author", "name": "Synthetic policy author"},
    {"id": "reviewer-01", "role": "reviewer", "name": "Synthetic reviewer one"},
    {"id": "reviewer-02", "role": "reviewer", "name": "Synthetic reviewer two"},
    {"id": "auditor-01", "role": "auditor", "name": "Synthetic auditor"},
    {"id": "agent-svc", "role": "service", "name": "Synthetic agent service identity"},
]

QUALITY_POLICY = """# Synthetic quality data-access policy (no real data)
deny export when data_class=patient
allow read_record when data_class=public
allow read_record when data_class=internal and role=quality
allow export when data_class=public
"""

QUALITY_TESTS = [
    {"name": "public read allowed", "action": "read_record", "attributes": {"data_class": "public", "role": "guest"}, "expect": "allow"},
    {"name": "patient export denied", "action": "export", "attributes": {"data_class": "patient", "role": "quality"}, "expect": "deny"},
    {"name": "internal read by quality allowed", "action": "read_record", "attributes": {"data_class": "internal", "role": "quality"}, "expect": "allow"},
    {"name": "patient read denied by default", "action": "read_record", "attributes": {"data_class": "patient", "role": "quality"}, "expect": "deny"},
]


def seed(store: Store) -> None:
    if store.list("principal"):
        return
    for p in PRINCIPALS:
        store.put("principal", p)
    # Version 1 goes through the real lifecycle: author submits, a different reviewer approves and publishes.
    from app.tools import approve, create_version, publish, submit

    v = create_version(store, "quality-data-access", QUALITY_POLICY, QUALITY_TESTS, "author-01")
    submit(store, "quality-data-access", v["version"], "author-01")
    approve(store, "quality-data-access", v["version"], store.get("principal", "reviewer-01"))
    publish(store, "quality-data-access", v["version"], store.get("principal", "reviewer-01"))
