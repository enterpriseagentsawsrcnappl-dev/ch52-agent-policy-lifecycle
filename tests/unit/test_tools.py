import pytest

from app.tools import PolicyError, create_version, decide, history, parse, rollback, run_tests, submit, approve, publish
from app.seed import QUALITY_POLICY, QUALITY_TESTS


def test_bad_syntax_is_reported_with_its_line_number():
    with pytest.raises(PolicyError) as e:
        parse("allow read_record\nwhen data_class=public")
    assert e.value.code == "syntax" and "line" in e.value.message


def test_no_matching_rule_means_deny():
    rules = parse(QUALITY_POLICY)
    assert decide(rules, "delete_record", {})["decision"] == "deny"


def test_the_first_matching_rule_decides():
    rules = parse(QUALITY_POLICY)
    assert decide(rules, "export", {"data_class": "patient"})["decision"] == "deny"
    assert decide(rules, "export", {"data_class": "public"})["decision"] == "allow"


def test_tests_report_each_case():
    report = run_tests(QUALITY_POLICY, QUALITY_TESTS)
    assert report["passed"] and len(report["results"]) == len(QUALITY_TESTS)


def test_a_wrong_expectation_fails_the_suite():
    bad = [{"name": "wrong", "action": "export", "attributes": {"data_class": "public"}, "expect": "deny"}]
    assert run_tests(QUALITY_POLICY, bad)["passed"] is False


def test_versions_are_numbered_per_policy(store, draft):
    assert draft["version"] == 2 and draft["status"] == "draft"


def test_only_the_author_can_submit(store, draft):
    with pytest.raises(PolicyError) as e:
        submit(store, "quality-data-access", draft["version"], "reviewer-01")
    assert e.value.code == "forbidden"


def test_an_author_cannot_approve_their_own_version(store, draft, principal):
    submit(store, "quality-data-access", draft["version"], "author-01")
    with pytest.raises(PolicyError) as e:
        approve(store, "quality-data-access", draft["version"], principal("author-01"))
    assert e.value.code == "conflict"


def test_publish_needs_an_approved_version(store, draft, principal):
    with pytest.raises(PolicyError):
        publish(store, "quality-data-access", draft["version"], principal("reviewer-01"))


def test_rollback_restores_the_previous_version_in_one_step(store, draft, principal):
    submit(store, "quality-data-access", draft["version"], "author-01")
    approve(store, "quality-data-access", draft["version"], principal("reviewer-01"))
    publish(store, "quality-data-access", draft["version"], principal("reviewer-02"))
    result = rollback(store, "quality-data-access", principal("reviewer-02"))
    assert result["current_version"] == 1 and result["rolled_back_from"] == 2


def test_history_lists_every_version_with_its_reviewer(store, draft, principal):
    submit(store, "quality-data-access", draft["version"], "author-01")
    approve(store, "quality-data-access", draft["version"], principal("reviewer-01"))
    rows = {h["version"]: h for h in history(store, "quality-data-access")}
    assert rows[1]["reviewer"] == "reviewer-01" and rows[2]["reviewer"] == "reviewer-01"
