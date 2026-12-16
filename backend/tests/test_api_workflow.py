from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import delete

from backend.database import SessionLocal
from backend.main import app
from backend.models import Organization


def test_authenticated_tenant_scoped_project_incident_evidence_workflow() -> None:
    client = TestClient(app)
    slug = f"test-{uuid4().hex[:12]}"
    email = f"operator-{uuid4().hex[:8]}@example.com"
    created_org_ids: list[str] = []
    try:
        registered = client.post("/api/v1/auth/register", json={
            "organization_name": "Test Workspace", "organization_slug": slug,
            "email": email, "password": "a-long-test-password-123",
        })
        assert registered.status_code == 201, registered.text
        organization = registered.json()
        created_org_ids.append(organization["id"])

        login = client.post("/api/v1/auth/login", json={
            "organization_slug": slug, "email": email, "password": "a-long-test-password-123",
        })
        assert login.status_code == 200
        token = login.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        assert client.get("/api/v1/organizations/me", headers=headers).json()["id"] == organization["id"]

        project = client.post("/api/v1/projects", headers=headers,
                              json={"name": "Orders", "slug": "orders"})
        assert project.status_code == 201, project.text
        project_id = project.json()["id"]

        incident = client.post("/api/v1/incidents", headers=headers, json={
            "project_id": project_id, "title": "Connection exhaustion",
            "description": "Synthetic API workflow test",
        })
        assert incident.status_code == 201, incident.text

        component = client.post("/api/v1/components", headers=headers, json={
            "project_id": project_id, "external_id": "svc:orders-api", "name": "orders-api",
            "kind": "service", "environment": "test", "attributes": {"database": "postgres"},
        })
        assert component.status_code == 201, component.text

        evidence = client.post("/api/v1/evidence", headers=headers, json={
            "incident_id": incident.json()["id"], "component_id": component.json()["id"],
            "provider": "fixture", "source_ref": "fixture://test/connection-mode",
            "evidence_type": "configuration", "payload": {"connection_mode": "direct_postgres"},
            "observed_at": "2026-12-16T10:00:00Z", "authority": "synthetic",
        })
        assert evidence.status_code == 201, evidence.text
        assert evidence.json()["authority"] == "synthetic"
        assert client.get("/api/v1/evidence", headers=headers).json()[0]["id"] == evidence.json()["id"]

        forged = client.post("/api/v1/evidence", headers=headers, json={
            "provider": "user", "source_ref": "user://claimed", "evidence_type": "claim",
            "payload": {}, "observed_at": "2026-12-16T10:00:00Z", "authority": "authoritative",
        })
        assert forged.status_code == 422

        other_slug = f"test-{uuid4().hex[:12]}"
        other_email = f"operator-{uuid4().hex[:8]}@example.com"
        other_org = client.post("/api/v1/auth/register", json={
            "organization_name": "Other Workspace", "organization_slug": other_slug,
            "email": other_email, "password": "a-long-test-password-123",
        })
        assert other_org.status_code == 201
        created_org_ids.append(other_org.json()["id"])
        other_token = client.post("/api/v1/auth/login", json={
            "organization_slug": other_slug, "email": other_email,
            "password": "a-long-test-password-123",
        }).json()["access_token"]
        other_headers = {"Authorization": f"Bearer {other_token}"}
        assert client.get("/api/v1/projects", headers=other_headers).json() == []
        foreign_incident = client.post("/api/v1/incidents", headers=other_headers, json={
            "project_id": project_id, "title": "cross-tenant attempt",
        })
        assert foreign_incident.status_code == 404
    finally:
        with SessionLocal() as db:
            for organization_id in created_org_ids:
                db.execute(delete(Organization).where(Organization.id == organization_id))
            db.commit()
