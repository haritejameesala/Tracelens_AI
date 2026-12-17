from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse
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
    assert result["sources"]["prometheus"]["status"] == "connected_empty"
    assert result["sources"]["tempo"]["status"] == "connected_with_data"
    assert result["sources"]["tempo"]["traces"][0]["traceID"] == "trace-1"
    assert result["sources"]["loki"]["status"] == "connected_empty"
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


def test_grafana_link_is_scoped_visualization_not_evidence(monkeypatch):
    organization_id = uuid4()
    component = Component(id=uuid4(), external_id="orders-api", name="orders-api",
                          kind="service", environment="production", region="eu-west-1")
    settings = SimpleNamespace(prometheus_url=None, tempo_url=None, loki_url=None,
                               telemetry_auth_token=None, grafana_url="https://grafana.example",
                               grafana_dashboard_uid="sre-overview", telemetry_mode="providers")
    monkeypatch.setattr(telemetry, "get_settings", lambda: settings)
    end = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)
    result = telemetry.query_component_telemetry(organization_id=organization_id,
        component=component, start=end-timedelta(minutes=5), end=end)
    link = result["grafana"]
    parsed = urlparse(link["dashboard_url"])
    params = parse_qs(parsed.query)
    assert parsed.path == "/d/sre-overview"
    assert params["var-service"] == ["orders-api"]
    assert params["var-environment"] == ["production"]
    assert params["var-region"] == ["eu-west-1"]
    assert params["var-organization_id"] == [str(organization_id)]
    assert int(params["from"][0]) == int((end-timedelta(minutes=5)).timestamp()*1000)
    assert int(params["to"][0]) == int(end.timestamp()*1000)
    assert link["data_source"] == "visualization_only"
    assert "grafana" not in result["sources"]


@pytest.mark.parametrize(("error", "status"), [
    (telemetry.httpx.ConnectError("offline"), "unreachable"),
    (telemetry.httpx.HTTPStatusError("bad response", request=None, response=None), "query_failed"),
])
def test_provider_failures_are_not_reported_as_connected(monkeypatch, error, status):
    component = Component(id=uuid4(), external_id="orders-api", name="orders-api",
                          kind="service", environment="development")
    monkeypatch.setattr(telemetry, "get_settings", lambda: SimpleNamespace(
        prometheus_url=None, tempo_url="http://tempo:3200", loki_url=None,
        telemetry_auth_token=None, telemetry_mode="providers", grafana_url=None,
    ))
    monkeypatch.setattr(telemetry.httpx, "get", lambda *args, **kwargs: (_ for _ in ()).throw(error))
    end = datetime.now(timezone.utc)
    result = telemetry.query_component_telemetry(organization_id=uuid4(), component=component,
                                                   start=end-timedelta(minutes=1), end=end)
    assert result["sources"]["tempo"]["status"] == status


def test_provider_queries_omit_region_selector_when_region_is_unknown(monkeypatch):
    component = Component(id=uuid4(), external_id="orders-api", name="orders-api",
                          kind="service", environment="development", region=None)
    monkeypatch.setattr(telemetry, "get_settings", lambda: SimpleNamespace(
        prometheus_url="http://prometheus:9090", tempo_url="http://tempo:3200",
        loki_url="http://loki:3100", telemetry_auth_token=None, telemetry_mode="providers",
        grafana_url=None,
    ))
    calls = []

    class Response:
        def raise_for_status(self):
            return None

        @staticmethod
        def json():
            return {"status": "success", "data": {"result": []}, "traces": []}

    def fake_get(url, *, headers, params, timeout):
        calls.append((url, params))
        return Response()

    monkeypatch.setattr(telemetry.httpx, "get", fake_get)
    end = datetime.now(timezone.utc)
    telemetry.query_component_telemetry(organization_id=uuid4(), component=component,
        start=end-timedelta(minutes=1), end=end)
    prometheus_query = next(params["query"] for url, params in calls if "prometheus" in url)
    tempo_query = next(params["q"] for url, params in calls if "tempo" in url)
    loki_query = next(params["query"] for url, params in calls if "loki" in url)
    assert "cloud_region" not in prometheus_query
    assert "resource.cloud.region" not in tempo_query
    assert "cloud_region" not in loki_query
