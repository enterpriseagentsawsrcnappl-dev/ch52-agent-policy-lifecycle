AUTHOR = {"X-Principal": "author-01"}
REV1 = {"X-Principal": "reviewer-01"}
REV2 = {"X-Principal": "reviewer-02"}
AUDITOR = {"X-Principal": "auditor-01"}
from app.seed import QUALITY_POLICY, QUALITY_TESTS  # noqa: E402

NEW_TEXT = QUALITY_POLICY + "allow read_record when data_class=internal and role=auditor\n"


def _body(text=NEW_TEXT):
    return {"name": "quality-data-access", "text": text, "tests": QUALITY_TESTS}


def test_health_live(client):
    assert client.get("/health/live").json() == {"status": "ok"}


def test_reviewer_cannot_create_a_version(client):
    assert client.post("/v1/policies", json=_body(), headers=REV1).status_code == 403


def test_full_lifecycle_over_the_api(client):
    v = client.post("/v1/policies", json=_body(), headers=AUTHOR).json()
    assert v["status"] == "draft" and v["version"] == 2
    assert client.post(f"/v1/policies/quality-data-access/versions/2/submit", headers=AUTHOR).json()["status"] == "submitted"
    assert client.post(f"/v1/policies/quality-data-access/versions/2/approve", headers=REV1).json()["reviewer"] == "reviewer-01"
    published = client.post(f"/v1/policies/quality-data-access/versions/2/publish", headers=REV2).json()
    assert published["status"] == "published"


def test_author_cannot_approve_or_publish(client):
    client.post("/v1/policies", json=_body(), headers=AUTHOR)
    client.post("/v1/policies/quality-data-access/versions/2/submit", headers=AUTHOR)
    assert client.post("/v1/policies/quality-data-access/versions/2/approve", headers=AUTHOR).status_code == 403


def test_publish_without_approval_is_a_conflict(client):
    client.post("/v1/policies", json=_body(), headers=AUTHOR)
    assert client.post("/v1/policies/quality-data-access/versions/2/publish", headers=REV1).status_code == 409


def test_rollback_endpoint_returns_to_the_previous_version(client):
    client.post("/v1/policies", json=_body(), headers=AUTHOR)
    client.post("/v1/policies/quality-data-access/versions/2/submit", headers=AUTHOR)
    client.post("/v1/policies/quality-data-access/versions/2/approve", headers=REV1)
    client.post("/v1/policies/quality-data-access/versions/2/publish", headers=REV2)
    r = client.post("/v1/policies/quality-data-access/rollback", headers=REV2)
    assert r.status_code == 200 and r.json()["current_version"] == 1 and r.json()["elapsed_ms"] < 300000


def test_evaluate_is_default_deny(client):
    r = client.post("/v1/policies/quality-data-access/evaluate", json={"action": "delete_record", "attributes": {}}, headers=AUTHOR)
    assert r.json()["decision"] == "deny" and r.json()["rule"] == "default-deny"


def test_explain_reports_the_added_rule(client):
    r = client.post("/v1/policies/quality-data-access/explain", json={"text": NEW_TEXT}, headers=AUTHOR)
    assert r.status_code == 200 and r.json()["added"] and "allows" in r.json()["text"]


def test_auditor_reads_history_but_cannot_create(client):
    assert client.get("/v1/policies/quality-data-access/history", headers=AUDITOR).status_code == 200
    assert client.post("/v1/policies", json=_body(), headers=AUDITOR).status_code == 403


def test_bad_policy_text_is_rejected_with_422(client):
    assert client.post("/v1/policies", json=_body("allow read_record when broken"), headers=AUTHOR).status_code == 422


def test_openapi_documents_every_route(client):
    spec = client.get("/openapi.json").json()
    for path in ("/v1/policies", "/v1/policies/{name}/versions/{n}/publish", "/v1/policies/{name}/rollback",
                 "/v1/policies/{name}/history", "/v1/policies/{name}/evaluate"):
        assert path in spec["paths"]
        assert "summary" in next(iter(spec["paths"][path].values()))
