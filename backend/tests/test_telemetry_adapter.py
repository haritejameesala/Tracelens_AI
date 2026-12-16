from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest

from backend.models import Component
from backend.services import telemetry


def test_provider_queries_are_tenant_component_and_time_scoped(monkeypatch):
    organization_id = uuid4()
    component = Component(
        id=uuid4(), external_id="svc:orders-api", name="orders-api", kind="service",
        environment="production", region="eu-west-1",
    )
    monkeypatch.setattr(telemetry, "get_settings", lambda: SimpleNamespace(
        prometheus_url="http://prometheus:9090", tempo_url="http://tempo:3200",
        loki_url="http://loki:3100", telemetry_auth_token=None, telemetry_mode="providers",
    ))
    calls = []

    class Response:
        def __init__(self, data):
            self.data = data

        def raise_for_status(self):
            return None

        def json(self):
            return self.data

    def fake_get(url, *, headers, params, timeout):
        calls.append((url, headers, params, timeout))
        if "prometheus" in url:
            return Response({"status": "success", "data": {"result": []}})
        if "tempo" in url:
            return Response({"traces": [{"traceID": "trace-1"}]})
        return Response({"status": "success", "data": {"result": []}})

    monkeypatch.setattr(telemetry.httpx, "get", fake_get)
    end = datetime.now(timezone.utc)
    result = telemetry.query_component_telemetry(
        organization_id=organization_id, component=component, start=end - timedelta(minutes=5), end=end,
    )
    assert result["sources"]["prometheus"]["status"] == "connected"
    assert result["sources"]["tempo"]["traces"][0]["traceID"] == "trace-1"
    assert result["sources"]["loki"]["status"] == "connected"
    assert len(calls) == 7
    prometheus_queries = [call[2]["query"] for call in calls if "prometheus" in call[0]]
    assert all(str(organization_id) in query and component.external_id in query
               and "deployment_environment_name" in query for query in prometheus_queries)
    tempo_call = next(call for call in calls if "tempo" in call[0])
    assert str(organization_id) in tempo_call[2]["q"]
    assert component.external_id in tempo_call[2]["q"]
    loki_call = next(call for call in calls if "loki" in call[0])
    assert str(organization_id) in loki_call[2]["query"]
    assert "deployment_environment_name" in loki_call[2]["query"]
    assert loki_call[1]["X-Scope-OrgID"] == str(organization_id)


def test_telemetry_rejects_naive_or_reversed_time_range():
    component = Component(
        id=uuid4(), external_id="svc:orders-api", name="orders-api", kind="service",
        environment="production",
    )
    with pytest.raises(ValueError, match="timezone-aware"):
        telemetry.query_component_telemetry(
            organization_id=uuid4(), component=component, start=datetime(2026, 1, 1),
        )
