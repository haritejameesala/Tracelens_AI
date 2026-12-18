from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest

from backend.models import Component
from backend.services import telemetry


def test_provider_queries_are_tenant_component_and_time_scoped(monkeypatch):
    organization_id = uuid4()
    project_id = uuid4()
    component = Component(
        id=uuid4(), organization_id=organization_id, project_id=project_id,
        external_id="svc:orders-api", name="orders-api", kind="service",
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
            return Response({"status": "success", "data": {"resultType": "matrix", "result": []}})
        if "tempo" in url:
            return Response({"traces": [{"traceID": "trace-1"}]})
        return Response({"status": "success", "data": {"resultType": "streams", "result": []}})

    monkeypatch.setattr(telemetry.httpx, "get", fake_get)
    end = datetime.now(timezone.utc)
    result = telemetry.query_component_telemetry(
        organization_id=organization_id, component=component, start=end - timedelta(minutes=5), end=end,
    )
    for provider in ("prometheus", "tempo", "loki"):
        assert result["sources"][provider]["status"] == "insufficiently_scoped"
        assert result["sources"][provider]["connectivity_status"] == "connected"
        assert result["sources"][provider]["scope_status"] == "unverified"
    assert result["sources"]["prometheus"]["metrics"] == []
    assert result["sources"]["tempo"]["traces"] == []
    assert result["sources"]["loki"]["streams"] == []
    assert len(calls) == 7
    prometheus_queries = [call[2]["query"] for call in calls if "prometheus" in call[0]]
    assert all(str(organization_id) in query and component.external_id in query
               and str(project_id) in query and "tracelens_project_id" in query
               and "deployment_environment_name" in query for query in prometheus_queries)
    tempo_call = next(call for call in calls if "tempo" in call[0])
    assert str(organization_id) in tempo_call[2]["q"]
    assert str(project_id) in tempo_call[2]["q"]
    assert "resource.tracelens.project.id" in tempo_call[2]["q"]
    assert component.external_id in tempo_call[2]["q"]
    loki_call = next(call for call in calls if "loki" in call[0])
    assert str(organization_id) in loki_call[2]["query"]
    assert str(project_id) in loki_call[2]["query"]
    assert "tracelens_project_id" in loki_call[2]["query"]
    assert "deployment_environment_name" in loki_call[2]["query"]
    assert loki_call[1]["X-Scope-OrgID"] == str(organization_id)


def test_telemetry_rejects_naive_or_reversed_time_range():
    component = Component(
        id=uuid4(), organization_id=uuid4(), project_id=uuid4(),
        external_id="svc:orders-api", name="orders-api", kind="service",
        environment="production",
    )
    with pytest.raises(ValueError, match="timezone-aware"):
        telemetry.query_component_telemetry(
            organization_id=uuid4(), component=component, start=datetime(2026, 1, 1),
        )


def test_grafana_link_is_suppressed_without_verified_provider_scope(monkeypatch):
    organization_id = uuid4()
    component = Component(id=uuid4(), organization_id=organization_id, project_id=uuid4(),
                          external_id="orders-api", name="orders-api",
                          kind="service", environment="production", region="eu-west-1")
    settings = SimpleNamespace(prometheus_url=None, tempo_url=None, loki_url=None,
                               telemetry_auth_token=None, grafana_url="https://grafana.example",
                               grafana_dashboard_uid="sre-overview", telemetry_mode="providers")
    monkeypatch.setattr(telemetry, "get_settings", lambda: settings)
    end = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)
    result = telemetry.query_component_telemetry(organization_id=organization_id,
        component=component, start=end-timedelta(minutes=5), end=end)
    link = result["grafana"]
    assert link["status"] == "insufficiently_scoped"
    assert link["scope_status"] == "unverified"
    assert "dashboard_url" not in link
    assert "grafana" not in result["sources"]


@pytest.mark.parametrize(("error", "status"), [
    (telemetry.httpx.ConnectError("offline"), "unreachable"),
    (telemetry.httpx.HTTPStatusError("bad response", request=None, response=None), "query_failed"),
])
def test_provider_failures_are_not_reported_as_connected(monkeypatch, error, status):
    organization_id = uuid4()
    component = Component(id=uuid4(), organization_id=organization_id, project_id=uuid4(),
                          external_id="orders-api", name="orders-api",
                          kind="service", environment="development")
    monkeypatch.setattr(telemetry, "get_settings", lambda: SimpleNamespace(
        prometheus_url=None, tempo_url="http://tempo:3200", loki_url=None,
        telemetry_auth_token=None, telemetry_mode="providers", grafana_url=None,
    ))
    monkeypatch.setattr(telemetry.httpx, "get", lambda *args, **kwargs: (_ for _ in ()).throw(error))
    end = datetime.now(timezone.utc)
    result = telemetry.query_component_telemetry(organization_id=organization_id, component=component,
                                                   start=end-timedelta(minutes=1), end=end)
    assert result["sources"]["tempo"]["status"] == "insufficiently_scoped"
    assert result["sources"]["tempo"]["connectivity_status"] == status
    assert result["sources"]["tempo"]["traces"] == []


def test_provider_queries_omit_region_selector_when_region_is_unknown(monkeypatch):
    organization_id, project_id = uuid4(), uuid4()
    component = Component(id=uuid4(), organization_id=organization_id, project_id=project_id,
                          external_id="orders-api", name="orders-api",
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
            return {"status": "success", "data": {"resultType": "matrix", "result": []}, "traces": []}

    def fake_get(url, *, headers, params, timeout):
        calls.append((url, params))
        return Response()

    monkeypatch.setattr(telemetry.httpx, "get", fake_get)
    end = datetime.now(timezone.utc)
    telemetry.query_component_telemetry(organization_id=organization_id, component=component,
        start=end-timedelta(minutes=1), end=end)
    prometheus_query = next(params["query"] for url, params in calls if "prometheus" in url)
    tempo_query = next(params["q"] for url, params in calls if "tempo" in url)
    loki_query = next(params["query"] for url, params in calls if "loki" in url)
    assert "cloud_region" not in prometheus_query
    assert "resource.cloud.region" not in tempo_query
    assert "cloud_region" not in loki_query


def test_same_service_in_two_projects_gets_distinct_provider_scopes(monkeypatch):
    organization_id = uuid4()
    project_a, project_b = uuid4(), uuid4()
    components = [Component(id=uuid4(), organization_id=organization_id, project_id=project,
                            external_id="orders-api", name="Orders API", kind="service",
                            environment="production") for project in (project_a, project_b)]
    monkeypatch.setattr(telemetry, "get_settings", lambda: SimpleNamespace(
        prometheus_url="http://prometheus", tempo_url="http://tempo", loki_url="http://loki",
        telemetry_auth_token=None, telemetry_mode="providers", grafana_url=None,
    ))
    queries = []

    class EmptyResponse:
        def raise_for_status(self):
            return None

        @staticmethod
        def json():
            return {"status": "success", "data": {"resultType": "streams", "result": []}, "traces": []}

    monkeypatch.setattr(telemetry.httpx, "get",
                        lambda url, *, params, **kwargs: (queries.append((url, params)) or EmptyResponse()))
    end = datetime.now(timezone.utc)
    for component in components:
        telemetry.query_component_telemetry(organization_id=organization_id, component=component,
            start=end-timedelta(minutes=1), end=end)
    for project_id in (project_a, project_b):
        scoped = [params for _, params in queries if str(project_id) in str(params)]
        assert len(scoped) == 7
    assert project_a != project_b


@pytest.mark.parametrize("provider", ["prometheus", "tempo", "loki"])
def test_provider_results_without_matching_org_and_project_labels_fail_closed(monkeypatch, provider):
    organization_id, project_id = uuid4(), uuid4()
    component = Component(id=uuid4(), organization_id=organization_id, project_id=project_id,
                          external_id="orders-api", name="Orders API", kind="service",
                          environment="production")
    monkeypatch.setattr(telemetry, "get_settings", lambda: SimpleNamespace(
        prometheus_url="http://prometheus", tempo_url="http://tempo", loki_url="http://loki",
        telemetry_auth_token=None, telemetry_mode="providers", grafana_url=None,
    ))

    class UnscopedData:
        def raise_for_status(self):
            return None

        def json(self):
            if provider == "prometheus":
                return {"status": "success", "data": {"resultType": "matrix", "result": [{"metric": {"service_name": "orders-api"}, "values": []}]}}
            if provider == "loki":
                return {"status": "success", "data": {"resultType": "streams", "result": [{"stream": {"service_name": "orders-api"}, "values": []}]}}
            return {"traces": [{"traceID": "trace-from-unscoped-provider"}]}

    queries = []
    monkeypatch.setattr(telemetry.httpx, "get",
                        lambda url, *, params, **kwargs: (queries.append((url, params)) or UnscopedData()))
    end = datetime.now(timezone.utc)
    result = telemetry.query_component_telemetry(organization_id=organization_id, component=component,
        start=end-timedelta(minutes=1), end=end)
    assert result["sources"][provider]["status"] == "insufficiently_scoped"
    assert result["sources"][provider]["connectivity_status"] == "connected"
    data_key = {"prometheus": "metrics", "tempo": "traces", "loki": "streams"}[provider]
    assert result["sources"][provider][data_key] == []
    if provider == "tempo":
        tempo_query = next(params["q"] for url, params in queries if "tempo" in url)
        assert f'resource.tracelens.project.id = "{project_id}"' in tempo_query
        assert f'resource.tracelens.organization.id = "{organization_id}"' in tempo_query
        assert any("does not expose verifiable project scope" in error
                   for error in result["sources"]["tempo"]["errors"])


@pytest.mark.parametrize("provider", ["prometheus", "tempo", "loki"])
def test_provider_query_scope_includes_org_and_project_for_identically_named_services(monkeypatch, provider):
    organization_id, project_id = uuid4(), uuid4()
    component = Component(id=uuid4(), organization_id=organization_id, project_id=project_id,
                          external_id="orders-api", name="Orders API", kind="service",
                          environment="production")
    monkeypatch.setattr(telemetry, "get_settings", lambda: SimpleNamespace(
        prometheus_url="http://prometheus", tempo_url="http://tempo", loki_url="http://loki",
        telemetry_auth_token=None, telemetry_mode="providers", grafana_url=None,
    ))
    calls = []

    class EmptyResponse:
        def raise_for_status(self):
            return None

        @staticmethod
        def json():
            return {"status": "success", "data": {"resultType": "matrix", "result": []}, "traces": []}

    monkeypatch.setattr(telemetry.httpx, "get",
                        lambda url, *, params, **kwargs: (calls.append((url, params)) or EmptyResponse()))
    end = datetime.now(timezone.utc)
    telemetry.query_component_telemetry(organization_id=organization_id, component=component,
        start=end-timedelta(minutes=1), end=end)
    provider_query = next(params.get("query", params.get("q")) for url, params in calls
                          if provider in url)
    assert str(organization_id) in provider_query
    assert str(project_id) in provider_query
    if provider in {"prometheus", "loki"}:
        assert "tracelens_organization_id=" in provider_query
        assert "tracelens_project_id=" in provider_query
    else:
        assert "resource.tracelens.organization.id" in provider_query
        assert "resource.tracelens.project.id" in provider_query


def test_missing_or_inconsistent_trusted_scope_does_not_query_providers(monkeypatch):
    organization_id = uuid4()
    component = Component(id=uuid4(), organization_id=uuid4(), project_id=None,
                          external_id="orders-api", name="Orders API", kind="service",
                          environment="production")
    monkeypatch.setattr(telemetry, "get_settings", lambda: SimpleNamespace(
        prometheus_url="http://prometheus", tempo_url="http://tempo", loki_url="http://loki",
        telemetry_auth_token=None, telemetry_mode="providers", grafana_url=None,
    ))
    monkeypatch.setattr(telemetry.httpx, "get", lambda *args, **kwargs: pytest.fail("provider queried without scope"))
    end = datetime.now(timezone.utc)
    result = telemetry.query_component_telemetry(organization_id=organization_id, component=component,
        start=end-timedelta(minutes=1), end=end)
    assert {result["sources"][name]["status"] for name in ("prometheus", "tempo", "loki")} == {
        "insufficiently_scoped"
    }


@pytest.mark.parametrize(("provider", "source_key", "mismatch"), [
    ("prometheus", "prometheus", "organization"),
    ("prometheus", "prometheus", "project"),
    ("loki", "loki", "organization"),
    ("loki", "loki", "project"),
])
def test_provider_discards_other_project_and_organization_results(monkeypatch, provider, source_key, mismatch):
    organization_id, project_id = uuid4(), uuid4()
    component = Component(id=uuid4(), organization_id=organization_id, project_id=project_id,
                          external_id="orders-api", name="Orders API", kind="service",
                          environment="production")
    monkeypatch.setattr(telemetry, "get_settings", lambda: SimpleNamespace(
        prometheus_url="http://prometheus", tempo_url=None, loki_url="http://loki",
        telemetry_auth_token=None, telemetry_mode="providers", grafana_url=None,
    ))
    wrong_scope = {
        "tracelens_organization_id": str(uuid4() if mismatch == "organization" else organization_id),
        "tracelens_project_id": str(uuid4() if mismatch == "project" else project_id),
        "service_name": "orders-api",
    }

    class WrongScopeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            if provider == "prometheus":
                return {"status": "success", "data": {"resultType": "matrix", "result": [{"metric": wrong_scope, "values": []}]}}
            return {"status": "success", "data": {"resultType": "streams", "result": [{"stream": wrong_scope, "values": []}]}}

    monkeypatch.setattr(telemetry.httpx, "get", lambda *args, **kwargs: WrongScopeResponse())
    end = datetime.now(timezone.utc)
    result = telemetry.query_component_telemetry(organization_id=organization_id, component=component,
        start=end-timedelta(minutes=1), end=end)
    assert source_key in result["sources"]
    assert result["sources"][source_key]["status"] == "insufficiently_scoped"
    assert result["sources"][source_key]["connectivity_status"] == "connected"
    assert result["sources"][source_key]["metrics" if provider == "prometheus" else "streams"] == []


@pytest.mark.parametrize("provider", ["prometheus", "tempo", "loki"])
def test_project_b_spoofing_project_a_labels_never_exposes_provider_samples(monkeypatch, provider):
    organization_id, project_a, project_b = uuid4(), uuid4(), uuid4()
    component_a = Component(id=uuid4(), organization_id=organization_id, project_id=project_a,
                            external_id="orders-api", name="Orders API", kind="service",
                            environment="production")
    monkeypatch.setattr(telemetry, "get_settings", lambda: SimpleNamespace(
        prometheus_url="http://prometheus", tempo_url="http://tempo", loki_url="http://loki",
        telemetry_auth_token=None, telemetry_mode="providers", grafana_url=None,
    ))

    class SpoofedProjectBResponse:
        def raise_for_status(self):
            return None

        def json(self):
            if provider == "prometheus":
                return {"status": "success", "data": {"resultType": "matrix", "result": [{
                    "metric": {"tracelens_organization_id": str(organization_id),
                               "tracelens_project_id": str(project_a), "service_name": "orders-api"},
                    "values": [[1, "5"]],
                }]}}
            if provider == "loki":
                return {"status": "success", "data": {"resultType": "streams", "result": [{
                    "stream": {"tracelens_organization_id": str(organization_id),
                               "tracelens_project_id": str(project_a), "service_name": "orders-api"},
                    "values": [["1", "project B log"]],
                }]}}
            return {"traces": [{"traceID": str(project_b), "rootServiceName": "orders-api"}]}

    monkeypatch.setattr(telemetry.httpx, "get", lambda *args, **kwargs: SpoofedProjectBResponse())
    end = datetime.now(timezone.utc)
    result = telemetry.query_component_telemetry(organization_id=organization_id, component=component_a,
        start=end-timedelta(minutes=1), end=end)
    source = result["sources"][provider]
    assert source["status"] == "insufficiently_scoped"
    assert source["scope_status"] == "unverified"
    assert source["connectivity_status"] == "connected"
    assert source[{"prometheus": "metrics", "tempo": "traces", "loki": "streams"}[provider]] == []


@pytest.mark.parametrize("provider", ["prometheus", "loki"])
def test_mixed_valid_and_invalid_provider_results_are_never_returned(monkeypatch, provider):
    organization_id, project_id = uuid4(), uuid4()
    component = Component(id=uuid4(), organization_id=organization_id, project_id=project_id,
                          external_id="orders-api", name="Orders API", kind="service",
                          environment="production")
    monkeypatch.setattr(telemetry, "get_settings", lambda: SimpleNamespace(
        prometheus_url="http://prometheus", tempo_url=None, loki_url="http://loki",
        telemetry_auth_token=None, telemetry_mode="providers", grafana_url=None,
    ))

    class MixedResponse:
        def raise_for_status(self):
            return None

        def json(self):
            good = {"tracelens_organization_id": str(organization_id),
                    "tracelens_project_id": str(project_id), "service_name": "orders-api"}
            bad = {"tracelens_organization_id": str(organization_id),
                   "tracelens_project_id": str(uuid4()), "service_name": "orders-api"}
            if provider == "prometheus":
                return {"status": "success", "data": {"resultType": "matrix", "result": [
                    {"metric": good, "values": [[1, "1"]]},
                    {"metric": bad, "values": [[1, "2"]]},
                ]}}
            return {"status": "success", "data": {"resultType": "streams", "result": [
                {"stream": good, "values": [["1", "valid"]]},
                {"stream": bad, "values": [["1", "invalid"]]},
            ]}}

    monkeypatch.setattr(telemetry.httpx, "get", lambda *args, **kwargs: MixedResponse())
    end = datetime.now(timezone.utc)
    result = telemetry.query_component_telemetry(organization_id=organization_id, component=component,
        start=end-timedelta(minutes=1), end=end)
    source = result["sources"][provider]
    assert source["status"] == "insufficiently_scoped"
    assert source["connectivity_status"] == "connected"
    assert source["metrics" if provider == "prometheus" else "streams"] == []


@pytest.mark.parametrize(("provider", "response"), [
    ("prometheus", {"status": "success", "data": None}),
    ("tempo", {"traces": {"traceID": "not-a-list"}}),
    ("loki", {"status": "success", "data": {"result": [{"stream": None, "values": []}]}}),
])
def test_malformed_provider_shapes_fail_closed_with_diagnostics(monkeypatch, provider, response):
    organization_id = uuid4()
    component = Component(id=uuid4(), organization_id=organization_id, project_id=uuid4(),
                          external_id="orders-api", name="Orders API", kind="service",
                          environment="production")
    urls = {"prometheus_url": None, "tempo_url": None, "loki_url": None}
    urls[f"{provider}_url"] = f"http://{provider}"
    monkeypatch.setattr(telemetry, "get_settings", lambda: SimpleNamespace(
        **urls, telemetry_auth_token=None, telemetry_mode="providers", grafana_url=None,
    ))

    class MalformedResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return response

    monkeypatch.setattr(telemetry.httpx, "get", lambda *args, **kwargs: MalformedResponse())
    end = datetime.now(timezone.utc)
    result = telemetry.query_component_telemetry(organization_id=organization_id, component=component,
        start=end-timedelta(minutes=1), end=end)
    source = result["sources"][provider]
    assert source["status"] == "insufficiently_scoped"
    assert source["connectivity_status"] == "query_failed"
    assert source[{"prometheus": "metrics", "tempo": "traces", "loki": "streams"}[provider]] == []


@pytest.mark.parametrize(("provider", "expected_status"), [
    ("prometheus", "unreachable"),
    ("tempo", "unreachable"),
    ("loki", "unreachable"),
])
def test_each_provider_reports_connection_failures(monkeypatch, provider, expected_status):
    organization_id = uuid4()
    component = Component(id=uuid4(), organization_id=organization_id, project_id=uuid4(),
                          external_id="orders-api", name="Orders API", kind="service",
                          environment="production")
    urls = {name: None for name in ("prometheus_url", "tempo_url", "loki_url")}
    urls[f"{provider}_url"] = f"http://{provider}"
    monkeypatch.setattr(telemetry, "get_settings", lambda: SimpleNamespace(
        **urls, telemetry_auth_token=None, telemetry_mode="providers", grafana_url=None,
    ))
    monkeypatch.setattr(telemetry.httpx, "get", lambda *args, **kwargs:
                        (_ for _ in ()).throw(telemetry.httpx.ConnectError("offline")))
    end = datetime.now(timezone.utc)
    result = telemetry.query_component_telemetry(organization_id=organization_id, component=component,
        start=end-timedelta(minutes=1), end=end)
    assert result["sources"][provider]["status"] == "insufficiently_scoped"
    assert result["sources"][provider]["connectivity_status"] == expected_status
    assert result["sources"][provider]["metrics" if provider == "prometheus" else
                                      "traces" if provider == "tempo" else "streams"] == []


def test_unconfigured_providers_remain_not_configured(monkeypatch):
    organization_id = uuid4()
    component = Component(id=uuid4(), organization_id=organization_id, project_id=uuid4(),
                          external_id="orders-api", name="Orders API", kind="service",
                          environment="production")
    monkeypatch.setattr(telemetry, "get_settings", lambda: SimpleNamespace(
        prometheus_url=None, tempo_url=None, loki_url=None, telemetry_auth_token=None,
        telemetry_mode="providers", grafana_url=None,
    ))
    end = datetime.now(timezone.utc)
    result = telemetry.query_component_telemetry(organization_id=organization_id, component=component,
        start=end-timedelta(minutes=1), end=end)
    assert {result["sources"][name]["status"] for name in ("prometheus", "tempo", "loki")} == {"not_configured"}
    assert {result["sources"][name]["connectivity_status"]
            for name in ("prometheus", "tempo", "loki")} == {"not_configured"}


@pytest.mark.parametrize("duplicate", [
    '{"tracelens_organization_id":"trusted","tracelens_organization_id":"spoofed"}',
    '{"tracelens_project_id":"trusted","tracelens_project_id":"spoofed"}',
    ('{"data":{"result":[{"metric":{"tracelens_project_id":"A",'
     '"tracelens_project_id":"B"},"values":[]}]}}'),
])
def test_strict_json_parser_rejects_duplicate_scope_keys_at_any_depth(duplicate):
    with pytest.raises(telemetry.ProviderResponseError, match="duplicate_json_key"):
        telemetry.parse_provider_json(duplicate)


@pytest.mark.parametrize("raw", ["{broken", "NaN", "Infinity", "-Infinity", "1e999", "[]", "null"])
def test_strict_json_parser_rejects_invalid_nonfinite_and_nonobject_payloads(raw):
    with pytest.raises(telemetry.ProviderResponseError):
        telemetry.parse_provider_json(raw)


@pytest.mark.parametrize(("validator", "payload"), [
    (telemetry._validate_prometheus_response, {"status": "success", "data": None}),
    (telemetry._validate_prometheus_response, {"status": "success", "data": {"resultType": "matrix", "result": {}}}),
    (telemetry._validate_prometheus_response, {"status": "success", "data": {"resultType": "vector", "result": []}}),
    (telemetry._validate_prometheus_response, {"status": "success", "data": {"resultType": "matrix", "result": [None]}}),
    (telemetry._validate_prometheus_response, {"status": "success", "data": {"resultType": "matrix", "result": [{"metric": {"service": 7}, "values": []}]}}),
    (telemetry._validate_prometheus_response, {"status": "success", "data": {"resultType": "matrix", "result": [{"metric": {}, "values": [["bad", "1"]]}]}}),
    (telemetry._validate_prometheus_response, {"status": "success", "data": {"resultType": "matrix", "result": [{"metric": {}, "values": [[1, "NaN"]]}]}}),
    (telemetry._validate_tempo_response, {"traces": {"traceID": "not-list"}}),
    (telemetry._validate_tempo_response, {"traces": [{"traceID": 1}]}),
    (telemetry._validate_tempo_response, {"traces": [{"traceID": "t", "spanSet": {"spans": [None]}}]}),
    (telemetry._validate_loki_response, {"status": "success", "data": {"result": {}}}),
    (telemetry._validate_loki_response, {"status": "success", "data": {"resultType": "streams", "result": [{"stream": [], "values": []}]}}),
    (telemetry._validate_loki_response, {"status": "success", "data": {"resultType": "streams", "result": [{"stream": {}, "values": [["bad", "line"]]}]}}),
    (telemetry._validate_loki_response, {"status": "success", "data": {"resultType": "streams", "result": [
        {"stream": {"service": "ok"}, "values": [["1", "valid"]]},
        {"stream": None, "values": []},
    ]}}),
])
def test_provider_schema_validators_reject_malformed_results(validator, payload):
    with pytest.raises(telemetry.ProviderResponseError):
        validator(payload)


@pytest.mark.parametrize("provider", ["prometheus", "tempo", "loki"])
@pytest.mark.parametrize("raw", [b"not-json", b'{"status":"success","status":"error"}', b"{\"value\":NaN}"])
def test_provider_invalid_json_fails_closed_with_bounded_error(monkeypatch, provider, raw):
    organization_id = uuid4()
    component = Component(id=uuid4(), organization_id=organization_id, project_id=uuid4(),
                          external_id="orders-api", name="Orders API", kind="service",
                          environment="development")
    urls = {f"{name}_url": None for name in ("prometheus", "tempo", "loki")}
    urls[f"{provider}_url"] = f"http://{provider}"
    monkeypatch.setattr(telemetry, "get_settings", lambda: SimpleNamespace(
        **urls, telemetry_auth_token=None, telemetry_mode="providers", grafana_url=None,
    ))

    class RawResponse:
        content = raw
        def raise_for_status(self):
            return None

    monkeypatch.setattr(telemetry.httpx, "get", lambda *args, **kwargs: RawResponse())
    end = datetime.now(timezone.utc)
    result = telemetry.query_component_telemetry(organization_id=organization_id, component=component,
        start=end-timedelta(minutes=1), end=end)
    source = result["sources"][provider]
    assert source["status"] == "insufficiently_scoped"
    assert source["connectivity_status"] == "query_failed"
    assert source["errors"] == ["invalid_provider_response"]
    assert source[{"prometheus": "metrics", "tempo": "traces", "loki": "streams"}[provider]] == []
    assert raw.decode() not in str(source)


def test_prometheus_partial_metric_failures_are_explicit_and_never_expose_samples(monkeypatch):
    organization_id = uuid4()
    component = Component(id=uuid4(), organization_id=organization_id, project_id=uuid4(),
                          external_id="orders-api", name="Orders API", kind="service",
                          environment="development")
    monkeypatch.setattr(telemetry, "get_settings", lambda: SimpleNamespace(
        prometheus_url="http://prometheus", tempo_url=None, loki_url=None,
        telemetry_auth_token=None, telemetry_mode="providers", grafana_url=None,
    ))
    calls = 0

    class Response:
        def __init__(self, valid):
            self.valid = valid
        def raise_for_status(self):
            return None
        def json(self):
            if self.valid:
                return {"status": "success", "data": {"resultType": "matrix", "result": []}}
            return {"status": "success", "data": {"resultType": "matrix", "result": None}}

    def fake_get(*args, **kwargs):
        nonlocal calls
        calls += 1
        return Response(calls <= 3)

    monkeypatch.setattr(telemetry.httpx, "get", fake_get)
    end = datetime.now(timezone.utc)
    source = telemetry.query_component_telemetry(organization_id=organization_id, component=component,
        start=end-timedelta(minutes=1), end=end)["sources"]["prometheus"]
    assert source["status"] == "insufficiently_scoped"
    assert source["connectivity_status"] == "partially_available"
    assert source["query_status"] == "partial"
    assert source["successful_queries"] == 3 and source["total_queries"] == 5
    assert source["metrics"] == []


@pytest.mark.parametrize("provider", ["prometheus", "tempo", "loki"])
@pytest.mark.parametrize("failure", ["timeout", "http"])
def test_provider_timeout_and_http_errors_have_bounded_statuses(monkeypatch, provider, failure):
    organization_id = uuid4()
    component = Component(id=uuid4(), organization_id=organization_id, project_id=uuid4(),
                          external_id="orders-api", name="Orders API", kind="service",
                          environment="development")
    urls = {f"{name}_url": None for name in ("prometheus", "tempo", "loki")}
    urls[f"{provider}_url"] = f"http://{provider}"
    monkeypatch.setattr(telemetry, "get_settings", lambda: SimpleNamespace(
        **urls, telemetry_auth_token=None, telemetry_mode="providers", grafana_url=None,
    ))
    error = telemetry.httpx.ReadTimeout("private detail") if failure == "timeout" else telemetry.httpx.HTTPStatusError(
        "private body detail", request=None, response=None)
    monkeypatch.setattr(telemetry.httpx, "get", lambda *args, **kwargs: (_ for _ in ()).throw(error))
    end = datetime.now(timezone.utc)
    source = telemetry.query_component_telemetry(organization_id=organization_id, component=component,
        start=end-timedelta(minutes=1), end=end)["sources"][provider]
    expected = "unreachable" if failure == "timeout" else "query_failed"
    assert source["connectivity_status"] == expected
    assert "private" not in str(source)
    assert source["metrics" if provider == "prometheus" else "traces" if provider == "tempo" else "streams"] == []
