from datetime import datetime, timedelta, timezone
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


def _create_project_credential(client, *, suffix=None):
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
        json={"project_id": project["id"], "name": "collector"})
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
    assert set(credential) == {"id", "project_id", "name", "credential", "created_at", "expires_at"}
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
        json={"project_id": credential["project_id"], "name": "collector-rotated"})
    assert rotated.status_code == 201
    assert rotated.json()["credential"] != credential["credential"]
    duplicate_name = client.post("/api/v1/otlp-ingest-credentials", headers=headers,
        json={"project_id": credential["project_id"], "name": "collector-rotated"})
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
        json={"project_id": project_b["id"], "name": "wrong-project"})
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
        json={"project_id": project_a["id"], "name": "forbidden"})
    assert denied.status_code == 404
    assert client.delete(f"/api/v1/otlp-ingest-credentials/{credential_a['id']}",
                         headers=member_headers).status_code == 404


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
        json={"project_id": project["id"], "name": "query-test"}).json()["credential"]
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
            "scopeMetrics": [{"metrics": [{"name": "queue.depth", "timeUnixNano": timestamp}]}]}]},
        "logs": {"resourceLogs": [{"resource": {"attributes": [
            {"key": "service.name", "value": {"stringValue": "otlp-service"}},
            {"key": "tracelens.organization.id", "value": {"stringValue": org_id}},
            {"key": "tracelens.project.id", "value": {"stringValue": project["id"]}}]},
            "scopeLogs": [{"logRecords": [{"body": {"stringValue": "persisted log"},
                                              "timeUnixNano": timestamp}]}]}]},
    }
    payloads["metrics"]["resourceMetrics"][0]["scopeMetrics"][0]["metrics"].extend(
        {"name": f"queue.depth.{index}", "timeUnixNano": timestamp} for index in range(500)
    )
    for signal, payload in payloads.items():
        response = client.post(f"/api/v1/otlp/v1/{signal}", json=payload, headers=ingest_headers)
        assert response.status_code == 200, response.text

    response = client.get(f"/api/v1/telemetry/components/{component['id']}", headers=headers,
                          params={"start": "2026-12-16T11:59:00Z", "end": "2026-12-16T12:01:00Z"})
    assert response.status_code == 200, response.text
    sources = response.json()["sources"]
    assert sources["otlp"]["status"] == "connected_with_data"
    assert sources["otlp"]["traces"][0]["traceID"] == "trace-otlp"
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
