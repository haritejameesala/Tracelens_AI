from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from backend.models import EvidenceRecord, Incident


def test_incident_classification_uses_all_linked_evidence_history(postgres_api) -> None:
    client, sessions = postgres_api
    suffix = uuid4().hex[:10]
    slug = f"history-{suffix}"
    password = "history-test-password-long"
    registered = client.post("/api/v1/auth/register", json={
        "organization_name": "History Classification",
        "organization_slug": slug,
        "email": f"history-{suffix}@example.com",
        "password": password,
    })
    assert registered.status_code == 201, registered.text
    token = client.post("/api/v1/auth/login", json={
        "organization_slug": slug,
        "email": f"history-{suffix}@example.com",
        "password": password,
    }).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    profile = client.get("/api/v1/auth/me", headers=headers).json()
    project = client.post("/api/v1/projects", headers=headers, json={
        "name": "History Project", "slug": f"history-project-{suffix}",
    }).json()
    component = client.post("/api/v1/components", headers=headers, json={
        "project_id": project["id"], "external_id": "api", "name": "API",
        "kind": "service", "environment": "production", "region": "region-a",
    }).json()

    now = datetime.now(timezone.utc)
    incident_id = uuid4()
    organization_id = UUID(profile["organization_id"])
    with sessions() as db:
        db.add(Incident(
            id=incident_id, organization_id=organization_id,
            project_id=project["id"], title="Historical mixed authority",
            status="open", occurred_at=now,
        ))
        db.flush()
        for authority, observed_at, label in (
            ("authoritative", now, "current-production"),
            ("synthetic", now - timedelta(days=30), "historical-synthetic"),
        ):
            db.add(EvidenceRecord(
                organization_id=organization_id, incident_id=incident_id,
                component_id=component["id"], provider="review",
                source_ref=f"test://{label}", evidence_type="configuration",
                payload={"label": label}, observed_at=observed_at,
                authority=authority,
                source_kind="provider" if authority == "authoritative" else "synthetic",
                verified_at=observed_at if authority == "authoritative" else None,
                environment="production", region="region-a",
            ))
        db.commit()

    endpoint = f"/api/v1/projects/{project['id']}/analytics"
    params = {
        "start": (now - timedelta(minutes=1)).isoformat(),
        "end": (now + timedelta(minutes=1)).isoformat(),
    }
    for classification in ("production", "synthetic"):
        response = client.get(endpoint, headers=headers, params={
            **params, "classification": classification,
        })
        assert response.status_code == 200, response.text
        body = response.json()
        assert str(incident_id) not in {item["id"] for item in body["incidents"]}
        assert body["summary"]["active_incidents"] == 0
