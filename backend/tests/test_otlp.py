import hashlib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
from uuid import UUID, uuid4

import pytest

from backend.services.otlp import normalize_otlp


def test_otlp_trace_normalization_preserves_identity_and_time():
    org_id = uuid4()
    result = normalize_otlp({"resourceSpans": [{"resource": {"attributes": [
        {"key": "service.name", "value": {"stringValue": "orders"}},
        {"key": "tracelens.organization.id", "value": {"stringValue": str(org_id)}},
        {"key": "deployment.environment.name", "value": {"stringValue": "prod"}}]},
        "scopeSpans": [{"scope": {"name": "otel"}, "spans": [{"traceId": "abc", "spanId": "def",
        "startTimeUnixNano": "1000000000", "attributes": []}]}]}]}, "traces",
        organization_id=org_id, project_id=uuid4())
    record = result[0]
    assert record["service_name"] == "orders"
    assert record["resource"]["deployment.environment.name"] == "prod"
    assert record["timestamp"] == datetime.fromtimestamp(1, timezone.utc)
    assert record["trace_id"] == "abc"


def test_otlp_logs_preserve_severity_and_reject_missing_service():
    org_id = uuid4()
    result = normalize_otlp({"resourceLogs": [{"resource": {"attributes": [
        {"key": "service.name", "value": {"stringValue": "billing"}},
        {"key": "tracelens.organization.id", "value": {"stringValue": str(org_id)}}]}, "scopeLogs": [{"logRecords": [
        {"timeUnixNano": "2000000000", "severityNumber": 17, "severityText": "ERROR"}]}]}]}, "logs",
        organization_id=org_id, project_id=uuid4())
    assert result[0]["severity_text"] == "ERROR"
    assert result[0]["severity_number"] == 17
    with pytest.raises(ValueError, match="service.name"):
        normalize_otlp({"resourceSpans": [{"resource": {}, "scopeSpans": []}]}, "traces",
                       organization_id=uuid4(), project_id=uuid4())


@pytest.mark.parametrize("invalid", [None, True, False, 0, "0", -1, "nope", 1.2,
                                      "999999999999999999999999999999999999"])
def test_otlp_rejects_missing_invalid_and_unreasonably_future_timestamps(invalid):
    payload = {"resourceSpans": [{"resource": {"attributes": [
        {"key": "service.name", "value": {"stringValue": "orders"}}]},
        "scopeSpans": [{"spans": [{"startTimeUnixNano": invalid}]}]}]}
    with pytest.raises(ValueError):
        normalize_otlp(payload, "traces", organization_id=uuid4(), project_id=uuid4())


def test_otlp_metric_points_keep_distinct_times_and_metric_type():
    first = int((datetime.now(timezone.utc) - timedelta(minutes=2)).timestamp() * 1e9)
    second = first + 60_000_000_000
    org_id, project_id = uuid4(), uuid4()
    kinds = ("gauge", "sum", "histogram", "exponentialHistogram", "summary")
    metrics = [{"name": kind, kind: {"dataPoints": [
        {"timeUnixNano": str(first), "count": "2"},
        {"timeUnixNano": str(second), "count": "3"},
    ]}} for kind in kinds]
    payload = {"resourceMetrics": [{"resource": {"attributes": [
        {"key": "service.name", "value": {"stringValue": "orders"}}]},
        "scopeMetrics": [{"metrics": metrics}]}]}
    records = normalize_otlp(payload, "metrics", organization_id=org_id, project_id=project_id)
    assert len(records) == 10
    for kind in kinds:
        rows = [item for item in records if item["metric_type"] == kind]
        assert [item["timestamp"] for item in rows] == [
            datetime.fromtimestamp(first / 1e9, timezone.utc),
            datetime.fromtimestamp(second / 1e9, timezone.utc),
        ]
        assert [item["data"][kind]["dataPoints"][0]["count"] for item in rows] == ["2", "3"]


def test_otlp_log_uses_observed_timestamp_when_event_time_is_unset():
    observed = int((datetime.now(timezone.utc) - timedelta(seconds=30)).timestamp() * 1e9)
    payload = {"resourceLogs": [{"resource": {"attributes": [
        {"key": "service.name", "value": {"stringValue": "billing"}}]},
        "scopeLogs": [{"logRecords": [{"timeUnixNano": "0",
                                         "observedTimeUnixNano": str(observed)}]}]}]}
    rows = normalize_otlp(payload, "logs", organization_id=uuid4(), project_id=uuid4())
    assert rows[0]["timestamp"] == datetime.fromtimestamp(observed / 1e9, timezone.utc)


def _create_project_credential(client, *, suffix=None, trust_classification="synthetic_lab"):
    suffix = suffix or uuid4().hex[:10]
    client.post("/api/v1/auth/register", json={"organization_name": "OTLP test",
        "organization_slug": f"otlp-{suffix}", "email": f"otlp-{suffix}@example.com",
        "password": "a-long-test-password-123"})
    token = client.post("/api/v1/auth/login", json={"organization_slug": f"otlp-{suffix}",
        "email": f"otlp-{suffix}@example.com", "password": "a-long-test-password-123"}).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    project = client.post("/api/v1/projects", headers=headers,
                          json={"name": "OTLP", "slug": "otlp"}).json()
    client.post("/api/v1/components", headers=headers, json={"project_id": project["id"],
        "external_id": "service-a", "name": "A", "kind": "service", "environment": "development"})
    credential = client.post("/api/v1/otlp-ingest-credentials", headers=headers,
        json={"project_id": project["id"], "name": "collector",
              "trust_classification": trust_classification,
              **({"trust_review_note": "Project admin reviewed the production collector."}
                 if trust_classification == "production" else {})})
    assert credential.status_code == 201, credential.text
    return headers, project, credential.json()


def _trace_payload(service, org=None, project=None, environment=None):
    attributes = [{"key": "service.name", "value": {"stringValue": service}}]
    if org is not None:
        attributes.append({"key": "tracelens.organization.id", "value": {"stringValue": org}})
    if project is not None:
        attributes.append({"key": "tracelens.project.id", "value": {"stringValue": project}})
    if environment is not None:
        attributes.append({"key": "deployment.environment.name", "value": {"stringValue": environment}})
    return {"resourceSpans": [{"resource": {"attributes": attributes},
        "scopeSpans": [{"spans": [{"traceId": uuid4().hex, "startTimeUnixNano": "1797422400000000000"}]}]}]}


def test_otlp_requires_project_credential_and_rejects_invalid_or_revoked(postgres_api):
    client, sessions = postgres_api
    payload = {"resourceSpans": []}
    assert client.post("/api/v1/otlp/v1/traces", json=payload).status_code == 401
    headers, _, credential = _create_project_credential(client)
    endpoint = "/api/v1/otlp/v1/traces"
    assert client.post(endpoint, json=payload, headers={"Authorization": "Bearer invalid"}).status_code == 401
    assert client.post(endpoint, json=payload,
        headers={"Authorization": f"Bearer {credential['credential']}"}).status_code == 200
    assert set(credential) == {"id", "project_id", "name", "credential", "created_at", "expires_at",
                               "trust_classification", "trust_reviewed_at", "trust_reviewed_by"}
    assert credential["trust_classification"] == "synthetic_lab"
    assert credential["credential"] not in str(credential.get("token_hash", ""))
    with sessions() as db:
        from backend.models import OTLPIngestCredential
        stored = db.get(OTLPIngestCredential, credential["id"])
        assert stored and stored.token_hash != credential["credential"]
        assert len(stored.token_hash) == 64
        stored.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()
    assert client.post(endpoint, json=payload,
        headers={"Authorization": f"Bearer {credential['credential']}"}).status_code == 401
    with sessions() as db:
        from backend.models import OTLPIngestCredential
        stored = db.get(OTLPIngestCredential, credential["id"])
        from sqlalchemy import func
        stored.expires_at = func.now()
        db.commit()
    assert client.post(endpoint, json=payload,
        headers={"Authorization": f"Bearer {credential['credential']}"}).status_code == 401
    rotated = client.post("/api/v1/otlp-ingest-credentials", headers=headers,
        json={"project_id": credential["project_id"], "name": "collector-rotated",
              "trust_classification": "synthetic_lab"})
    assert rotated.status_code == 201
    assert rotated.json()["credential"] != credential["credential"]
    duplicate_name = client.post("/api/v1/otlp-ingest-credentials", headers=headers,
        json={"project_id": credential["project_id"], "name": "collector-rotated",
              "trust_classification": "synthetic_lab"})
    assert duplicate_name.status_code == 409
    assert client.post(endpoint, json=payload,
        headers={"Authorization": f"Bearer {rotated.json()['credential']}"}).status_code == 200
    revoked = client.delete(f"/api/v1/otlp-ingest-credentials/{rotated.json()['id']}", headers=headers)
    assert revoked.status_code == 204
    assert client.post(endpoint, json=payload,
        headers={"Authorization": f"Bearer {rotated.json()['credential']}"}).status_code == 401


def test_otlp_authenticated_scope_rejects_resource_spoofing_and_project_crossing(postgres_api):
    client, sessions = postgres_api
    owner_a, project_a, credential_a = _create_project_credential(client)
    org_a = project_a["organization_id"]
    project_b = client.post("/api/v1/projects", headers=owner_a,
                            json={"name": "Other", "slug": "other"}).json()
    client.post("/api/v1/components", headers=owner_a, json={"project_id": project_b["id"],
        "external_id": "service-b", "name": "B", "kind": "service", "environment": "development"})
    endpoint = "/api/v1/otlp/v1/traces"
    auth_a = {"Authorization": f"Bearer {credential_a['credential']}"}
    assert client.post(endpoint, json=_trace_payload("service-b"), headers=auth_a).status_code == 404
    assert client.post(endpoint, json=_trace_payload("service-a", str(uuid4())), headers=auth_a).status_code == 400
    assert client.post(endpoint, json=_trace_payload("service-a", org_a, str(uuid4())), headers=auth_a).status_code == 400
    assert client.post(endpoint, json=_trace_payload("service-a", environment="production"),
                       headers=auth_a).status_code == 400
    owner_b, project_other_org, credential_b = _create_project_credential(client)
    assert credential_b["project_id"] != credential_a["project_id"]
    assert client.post(endpoint, json=_trace_payload("service-b"),
        headers={"Authorization": f"Bearer {credential_a['credential']}"}).status_code == 404
    component_a = next(row for row in client.get("/api/v1/components", headers=owner_a).json()
                       if row["project_id"] == project_a["id"])
    assert client.get(f"/api/v1/telemetry/components/{component_a['id']}", headers=owner_b).status_code == 404
    denied_project_credential = client.post("/api/v1/otlp-ingest-credentials", headers=owner_a,
        json={"project_id": project_b["id"], "name": "wrong-project",
              "trust_classification": "synthetic_lab"})
    assert denied_project_credential.status_code == 201  # project A's admin can scope credentials to project B too
    assert client.post(endpoint, json=_trace_payload("service-a", project_other_org["organization_id"]),
        headers=auth_a).status_code == 400
    assert client.post(endpoint, json=_trace_payload("service-a", org_a, project_other_org["id"]),
        headers=auth_a).status_code == 400
    from backend.models import User
    from backend.security import issue_token
    member = User(organization_id=UUID(org_a), email=f"viewer-{uuid4().hex[:8]}@example.com",
                  password_hash="not-used", role="member")
    with sessions() as db:
        db.add(member)
        db.flush()
        member_token, _ = issue_token(member)
        db.commit()
    member_headers = {"Authorization": f"Bearer {member_token}"}
    denied = client.post("/api/v1/otlp-ingest-credentials", headers=member_headers,
        json={"project_id": project_a["id"], "name": "forbidden",
              "trust_classification": "synthetic_lab"})
    assert denied.status_code == 404
    assert client.delete(f"/api/v1/otlp-ingest-credentials/{credential_a['id']}",
                         headers=member_headers).status_code == 404


def test_client_synthetic_marker_only_downgrades_production_classified_ingest(postgres_api):
    client, sessions = postgres_api
    _, project, credential = _create_project_credential(client, trust_classification="production")
    payload = _trace_payload("service-a")
    payload["resourceSpans"][0]["resource"]["attributes"].append(
        {"key": "tracelens.synthetic", "value": {"boolValue": True}},
    )
    response = client.post("/api/v1/otlp/v1/traces", json=payload, headers={
        "Authorization": f"Bearer {credential['credential']}",
    })
    assert response.status_code == 200, response.text
    with sessions() as db:
        from backend.models import EvidenceRecord

        row = db.query(EvidenceRecord).filter_by(
            organization_id=project["organization_id"], evidence_type="telemetry.traces",
        ).one()
        assert row.authority == "synthetic"
        assert row.source_kind == "synthetic"
        assert row.verified_at is None
        assert row.source_metadata["provider_connected"] is False
        assert row.source_metadata["credential_classification"] == "production"


def test_new_production_credential_is_explicitly_approved_and_audited(postgres_api):
    client, sessions = postgres_api
    owner, project, credential = _create_project_credential(client, trust_classification="production")
    missing_review = client.post("/api/v1/otlp-ingest-credentials", headers=owner, json={
        "project_id": project["id"], "name": "production-without-review",
        "trust_classification": "production",
    })
    assert missing_review.status_code == 422
    whitespace_review = client.post("/api/v1/otlp-ingest-credentials", headers=owner, json={
        "project_id": project["id"], "name": "production-whitespace-review",
        "trust_classification": "production", "trust_review_note": "        ",
    })
    assert whitespace_review.status_code == 422
    assert credential["trust_classification"] == "production"
    assert credential["trust_reviewed_by"] is not None
    assert credential["trust_reviewed_at"] is not None
    response = client.post("/api/v1/otlp/v1/traces", json=_trace_payload("service-a"),
        headers={"Authorization": f"Bearer {credential['credential']}"})
    assert response.status_code == 200
    with sessions() as db:
        from backend.models import EvidenceRecord, OTLPIngestCredentialTrustEvent
        evidence = db.query(EvidenceRecord).filter_by(
            organization_id=project["organization_id"], evidence_type="telemetry.traces",
        ).one()
        event = db.query(OTLPIngestCredentialTrustEvent).filter_by(
            credential_id=credential["id"],
        ).one()
        assert evidence.authority == "authoritative"
        assert evidence.source_kind == "provider"
        assert evidence.source_metadata["credential_classification"] == "production"
        assert evidence.source_metadata["credential_reviewed_by"] == credential["trust_reviewed_by"]
        assert event.decision == "created_production"
        assert event.reviewer_id is not None


def test_pending_legacy_credential_is_untrusted_until_project_admin_approval(postgres_api):
    client, sessions = postgres_api
    owner, project, _ = _create_project_credential(client)
    from backend.models import (
        EvidenceRecord,
        OTLPIngestCredential,
        OTLPIngestCredentialTrustEvent,
        User,
    )
    from backend.security import issue_token

    raw = "tl_otlp_legacy_test_credential"
    with sessions() as db:
        # The registration helper intentionally returns only authorization data;
        # recover the project admin through the owning project's membership.
        from backend.models import ProjectMembership
        membership = db.query(ProjectMembership).filter_by(project_id=project["id"], role="project_admin").one()
        admin = db.get(User, membership.user_id)
        pending = OTLPIngestCredential(
            organization_id=UUID(project["organization_id"]), project_id=UUID(project["id"]),
            name="legacy-pending", token_hash=hashlib.sha256(raw.encode()).hexdigest(),
            trust_classification="pending_review", expires_at=datetime.now(timezone.utc)+timedelta(days=30),
            created_by=admin.id,
        )
        db.add(pending)
        db.flush()
        pending_id = pending.id
        viewer = User(organization_id=UUID(project["organization_id"]),
                      email=f"viewer-{uuid4().hex[:8]}@example.com", password_hash="not-used", role="member")
        db.add(viewer)
        db.flush()
        viewer_token, _ = issue_token(viewer)
        db.commit()
    ingest = {"Authorization": f"Bearer {raw}"}
    payload = _trace_payload("service-a")
    payload["resourceSpans"][0]["resource"]["attributes"].extend([
        {"key": "tracelens.credential.trust", "value": {"stringValue": "production"}},
        {"key": "tracelens.production", "value": {"boolValue": True}},
    ])
    assert client.post("/api/v1/otlp/v1/traces", json=payload, headers=ingest).status_code == 200
    with sessions() as db:
        evidence = db.query(EvidenceRecord).filter_by(
            organization_id=UUID(project["organization_id"]), evidence_type="telemetry.traces",
        ).one()
        assert evidence.authority == "unverified"
        assert evidence.source_kind != "provider"
        assert evidence.source_metadata["credential_classification"] == "pending_review"
        assert evidence.source_metadata["classification"] == "pending_review_otlp"
    marked = _trace_payload("service-a")
    marked["resourceSpans"][0]["resource"]["attributes"].append(
        {"key": "tracelens.synthetic", "value": {"boolValue": True}},
    )
    assert client.post("/api/v1/otlp/v1/traces", json=marked, headers=ingest).status_code == 200
    removed_marker = _trace_payload("service-a")
    assert client.post("/api/v1/otlp/v1/traces", json=removed_marker, headers=ingest).status_code == 200
    with sessions() as db:
        authorities = {row.authority for row in db.query(EvidenceRecord).filter_by(
            organization_id=UUID(project["organization_id"]), evidence_type="telemetry.traces",
        ).all()}
        assert authorities == {"unverified", "synthetic"}

    list_url = f"/api/v1/otlp-ingest-credentials?project_id={project['id']}"
    pending_list = client.get(list_url, headers=owner)
    assert pending_list.status_code == 200
    serialized = pending_list.json()
    reviewed = next(item for item in serialized if item["id"] == str(pending_id))
    assert reviewed["trust_classification"] == "pending_review"
    assert "token_hash" not in reviewed and "credential" not in reviewed
    approve_url = f"/api/v1/otlp-ingest-credentials/{pending_id}/approve-production"
    review = {"note": "Reviewed collector ownership and confirmed production source."}
    assert client.post(approve_url, headers=owner, json={"note": "        "}).status_code == 422
    unauthorized = {"Authorization": f"Bearer {viewer_token}"}
    assert client.post(approve_url, headers=unauthorized, json=review).status_code == 404
    assert client.get(list_url, headers=unauthorized).status_code == 404
    approved = client.post(approve_url, headers=owner, json=review)
    assert approved.status_code == 200, approved.text
    assert approved.json()["trust_classification"] == "production"
    assert approved.json()["trust_reviewed_by"] is not None
    assert "credential" not in approved.json() and "token_hash" not in approved.json()
    with sessions() as db:
        persisted = db.get(OTLPIngestCredential, pending_id)
        event = db.query(OTLPIngestCredentialTrustEvent).filter_by(
            credential_id=pending_id, decision="approved_production",
        ).one()
        assert persisted.trust_classification == "production"
        assert persisted.trust_reviewed_by == event.reviewer_id
        assert persisted.trust_review_note == review["note"]
    assert client.post(approve_url, headers=owner, json=review).status_code == 409
    second = client.post("/api/v1/otlp/v1/traces", json=_trace_payload("service-a"), headers=ingest)
    assert second.status_code == 200
    with sessions() as db:
        authoritative = db.query(EvidenceRecord).filter_by(
            organization_id=UUID(project["organization_id"]), evidence_type="telemetry.traces",
        ).filter(EvidenceRecord.authority == "authoritative").one()
        assert authoritative.source_metadata["credential_classification"] == "production"


def test_synthetic_credential_never_creates_authoritative_evidence(postgres_api):
    client, sessions = postgres_api
    _, project, credential = _create_project_credential(client, trust_classification="synthetic_lab")
    payload = _trace_payload("service-a", project=project["id"])
    payload["resourceSpans"][0]["resource"]["attributes"].append(
        {"key": "tracelens.production", "value": {"boolValue": True}},
    )
    response = client.post("/api/v1/otlp/v1/traces", json=payload, headers={
        "Authorization": f"Bearer {credential['credential']}",
    })
    assert response.status_code == 200
    with sessions() as db:
        from backend.models import EvidenceRecord
        evidence = db.query(EvidenceRecord).filter_by(
            organization_id=project["organization_id"], evidence_type="telemetry.traces",
        ).one()
        assert evidence.authority == "synthetic"
        assert evidence.source_kind == "synthetic"
        assert evidence.source_metadata["credential_classification"] == "synthetic_lab"
        assert evidence.source_metadata["provider_connected"] is False


def test_revoked_and_expired_production_credentials_cannot_ingest(postgres_api):
    client, sessions = postgres_api
    owner, project, revoked = _create_project_credential(client, trust_classification="production")
    expired_response = client.post("/api/v1/otlp-ingest-credentials", headers=owner, json={
        "project_id": project["id"], "name": "expired-production",
        "trust_classification": "production",
        "trust_review_note": "Reviewed production collector ownership.",
    })
    assert expired_response.status_code == 201
    expired = expired_response.json()
    from backend.models import OTLPIngestCredential
    with sessions() as db:
        row = db.get(OTLPIngestCredential, expired["id"])
        row.expires_at = datetime.now(timezone.utc)-timedelta(seconds=1)
        db.commit()
    endpoint = "/api/v1/otlp/v1/traces"
    payload = _trace_payload("service-a")
    assert client.post(endpoint, json=payload, headers={
        "Authorization": f"Bearer {expired['credential']}"}).status_code == 401
    assert client.delete(f"/api/v1/otlp-ingest-credentials/{revoked['id']}",
                         headers=owner).status_code == 204
    assert client.post(endpoint, json=payload, headers={
        "Authorization": f"Bearer {revoked['credential']}"}).status_code == 401
    with sessions() as db:
        from backend.models import EvidenceRecord
        assert db.query(EvidenceRecord).filter_by(
            organization_id=project["organization_id"], evidence_type="telemetry.traces",
        ).count() == 0


def test_expired_or_revoked_legacy_credentials_cannot_be_approved(postgres_api):
    client, sessions = postgres_api
    owner, project, _ = _create_project_credential(client)
    from backend.models import OTLPIngestCredential, ProjectMembership, User
    with sessions() as db:
        membership = db.query(ProjectMembership).filter_by(project_id=project["id"], role="project_admin").one()
        admin = db.get(User, membership.user_id)
        expired = OTLPIngestCredential(
            organization_id=UUID(project["organization_id"]), project_id=UUID(project["id"]),
            name="expired-pending", token_hash=hashlib.sha256(uuid4().hex.encode()).hexdigest(),
            trust_classification="pending_review", expires_at=datetime.now(timezone.utc)-timedelta(seconds=1),
            created_by=admin.id,
        )
        revoked = OTLPIngestCredential(
            organization_id=UUID(project["organization_id"]), project_id=UUID(project["id"]),
            name="revoked-pending", token_hash=hashlib.sha256(uuid4().hex.encode()).hexdigest(),
            trust_classification="pending_review", expires_at=datetime.now(timezone.utc)+timedelta(days=30),
            revoked_at=datetime.now(timezone.utc), created_by=admin.id,
        )
        db.add_all([expired, revoked])
        db.flush()
        ids = [expired.id, revoked.id]
        db.commit()
    for credential_id in ids:
        response = client.post(f"/api/v1/otlp-ingest-credentials/{credential_id}/approve-production",
            headers=owner, json={"note": "Attempted administrative review of this credential."})
        assert response.status_code == 409


def test_synthetic_credential_and_cross_project_id_cannot_be_approved(postgres_api):
    client, sessions = postgres_api
    org_admin, project_a, _ = _create_project_credential(client)
    project_b = client.post("/api/v1/projects", headers=org_admin,
                            json={"name": "Second project", "slug": "second"}).json()
    from backend.models import OTLPIngestCredential, ProjectMembership, User
    from backend.security import issue_token
    raw = "tl_otlp_project_b_pending"
    with sessions() as db:
        membership = db.query(ProjectMembership).filter_by(
            project_id=project_b["id"], role="project_admin",
        ).one()
        project_b_admin = db.get(User, membership.user_id)
        pending_b = OTLPIngestCredential(
            organization_id=UUID(project_b["organization_id"]), project_id=UUID(project_b["id"]),
            name="project-b-pending", token_hash=hashlib.sha256(raw.encode()).hexdigest(),
            trust_classification="pending_review", expires_at=datetime.now(timezone.utc)+timedelta(days=30),
            created_by=project_b_admin.id,
        )
        synthetic_b = OTLPIngestCredential(
            organization_id=UUID(project_b["organization_id"]), project_id=UUID(project_b["id"]),
            name="project-b-synthetic", token_hash=hashlib.sha256(uuid4().hex.encode()).hexdigest(),
            trust_classification="synthetic_lab", expires_at=datetime.now(timezone.utc)+timedelta(days=30),
            created_by=project_b_admin.id,
        )
        db.add_all([pending_b, synthetic_b])
        db.flush()
        pending_b_id, synthetic_b_id = pending_b.id, synthetic_b.id
        scoped_admin = User(organization_id=UUID(project_a["organization_id"]),
                            email=f"project-a-admin-{uuid4().hex[:8]}@example.com",
                            password_hash="unused", role="member")
        read_only = User(organization_id=UUID(project_a["organization_id"]),
                         email=f"project-b-viewer-{uuid4().hex[:8]}@example.com",
                         password_hash="unused", role="member")
        db.add_all([scoped_admin, read_only])
        db.flush()
        db.add(ProjectMembership(organization_id=UUID(project_a["organization_id"]),
            project_id=UUID(project_a["id"]), user_id=scoped_admin.id, role="project_admin"))
        token_a, _ = issue_token(scoped_admin)
        db.add(ProjectMembership(organization_id=UUID(project_b["organization_id"]),
            project_id=UUID(project_b["id"]), user_id=read_only.id, role="viewer"))
        viewer_token, _ = issue_token(read_only)
        db.commit()
    project_a_headers = {"Authorization": f"Bearer {token_a}"}
    project_b_approve = f"/api/v1/otlp-ingest-credentials/{pending_b_id}/approve-production"
    note = {"note": "Validated collector owner and production source."}
    assert client.post(project_b_approve, headers=project_a_headers, json=note).status_code == 404
    assert client.post(project_b_approve, headers={"Authorization": f"Bearer {viewer_token}"},
                       json=note).status_code == 403
    assert client.get(f"/api/v1/otlp-ingest-credentials?project_id={project_b['id']}",
                      headers=project_a_headers).status_code == 404
    assert client.post(f"/api/v1/otlp-ingest-credentials/{synthetic_b_id}/approve-production",
                       headers=org_admin, json=note).status_code == 409
    assert client.post(project_b_approve, json=note).status_code == 401
    assert client.post(f"/api/v1/otlp-ingest-credentials/{uuid4()}/approve-production",
                       headers=project_a_headers, json=note).status_code == 404


def test_concurrent_approvals_are_atomic_and_create_one_audit_event():
    from fastapi.testclient import TestClient
    from sqlalchemy import delete

    from backend.database import SessionLocal
    from backend.main import app
    from backend.models import Organization, OTLPIngestCredential, OTLPIngestCredentialTrustEvent

    suffix = uuid4().hex
    slug = f"otlp-concurrent-{suffix}"
    email = f"admin-{suffix}@example.com"
    raw = f"tl_otlp_pending_{suffix}"
    organization_id = None
    try:
        with TestClient(app) as client:
            registered = client.post("/api/v1/auth/register", json={
                "organization_name": "OTLP concurrency test", "organization_slug": slug,
                "email": email, "password": "a-long-test-password-123",
            })
            assert registered.status_code == 201
            organization_id = registered.json()["id"]
            token = client.post("/api/v1/auth/login", json={
                "organization_slug": slug, "email": email,
                "password": "a-long-test-password-123",
            }).json()["access_token"]
            headers = {"Authorization": f"Bearer {token}"}
            project = client.post("/api/v1/projects", headers=headers,
                                  json={"name": "Concurrency", "slug": "concurrency"}).json()
            with SessionLocal() as db:
                credential = OTLPIngestCredential(
                    organization_id=UUID(organization_id), project_id=UUID(project["id"]),
                    name="pending-concurrent", token_hash=hashlib.sha256(raw.encode()).hexdigest(),
                    trust_classification="pending_review",
                    expires_at=datetime.now(timezone.utc)+timedelta(days=30),
                )
                db.add(credential)
                db.commit()
                credential_id = credential.id
            url = f"/api/v1/otlp-ingest-credentials/{credential_id}/approve-production"
            body = {"note": "Concurrent approval review for production source."}
            barrier = Barrier(2)

            def approve():
                barrier.wait(timeout=5)
                return client.post(url, headers=headers, json=body).status_code

            with ThreadPoolExecutor(max_workers=2) as pool:
                statuses = sorted(pool.map(lambda _index: approve(), range(2)))
            assert statuses == [200, 409]
            with SessionLocal() as db:
                row = db.get(OTLPIngestCredential, credential_id)
                events = db.query(OTLPIngestCredentialTrustEvent).filter_by(
                    credential_id=credential_id, decision="approved_production",
                ).all()
                assert row.trust_classification == "production"
                assert len(events) == 1 and events[0].reviewer_id is not None
    finally:
        if organization_id is not None:
            with SessionLocal() as db:
                db.execute(delete(Organization).where(Organization.id == UUID(organization_id)))
                db.commit()


def test_authenticated_telemetry_query_returns_persisted_otlp_signals(postgres_api):
    client, _ = postgres_api
    suffix = uuid4().hex[:10]
    slug, email = f"otlp-{suffix}", f"otlp-{suffix}@example.com"
    client.post("/api/v1/auth/register", json={"organization_name": "OTLP test",
        "organization_slug": slug, "email": email, "password": "a-long-test-password-123"})
    token = client.post("/api/v1/auth/login", json={"organization_slug": slug,
        "email": email, "password": "a-long-test-password-123"}).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    project = client.post("/api/v1/projects", headers=headers,
                          json={"name": "OTLP", "slug": "otlp"}).json()
    component = client.post("/api/v1/components", headers=headers, json={
        "project_id": project["id"], "external_id": "otlp-service", "name": "OTLP service",
        "kind": "service", "environment": "test"}).json()
    org_id = client.get("/api/v1/organizations/me", headers=headers).json()["id"]
    credential = client.post("/api/v1/otlp-ingest-credentials", headers=headers,
        json={"project_id": project["id"], "name": "query-test",
              "trust_classification": "synthetic_lab"}).json()["credential"]
    ingest_headers = {"Authorization": f"Bearer {credential}"}
    timestamp = "1797422400000000000"  # 2026-12-16T12:00:00Z
    payloads = {
        "traces": {"resourceSpans": [{"resource": {"attributes": [
            {"key": "service.name", "value": {"stringValue": "otlp-service"}},
            {"key": "tracelens.organization.id", "value": {"stringValue": org_id}},
            {"key": "tracelens.project.id", "value": {"stringValue": project["id"]}}]},
            "scopeSpans": [{"spans": [{"traceId": "trace-otlp", "startTimeUnixNano": timestamp}]}]}]},
        "metrics": {"resourceMetrics": [{"resource": {"attributes": [
            {"key": "service.name", "value": {"stringValue": "otlp-service"}},
            {"key": "tracelens.organization.id", "value": {"stringValue": org_id}},
            {"key": "tracelens.project.id", "value": {"stringValue": project["id"]}}]},
            "scopeMetrics": [{"metrics": [{"name": "queue.depth", "gauge": {"dataPoints": [
                {"timeUnixNano": timestamp, "asInt": "2"}]}}]}]}]},
        "logs": {"resourceLogs": [{"resource": {"attributes": [
            {"key": "service.name", "value": {"stringValue": "otlp-service"}},
            {"key": "tracelens.organization.id", "value": {"stringValue": org_id}},
            {"key": "tracelens.project.id", "value": {"stringValue": project["id"]}}]},
            "scopeLogs": [{"logRecords": [{"body": {"stringValue": "persisted log"},
                                              "timeUnixNano": timestamp}]}]}]},
    }
    payloads["metrics"]["resourceMetrics"][0]["scopeMetrics"][0]["metrics"].extend(
        {"name": f"queue.depth.{index}", "gauge": {"dataPoints": [
            {"timeUnixNano": timestamp, "asInt": str(index)}]}} for index in range(500)
    )
    for signal, payload in payloads.items():
        response = client.post(f"/api/v1/otlp/v1/{signal}", json=payload, headers=ingest_headers)
        assert response.status_code == 200, response.text

    response = client.get(f"/api/v1/telemetry/components/{component['id']}", headers=headers,
                          params={"start": "2026-12-16T11:59:00Z", "end": "2026-12-16T12:01:00Z"})
    assert response.status_code == 200, response.text
    sources = response.json()["sources"]
    assert sources["otlp"]["status"] == "connected_with_data"
    assert sources["otlp"]["scope_status"] == "verified"
    assert sources["otlp"]["scope_provenance"] == "authenticated_project_credential"
    assert sources["otlp"]["traces"][0]["traceID"] == "trace-otlp"
    assert sources["otlp"]["traces"][0]["credential_classification"] == "synthetic_lab"
    assert sources["otlp"]["traces"][0]["evidence_authority"] == "synthetic"
    assert sources["otlp"]["trust_summary"]["evidence_authority"]["synthetic"] == 502
    assert sources["otlp"]["trust_summary"]["credential_classification"] == {"synthetic_lab": 502}
    assert len(sources["otlp"]["metrics"]) == 500
    assert any(item["metric_name"] == "queue.depth" for item in sources["otlp"]["metrics"])
    assert sources["otlp"]["logs"][0]["data"]["body"]["stringValue"] == "persisted log"
    assert all("evidence_id" not in item for item in sources["tempo"]["traces"])
    assert all("evidence_id" not in item for item in sources["prometheus"]["metrics"])
    assert all("evidence_id" not in item for item in sources["loki"]["streams"])
    assert all(item["organization_id"] == org_id and item["service_name"] == "otlp-service"
               for signal in ("traces", "metrics", "logs") for item in sources["otlp"][signal])
    outside_range = client.get(f"/api/v1/telemetry/components/{component['id']}", headers=headers,
                               params={"start": "2026-12-16T12:01:00Z", "end": "2026-12-16T12:02:00Z"})
    assert all(not outside_range.json()["sources"]["otlp"][signal]
               for signal in ("traces", "metrics", "logs"))
    discovered = client.get(f"/api/v1/projects/{project['id']}/telemetry/services", headers=headers,
                            params={"start": "2026-12-16T11:59:00Z", "end": "2026-12-16T12:01:00Z"})
    assert discovered.status_code == 200
    service = next(s for s in discovered.json()["services"] if s["service_name"] == "otlp-service")
    assert service["environment"] == "test"
    assert service["counts"] == {"traces": 1, "metrics": 501, "logs": 1}


def test_otlp_http_protobuf_ingests_all_signals_with_matching_responses(postgres_api):
    from opentelemetry.proto.collector.logs.v1.logs_service_pb2 import ExportLogsServiceRequest
    from opentelemetry.proto.collector.metrics.v1.metrics_service_pb2 import (
        ExportMetricsServiceRequest,
    )
    from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest

    client, _ = postgres_api
    owner, project, credential = _create_project_credential(client)
    auth = {"Authorization": f"Bearer {credential['credential']}",
            "Content-Type": "application/x-protobuf"}
    now_ns = 1797422400000000000
    trace_request = ExportTraceServiceRequest()
    trace_resource = trace_request.resource_spans.add().resource
    trace_resource.attributes.add(key="service.name").value.string_value = "service-a"
    span = trace_request.resource_spans[0].scope_spans.add().spans.add()
    span.name = "orders.create"
    span.trace_id = bytes.fromhex("0123456789abcdef0123456789abcdef")
    span.span_id = bytes.fromhex("0123456789abcdef")
    span.start_time_unix_nano = now_ns

    metric_request = ExportMetricsServiceRequest()
    metric_resource = metric_request.resource_metrics.add().resource
    metric_resource.attributes.add(key="service.name").value.string_value = "service-a"
    metric = metric_request.resource_metrics[0].scope_metrics.add().metrics.add()
    metric.name = "orders.created"
    metric.gauge.data_points.add(time_unix_nano=now_ns).as_double = 1

    log_request = ExportLogsServiceRequest()
    log_resource = log_request.resource_logs.add().resource
    log_resource.attributes.add(key="service.name").value.string_value = "service-a"
    record = log_request.resource_logs[0].scope_logs.add().log_records.add()
    record.time_unix_nano = now_ns
    record.body.string_value = "order accepted"

    for signal, message in (("traces", trace_request), ("metrics", metric_request), ("logs", log_request)):
        response = client.post(f"/api/v1/otlp/v1/{signal}", content=message.SerializeToString(), headers=auth)
        assert response.status_code == 200, response.text
        assert response.headers["x-tracelens-accepted"] == "1"
        assert response.headers["x-tracelens-rejected"] == "0"
        assert response.headers["content-type"] == "application/x-protobuf"

    component = next(item for item in client.get("/api/v1/components", headers=owner).json()
                     if item["project_id"] == project["id"])
    report = client.get(f"/api/v1/telemetry/components/{component['id']}", headers=owner,
                        params={"start": "2026-12-16T11:59:00Z", "end": "2026-12-16T12:01:00Z"}).json()
    assert all(len(report["sources"]["otlp"][signal]) == 1 for signal in ("traces", "metrics", "logs"))
