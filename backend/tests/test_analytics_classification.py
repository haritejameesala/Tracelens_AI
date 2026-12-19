from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from backend.models import EvidenceRecord, Incident


def _account(client, suffix: str) -> tuple[dict[str, str], dict[str, str], str]:
    slug = f"analytics-{suffix}"
    email = f"analytics-{suffix}@example.com"
    password = "analytics-test-password-long"
    registered = client.post("/api/v1/auth/register", json={
        "organization_name": f"Analytics {suffix}", "organization_slug": slug,
        "email": email, "password": password,
    })
    assert registered.status_code == 201, registered.text
    token = client.post("/api/v1/auth/login", json={
        "organization_slug": slug, "email": email, "password": password,
    }).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    profile = client.get("/api/v1/auth/me", headers=headers).json()
    return headers, profile, password


def test_analytics_incidents_require_homogeneous_classification_and_shared_filters(postgres_api) -> None:
    client, sessions = postgres_api
    suffix = uuid4().hex[:10]
    headers, profile, _password = _account(client, suffix)
    project = client.post("/api/v1/projects", headers=headers, json={
        "name": "Analytics Project", "slug": f"project-{suffix}",
    }).json()
    component = client.post("/api/v1/components", headers=headers, json={
        "project_id": project["id"], "external_id": "orders-api", "name": "Orders API",
        "kind": "service", "environment": "development", "region": "region-a",
    }).json()
    other_component = client.post("/api/v1/components", headers=headers, json={
        "project_id": project["id"], "external_id": "worker", "name": "Worker",
        "kind": "service", "environment": "staging", "region": "region-b",
    }).json()
    other_project = client.post("/api/v1/projects", headers=headers, json={
        "name": "Other Project", "slug": f"other-{suffix}",
    }).json()
    foreign_component = client.post("/api/v1/components", headers=headers, json={
        "project_id": other_project["id"], "external_id": "foreign", "name": "Foreign",
        "kind": "service", "environment": "development", "region": "region-a",
    }).json()
    foreign_headers, foreign_profile, _foreign_password = _account(client, f"foreign-{suffix}")

    now = datetime.now(timezone.utc)
    ids = {key: uuid4() for key in ("production", "synthetic", "mixed", "filtered", "foreign")}
    project_id = project["id"]
    organization_id = UUID(profile["organization_id"])
    with sessions() as db:
        db.add_all([
            Incident(id=ids["production"], organization_id=organization_id, project_id=project_id,
                     title="Production", status="open", occurred_at=now),
            Incident(id=ids["synthetic"], organization_id=organization_id, project_id=project_id,
                     title="Synthetic", status="resolved", occurred_at=now),
            Incident(id=ids["mixed"], organization_id=organization_id, project_id=project_id,
                     title="Mixed authority", status="open", occurred_at=now),
            Incident(id=ids["filtered"], organization_id=organization_id, project_id=project_id,
                     title="Filtered service", status="open", occurred_at=now),
        ])
        db.flush()
        def record(incident_id, evidence_authority, evidence_component, label):
            production = evidence_authority == "authoritative"
            db.add(EvidenceRecord(
                organization_id=organization_id, incident_id=incident_id,
                component_id=evidence_component, provider="review", source_ref=f"test://{label}",
                evidence_type="configuration", payload={"label": label}, observed_at=now,
                authority=evidence_authority, source_kind="provider" if production else "human",
                verified_at=now if production else None, environment="test",
                region="region-a",
            ))
        record(ids["production"], "authoritative", component["id"], "production")
        record(ids["synthetic"], "synthetic", component["id"], "synthetic")
        record(ids["mixed"], "authoritative", component["id"], "mixed-prod")
        record(ids["mixed"], "synthetic", component["id"], "mixed-synthetic")
        record(ids["filtered"], "authoritative", other_component["id"], "staging")
        # A malformed cross-organization link cannot alter this incident's class.
        db.add(EvidenceRecord(
            organization_id=UUID(foreign_profile["organization_id"]),
            incident_id=ids["synthetic"], component_id=component["id"],
            provider="review", source_ref="test://foreign-org", evidence_type="configuration",
            payload={"label": "foreign-org"}, observed_at=now, verified_at=now,
            authority="authoritative", source_kind="provider", environment="test", region="region-a",
        ))
        # A foreign-project component link cannot make its incident eligible in this project.
        db.add(Incident(id=ids["foreign"], organization_id=organization_id,
                        project_id=other_project["id"], title="Foreign project",
                        status="open", occurred_at=now))
        db.flush()
        record(ids["foreign"], "authoritative", foreign_component["id"], "foreign-project")
        db.commit()

    start, end = (now - timedelta(minutes=1)).isoformat(), (now + timedelta(minutes=1)).isoformat()
    endpoint = f"/api/v1/projects/{project_id}/analytics"
    def query(classification: str, **filters):
        response = client.get(endpoint, headers=headers, params={
            "start": start, "end": end, "classification": classification, **filters,
        })
        assert response.status_code == 200, response.text
        return response.json()

    production = query("production")
    synthetic = query("synthetic")
    assert {item["id"] for item in production["incidents"]} == {str(ids["production"]), str(ids["filtered"])}
    assert production["summary"]["active_incidents"] == 2
    assert production["summary"]["resolved_incidents"] == 0
    assert {item["id"] for item in synthetic["incidents"]} == {str(ids["synthetic"])}
    assert synthetic["summary"]["active_incidents"] == 0
    assert synthetic["summary"]["resolved_incidents"] == 1
    assert str(ids["mixed"]) not in {item["id"] for item in production["incidents"] + synthetic["incidents"]}
    assert str(ids["foreign"]) not in {item["id"] for item in production["incidents"]}

    scoped = query("production", service_id=component["id"], environment="development", region="region-a")
    assert [item["id"] for item in scoped["incidents"]] == [str(ids["production"])]
    assert scoped["summary"]["active_incidents"] == 1
    assert scoped["summary"]["resolved_incidents"] == 0

    denied = client.get(endpoint, headers=foreign_headers, params={"start": start, "end": end})
    assert denied.status_code in (403, 404)
    assert "Production" not in denied.text


def test_analytics_capped_evidence_marks_sampled_derivations_and_preserves_exact_counts(postgres_api) -> None:
    client, sessions = postgres_api
    suffix = uuid4().hex[:10]
    headers, profile, _ = _account(client, suffix)
    project = client.post("/api/v1/projects", headers=headers, json={
        "name": "Sample Project", "slug": f"sample-{suffix}",
    }).json()
    component = client.post("/api/v1/components", headers=headers, json={
        "project_id": project["id"], "external_id": "sampled", "name": "Sampled",
        "kind": "service", "environment": "test", "region": "region-a",
    }).json()
    now = datetime.now(timezone.utc)
    with sessions() as db:
        db.bulk_insert_mappings(EvidenceRecord, [{
            "id": uuid4(), "organization_id": UUID(profile["organization_id"]),
            "component_id": component["id"], "provider": "otlp",
            "source_ref": f"sample://{index}", "evidence_type": "telemetry.traces",
            "payload": {"data": {"durationMs": 10, "status": {"code": 1 if index == 5000 else 2}}},
            "observed_at": now - timedelta(milliseconds=index),
            "verified_at": now, "authority": "authoritative", "source_kind": "provider",
            "environment": "test", "region": "region-a",
        } for index in range(5001)])
        db.commit()
    response = client.get(f"/api/v1/projects/{project['id']}/analytics", headers=headers, params={
        "start": (now - timedelta(minutes=1)).isoformat(), "end": (now + timedelta(minutes=1)).isoformat(),
    })
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["summary"]["traces"] == 5001
    assert body["summary"]["error_rate"] == 1.0
    assert body["summary"]["error_rate_sampled"] is True
    assert body["summary"]["latency_percentiles_sampled"] is True
    assert body["derived_metrics_sampled"] is True
    assert body["logs_by_severity_sampled"] is True
    assert body["services"][0]["traces"] == 5001
    assert body["services"][0]["sampled_traces"] == 5000
    assert body["services"][0]["sampled_error_ratio"] is True
    assert body["services"][0]["error_rate"] == 1.0
    assert all(point["error_rate_sampled"] for point in body["series"])
    assert body["completeness"] == "bounded"
    assert "detailed evidence sample capped at 5,000 rows" in body["bounded_reasons"]
