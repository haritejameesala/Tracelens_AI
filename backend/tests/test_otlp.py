from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from backend import main
from backend.main import app
from backend.services.otlp import normalize_otlp


def test_otlp_trace_normalization_preserves_identity_and_time():
    result = normalize_otlp({"resourceSpans": [{"resource": {"attributes": [
        {"key": "service.name", "value": {"stringValue": "orders"}},
        {"key": "tracelens.organization.id", "value": {"stringValue": str(uuid4())}},
        {"key": "deployment.environment.name", "value": {"stringValue": "prod"}}]},
        "scopeSpans": [{"scope": {"name": "otel"}, "spans": [{"traceId": "abc", "spanId": "def",
        "startTimeUnixNano": "1000000000", "attributes": []}]}]}]}, "traces")
    record = result[0]
    assert record["service_name"] == "orders"
    assert record["resource"]["deployment.environment.name"] == "prod"
    assert record["timestamp"] == datetime.fromtimestamp(1, timezone.utc)
    assert record["trace_id"] == "abc"


def test_otlp_logs_preserve_severity_and_reject_missing_service():
    result = normalize_otlp({"resourceLogs": [{"resource": {"attributes": [
        {"key": "service.name", "value": {"stringValue": "billing"}},
        {"key": "tracelens.organization.id", "value": {"stringValue": str(uuid4())}}]}, "scopeLogs": [{"logRecords": [
        {"timeUnixNano": "2000000000", "severityNumber": 17, "severityText": "ERROR"}]}]}]}, "logs")
    assert result[0]["severity_text"] == "ERROR"
    assert result[0]["severity_number"] == 17
    with pytest.raises(ValueError, match="service.name"):
        normalize_otlp({"resourceSpans": [{"resource": {}, "scopeSpans": []}]}, "traces")


def test_otlp_http_endpoint_rejects_malformed_body():
    response = TestClient(app).post("/api/v1/otlp/v1/traces", json={"nope": []})
    assert response.status_code == 400


def test_otlp_http_endpoint_requires_configured_bearer_token(monkeypatch):
    monkeypatch.setattr(main.settings, "app_env", "development")
    monkeypatch.setattr(main.settings, "otlp_ingest_token", SecretStr("collector-token"))
    client = TestClient(app)
    unauthorized = client.post("/api/v1/otlp/v1/traces", json={"resourceSpans": []})
    assert unauthorized.status_code == 401
    authenticated = client.post("/api/v1/otlp/v1/traces", json={"resourceSpans": []},
                                headers={"Authorization": "Bearer collector-token"})
    assert authenticated.status_code == 200


def test_production_otlp_ingestion_is_unavailable_without_credentials(monkeypatch):
    monkeypatch.setattr(main.settings, "app_env", "production")
    monkeypatch.setattr(main.settings, "otlp_ingest_token", None)
    response = TestClient(app).post("/api/v1/otlp/v1/traces", json={"resourceSpans": []})
    assert response.status_code == 503
    assert response.json()["detail"] == "OTLP ingest credentials are not configured"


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
    timestamp = "1797422400000000000"  # 2026-12-16T12:00:00Z
    payloads = {
        "traces": {"resourceSpans": [{"resource": {"attributes": [
            {"key": "service.name", "value": {"stringValue": "otlp-service"}},
            {"key": "tracelens.organization.id", "value": {"stringValue": org_id}}]},
            "scopeSpans": [{"spans": [{"traceId": "trace-otlp", "startTimeUnixNano": timestamp}]}]}]},
        "metrics": {"resourceMetrics": [{"resource": {"attributes": [
            {"key": "service.name", "value": {"stringValue": "otlp-service"}},
            {"key": "tracelens.organization.id", "value": {"stringValue": org_id}}]},
            "scopeMetrics": [{"metrics": [{"name": "queue.depth", "timeUnixNano": timestamp}]}]}]},
        "logs": {"resourceLogs": [{"resource": {"attributes": [
            {"key": "service.name", "value": {"stringValue": "otlp-service"}},
            {"key": "tracelens.organization.id", "value": {"stringValue": org_id}}]},
            "scopeLogs": [{"logRecords": [{"body": {"stringValue": "persisted log"},
                                              "timeUnixNano": timestamp}]}]}]},
    }
    for signal, payload in payloads.items():
        response = client.post(f"/api/v1/otlp/v1/{signal}", json=payload)
        assert response.status_code == 200, response.text

    response = client.get(f"/api/v1/telemetry/components/{component['id']}", headers=headers,
                          params={"start": "2026-12-16T11:59:00Z", "end": "2026-12-16T12:01:00Z"})
    assert response.status_code == 200, response.text
    sources = response.json()["sources"]
    assert sources["otlp"]["status"] == "connected"
    assert sources["otlp"]["traces"][0]["traceID"] == "trace-otlp"
    assert sources["otlp"]["metrics"][0]["metric_name"] == "queue.depth"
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
