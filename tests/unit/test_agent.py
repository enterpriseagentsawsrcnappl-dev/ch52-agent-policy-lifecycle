def test_explanation_describes_an_added_rule_in_plain_language(explainer_agent):
    proposed = "deny export when data_class=patient\nallow export when data_class=public\nallow read_record when data_class=public\n" \
               "allow read_record when data_class=internal and role=quality\nallow read_record when data_class=internal and role=auditor\n"
    r = explainer_agent.explain("quality-data-access", proposed)
    assert r.added == ["allow read_record when data_class=internal and role=auditor"]
    assert "The policy allows 'read_record' when data_class is internal and role is auditor." in r.text


def test_explanation_reports_removed_rules(explainer_agent):
    r = explainer_agent.explain("quality-data-access", "allow read_record when data_class=public\n")
    assert "deny export when data_class=patient" in r.removed
    assert "Removes: The policy denies 'export' when data_class is patient." in r.text


def test_the_explainer_has_no_publish_capability(explainer_agent):
    assert not any(hasattr(explainer_agent, name) for name in ("publish", "approve", "rollback", "submit"))


def test_explaining_does_not_change_the_published_version(explainer_agent, store):
    before = store.get("policy", "quality-data-access")["current_version"]
    explainer_agent.explain("quality-data-access", "allow read_record when data_class=public\n")
    assert store.get("policy", "quality-data-access")["current_version"] == before
