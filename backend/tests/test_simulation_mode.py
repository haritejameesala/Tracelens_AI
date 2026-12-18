from types import SimpleNamespace
from uuid import uuid4

import pytest

from backend.services.simulation import SCENARIO_KEY, run_controlled_adversarial


class _Database:
    def __init__(self, *rows):
        self.rows = iter(rows)

    def scalar(self, _statement):
        return next(self.rows)


def test_controlled_adversarial_is_server_defined_synthetic_and_unverified():
    org, project, incident_id, component_id = (uuid4() for _ in range(4))
    incident = SimpleNamespace(id=incident_id, title="Synthetic pool pressure")
    component = SimpleNamespace(id=component_id, external_id="orders-api",
                                 environment="development", region=None)
    report = run_controlled_adversarial(
        _Database(incident, component), organization_id=org, project_id=project,
        incident_id=incident_id, component_id=component_id, environment="development",
        region=None,
    )
    assert report["mode"] == "simulation"
    assert report["data_classification"] == "synthetic"
    assert report["scenario_key"] == SCENARIO_KEY
    assert report["verification_status"] == "skipped_simulation"
    assert report["memory"] == []
    assert report["memory_status"] == "simulation_isolated"
    assert report["verification"] == []
    assert report["verification_status"] == "skipped_simulation"
    assert report["provenance"]["component_id"] == str(component_id)
    assert len(report["timeline"]) == 4
    assert {row["type"] for row in report["evidence"]} == {
        "configuration_change", "pool_metrics", "dns_latency", "trace_timing",
    }
    assert all(row["authority"] == "synthetic" and row["source_kind"] == "synthetic"
               and row["verified_at"] is None and row["simulation_only"] is True
               and row["provider_connected"] is False for row in report["evidence"])


def test_simulation_refuses_incident_or_component_outside_project():
    with pytest.raises(ValueError, match="selected project"):
        run_controlled_adversarial(
            _Database(None, None), organization_id=uuid4(), project_id=uuid4(),
            incident_id=uuid4(), component_id=uuid4(), environment="development", region=None,
        )


def test_simulation_endpoint_persists_report_without_verification_or_evidence(postgres_api):
    client, sessions = postgres_api
    suffix = uuid4().hex[:10]
    slug = f"sim-{suffix}"
    client.post("/api/v1/auth/register", json={
        "organization_name": "Simulation test", "organization_slug": slug,
        "email": f"{slug}@example.com", "password": "a-long-test-password-123",
    })
    token = client.post("/api/v1/auth/login", json={
        "organization_slug": slug, "email": f"{slug}@example.com",
        "password": "a-long-test-password-123",
    }).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    project = client.post("/api/v1/projects", headers=headers,
                          json={"name": "Simulation", "slug": "simulation"}).json()
    component = client.post("/api/v1/components", headers=headers, json={
        "project_id": project["id"], "external_id": "orders-api", "name": "Orders API",
        "kind": "service", "environment": "development",
    }).json()
    incident = client.post("/api/v1/incidents", headers=headers, json={
        "project_id": project["id"], "title": "Pool/DNS exercise",
        "description": "Synthetic-only scenario anchor.",
    }).json()
    endpoint = (f"/api/v1/projects/{project['id']}/simulations/"
                "tl0037-controlled-adversarial/investigations")
    created = client.post(endpoint, headers=headers, json={
        "incident_id": incident["id"], "component_id": component["id"],
        "environment": "development",
    })
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["report"]["mode"] == "simulation"
    assert body["report"]["scenario_key"] == SCENARIO_KEY
    fetched = client.get(f"/api/v1/investigations/{body['id']}", headers=headers)
    assert fetched.status_code == 200
    assert fetched.json()["report"] == body["report"]
    assert client.post(endpoint.replace("tl0037-controlled-adversarial", "made-up"), headers=headers,
                       json={"incident_id": incident["id"], "component_id": component["id"],
                             "environment": "development"}).status_code == 404
    other_project = client.post("/api/v1/projects", headers=headers, json={
        "name": "Other project", "slug": f"other-{suffix}",
    }).json()
    other_component = client.post("/api/v1/components", headers=headers, json={
        "project_id": other_project["id"], "external_id": "other-service",
        "name": "Other service", "kind": "service", "environment": "development",
    }).json()
    mismatched_component = client.post(endpoint, headers=headers, json={
        "incident_id": incident["id"], "component_id": other_component["id"],
        "environment": "development",
    })
    assert mismatched_component.status_code == 404
    mismatched_incident = client.post(
        f"/api/v1/projects/{other_project['id']}/simulations/tl0037-controlled-adversarial/investigations",
        headers=headers, json={"incident_id": incident["id"], "component_id": component["id"],
                               "environment": "development"})
    assert mismatched_incident.status_code == 404

    outsider_slug = f"sim-outsider-{uuid4().hex[:8]}"
    client.post("/api/v1/auth/register", json={
        "organization_name": "Outsider", "organization_slug": outsider_slug,
        "email": f"{outsider_slug}@example.com", "password": "a-long-test-password-123",
    })
    outsider_token = client.post("/api/v1/auth/login", json={
        "organization_slug": outsider_slug, "email": f"{outsider_slug}@example.com",
        "password": "a-long-test-password-123",
    }).json()["access_token"]
    denied = client.post(endpoint, headers={"Authorization": f"Bearer {outsider_token}"}, json={
        "incident_id": incident["id"], "component_id": component["id"],
        "environment": "development",
    })
    assert denied.status_code == 404
    with sessions() as db:
        from backend.models import EvidenceRecord, InvestigationRun, VerificationResult

        run = db.get(InvestigationRun, body["id"])
        assert run.report["memory"] == []
        assert not db.query(VerificationResult).filter_by(incident_id=incident["id"]).count()
        assert not db.query(EvidenceRecord).filter_by(incident_id=incident["id"]).count()
