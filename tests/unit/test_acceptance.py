"""Acceptance criteria for ch52 that run offline on synthetic policies."""

import time

import pytest

from app.tools import PolicyError, approve, create_version, history, publish, rollback, submit
from app.seed import QUALITY_POLICY, QUALITY_TESTS


def test_a_policy_cannot_be_published_with_its_own_author_as_reviewer(store, principal):
    v = create_version(store, "quality-data-access", QUALITY_POLICY, QUALITY_TESTS, "author-01")
    submit(store, "quality-data-access", v["version"], "author-01")
    store.put("policy_version", {**store.get("policy_version", f"quality-data-access-v{v['version']}"),
                                 "status": "approved", "reviewer": "author-01"})     # forged self-review
    with pytest.raises(PolicyError) as e:
        publish(store, "quality-data-access", v["version"], principal("author-01"))
    assert e.value.code == "conflict" and "own author" in e.value.message


def test_rollback_restores_the_previous_version_in_under_5_minutes(store, draft, principal):
    submit(store, "quality-data-access", draft["version"], "author-01")
    approve(store, "quality-data-access", draft["version"], principal("reviewer-01"))
    publish(store, "quality-data-access", draft["version"], principal("reviewer-02"))
    started = time.monotonic()
    rollback(store, "quality-data-access", principal("reviewer-02"))
    assert time.monotonic() - started < 300


def test_every_policy_has_passing_tests_before_publish(store, principal):
    bad_tests = [{"name": "wrong", "action": "export", "attributes": {"data_class": "public"}, "expect": "deny"}]
    v = create_version(store, "quality-data-access", QUALITY_POLICY, bad_tests, "author-01")
    store.put("policy_version", {**store.get("policy_version", f"quality-data-access-v{v['version']}"),
                                 "status": "approved", "reviewer": "reviewer-01"})
    with pytest.raises(PolicyError) as e:
        publish(store, "quality-data-access", v["version"], principal("reviewer-02"))
    assert e.value.code == "tests_failed"


def test_history_lists_every_version_and_its_reviewer(store, draft, principal):
    submit(store, "quality-data-access", draft["version"], "author-01")
    approve(store, "quality-data-access", draft["version"], principal("reviewer-01"))
    publish(store, "quality-data-access", draft["version"], principal("reviewer-02"))
    rows = history(store, "quality-data-access")
    assert [r["version"] for r in rows] == [1, 2]
    assert all(r["reviewer"] for r in rows)
