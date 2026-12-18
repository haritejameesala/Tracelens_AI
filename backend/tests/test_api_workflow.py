from types import SimpleNamespace
from uuid import UUID, uuid4

import backend.config
from backend import api as api_module
from backend.models import User
from backend.security import issue_token


def test_authenticated_tenant_scoped_project_incident_evidence_workflow(postgres_api) -> None:
    client, _ = postgres_api
    slug = f"test-{uuid4().hex[:12]}"
    email = f"operator-{uuid4().hex[:8]}@example.com"
    registered = client.post("/api/v1/auth/register", json={
        "organization_name": "Test Workspace", "organization_slug": slug,
        "email": email, "password": "a-long-test-password-123",
    })
    assert registered.status_code == 201, registered.text
    organization = registered.json()

    login = client.post("/api/v1/auth/login", json={
        "organization_slug": slug, "email": email, "password": "a-long-test-password-123",
    })
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    assert client.get("/api/v1/organizations/me", headers=headers).json()["id"] == organization["id"]
    assert client.get("/api/v1/auth/me", headers=headers).json()["role"] == "admin"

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
        "environment": "test",
    })
    assert evidence.status_code == 201, evidence.text
    assert evidence.json()["authority"] == "synthetic"
    assert evidence.json()["incident_id"] == incident.json()["id"]
    assert client.get("/api/v1/evidence", headers=headers).json()[0]["id"] == evidence.json()["id"]

    other_project = client.post("/api/v1/projects", headers=headers,
                                json={"name": "Payments", "slug": "payments"}).json()
    other_component = client.post("/api/v1/components", headers=headers, json={
        "project_id": other_project["id"], "external_id": "svc:payments-api", "name": "payments-api",
        "kind": "service", "environment": "test",
    }).json()
    mismatched_scope = client.post("/api/v1/evidence", headers=headers, json={
        "incident_id": incident.json()["id"], "component_id": other_component["id"],
        "provider": "fixture", "source_ref": "fixture://cross-project", "evidence_type": "claim",
        "payload": {}, "observed_at": "2026-12-16T10:00:00Z", "authority": "unverified",
    })
    assert mismatched_scope.status_code == 422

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
    telemetry = client.get(f"/api/v1/telemetry/components/{component.json()['id']}", headers=headers)
    assert telemetry.status_code == 200, telemetry.text
    assert telemetry.json()["data_classification"] == "synthetic_fixture"
    assert {telemetry.json()["sources"][name]["status"] for name in
            ("prometheus", "tempo", "loki")} == {"synthetic"}
    assert telemetry.json()["sources"]["otlp"]["status"] == "connected_empty"
    assert client.get(f"/api/v1/telemetry/components/{component.json()['id']}",
                      headers=other_headers).status_code == 404


def test_confirmed_resolution_is_durable_and_memory_retention_is_tenant_scoped(postgres_api, monkeypatch) -> None:
    client, sessions = postgres_api
    slug = f"outcome-{uuid4().hex[:10]}"
    email = f"sre-{uuid4().hex[:8]}@example.com"
    client.post("/api/v1/auth/register", json={"organization_name": "Outcome workspace",
        "organization_slug": slug, "email": email, "password": "a-long-test-password-123"})
    token = client.post("/api/v1/auth/login", json={"organization_slug": slug,
        "email": email, "password": "a-long-test-password-123"}).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    project = client.post("/api/v1/projects", headers=headers,
                          json={"name": "Orders", "slug": "orders"}).json()
    component = client.post("/api/v1/components", headers=headers, json={
        "project_id": project["id"], "external_id": "orders-api", "name": "orders-api",
        "kind": "service", "environment": "production"}).json()
    incident = client.post("/api/v1/incidents", headers=headers, json={
        "project_id": project["id"], "title": "Connection exhaustion"}).json()
    retained = []
    monkeypatch.setattr(backend.config, "get_settings", lambda: SimpleNamespace(hindsight_api_key=object()))
    monkeypatch.setattr(api_module, "retain_outcome", lambda org_id, content, document_id=None, project_id=None: retained.append((org_id, content, document_id, project_id)) or "memory-1")
    response = client.post(f"/api/v1/incidents/{incident['id']}/resolve", headers=headers, json={
        "component_id": component["id"], "root_cause": "Pool exhaustion from excess direct connections",
        "remediation": "Set bounded connection pool and restart workers",
        "outcome": "Connection count returned below limit", "lessons": "Check architecture assumptions after migrations"})
    assert response.status_code == 201, response.text
    assert response.json()["memory_status"] == "retained"
    assert response.json()["memory_id"] == "memory-1"
    assert retained and "architecture assumptions" in retained[0][1]
    assert str(retained[0][2]) == response.json()["id"]
    assert str(retained[0][3]) == project["id"]
    assert client.get("/api/v1/incidents", headers=headers).json()[0]["status"] == "resolved"
    assert client.get("/api/v1/outcomes", headers=headers).json()[0]["id"] == response.json()["id"]
    from backend.services import experience_memory
    recall_scopes = []
    monkeypatch.setattr(experience_memory, "recall_experiences",
                        lambda org_id, query, project_id=None: recall_scopes.append(project_id) or [])
    monkeypatch.setattr(experience_memory, "recall_local_experiences",
                        lambda db, org_id, query, **scope: [{"source": "postgresql_fallback"}]
                        if scope.get("project_id") == UUID(project["id"]) else [])
    recall = client.post("/api/v1/memory/recall", headers=headers,
                         json={"query": "connection pool", "project_id": project["id"]})
    assert recall.status_code == 200, recall.text
    assert recall_scopes == [UUID(project["id"])]
    assert recall.json()["memories"][0]["source"] == "postgresql_fallback"
    assert client.post("/api/v1/memory/recall", headers=headers,
                       json={"query": "connection pool", "project_id": str(uuid4())}).status_code == 404
    outsider = User(organization_id=UUID(project["organization_id"]),
                    email=f"outsider-{uuid4().hex[:8]}@example.com",
                    password_hash="unused-test-hash", role="member")
    with sessions() as db:
        db.add(outsider)
        db.flush()
        outsider_token, _ = issue_token(outsider)
        db.commit()
    assert client.post("/api/v1/memory/recall",
                       headers={"Authorization": f"Bearer {outsider_token}"},
                       json={"query": "connection pool", "project_id": project["id"]}).status_code == 404
    assert client.post(f"/api/v1/incidents/{incident['id']}/resolve", headers=headers, json={
        "component_id": component["id"], "root_cause": "duplicate attempt", "remediation": "no-op",
        "outcome": "no-op"}).status_code == 409
    other_slug = f"other-{uuid4().hex[:10]}"
    client.post("/api/v1/auth/register", json={"organization_name": "Other",
        "organization_slug": other_slug, "email": "other@example.com", "password": "a-long-test-password-456"})
    other_token = client.post("/api/v1/auth/login", json={"organization_slug": other_slug,
        "email": "other@example.com", "password": "a-long-test-password-456"}).json()["access_token"]
    assert client.get("/api/v1/outcomes", headers={"Authorization": f"Bearer {other_token}"}).json() == []


def test_alert_correlation_followups_project_invites_and_investigation_queue(postgres_api) -> None:
    client, _ = postgres_api
    slug = f"ops-{uuid4().hex[:10]}"
    email = f"admin-{uuid4().hex[:8]}@example.com"
    assert client.post("/api/v1/auth/register", json={
        "organization_name": "Ops", "organization_slug": slug,
        "email": email, "password": "a-long-test-password-123",
    }).status_code == 201
    token = client.post("/api/v1/auth/login", json={
        "organization_slug": slug, "email": email, "password": "a-long-test-password-123",
    }).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    project = client.post("/api/v1/projects", headers=headers,
                          json={"name": "Orders", "slug": "orders"}).json()
    component = client.post("/api/v1/components", headers=headers, json={
        "project_id": project["id"], "external_id": "orders-api", "name": "orders-api",
        "kind": "service", "environment": "test",
    }).json()
    assert client.get("/api/v1/projects", headers=headers).json()[0]["id"] == project["id"]

    invitation_path = f"/api/v1/projects/{project['id']}/invitations"
    assert client.post(invitation_path, headers={"Authorization": "Bearer invalid"}, json={}).status_code == 401
    invitation = client.post(invitation_path, headers=headers, json={
        "project_id": project["id"], "email": "engineer@example.com", "role": "engineer",
    })
    assert invitation.status_code == 201, invitation.text
    assert client.post("/api/v1/invitations/accept", json={
        "invitation_token": invitation.json()["invitation_token"],
        "password": "another-long-test-password-456",
    }).status_code == 204
    engineer_token = client.post("/api/v1/auth/login", json={
        "organization_slug": slug, "email": "engineer@example.com",
        "password": "another-long-test-password-456",
    }).json()["access_token"]
    engineer_headers = {"Authorization": f"Bearer {engineer_token}"}
    assert client.get("/api/v1/projects", headers=engineer_headers).json()[0]["id"] == project["id"]

    key = client.post("/api/v1/alert-ingest-keys", headers=headers,
                      json={"project_id": project["id"], "name": "test-provider"})
    assert key.status_code == 201, key.text
    ingest_headers = {"Authorization": f"Bearer {key.json()['ingest_key']}"}
    alert = {"external_id": "alert-1", "component_id": component["id"],
             "fingerprint": "connection-exhaustion", "title": "Connection pool high",
             "severity": "critical", "payload": {"fixture": True}}
    first = client.post("/api/v1/alerts/ingest", headers=ingest_headers, json=alert)
    assert first.status_code == 202, first.text
    correlated = client.post("/api/v1/alerts/ingest", headers=ingest_headers, json={
        **alert, "external_id": "alert-2", "title": "Connection pool still high",
    })
    assert correlated.status_code == 202, correlated.text
    assert correlated.json()["incident_id"] == first.json()["incident_id"]
    duplicate = client.post("/api/v1/alerts/ingest", headers=ingest_headers, json=alert)
    assert duplicate.json()["id"] == first.json()["id"]
    assert duplicate.json()["occurrence_count"] == 2
    assert len(client.get(f"/api/v1/alerts?project_id={project['id']}", headers=headers).json()) == 2


    alertmanager_payload = {"status": "firing", "groupLabels": {"alertname": "PoolPressure"},
        "alerts": [{"status": "firing", "fingerprint": "am-pool-pressure",
            "labels": {"service": "orders-api", "severity": "page", "alertname": "PoolPressure"},
            "annotations": {"summary": "Database pool exhausted", "description": "Pool saturation"},
            "startsAt": "2026-12-16T12:00:00Z"}]}
    manager = client.post("/api/v1/alerts/alertmanager", headers=ingest_headers, json=alertmanager_payload)
    assert manager.status_code == 202, manager.text
    assert manager.json() == {"accepted": 1, "resolved": 0, "ignored": 0}
    manager_alert = next(row for row in client.get(
        f"/api/v1/alerts?project_id={project['id']}", headers=headers).json()
        if row["external_id"] == "alertmanager:am-pool-pressure")
    assert manager_alert["severity"] == "critical"
    assert manager_alert["incident_id"]
    resolved = client.post("/api/v1/alerts/alertmanager", headers=ingest_headers, json={
        "status": "resolved", "alerts": [{**alertmanager_payload["alerts"][0], "status": "resolved"}]})
    assert resolved.status_code == 202, resolved.text
    assert resolved.json() == {"accepted": 0, "resolved": 1, "ignored": 0}
    manager_alert_after = next(row for row in client.get(
        f"/api/v1/alerts?project_id={project['id']}", headers=headers).json()
        if row["id"] == manager_alert["id"])
    assert manager_alert_after["status"] == "resolved"
    refired = client.post("/api/v1/alerts/alertmanager", headers=ingest_headers, json={
        "status": "firing", "alerts": [alertmanager_payload["alerts"][0]]})
    assert refired.status_code == 202, refired.text
    reopened = next(row for row in client.get(
        f"/api/v1/alerts?project_id={project['id']}", headers=headers).json()
        if row["id"] == manager_alert["id"])
    assert reopened["status"] == "active"
    assert reopened["incident_id"]

    followup = client.post("/api/v1/follow-ups", headers=engineer_headers, json={
        "incident_id": first.json()["incident_id"], "title": "Review connection limits",
    })
    assert followup.status_code == 201, followup.text
    changed = client.patch(f"/api/v1/follow-ups/{followup.json()['id']}", headers=engineer_headers,
                           json={"status": "in_progress"})
    assert changed.status_code == 200 and changed.json()["status"] == "in_progress"

    job = client.post(f"/api/v1/incidents/{first.json()['incident_id']}/investigation-jobs",
                      headers=engineer_headers, json={"component_id": component["id"],
                      "environment": "test", "query": "connection pool"})
    assert job.status_code == 202, job.text
    assert job.json()["status"] == "queued"
    assert client.get(f"/api/v1/investigation-jobs/{job.json()['id']}",
                      headers=engineer_headers).json()["status"] == "queued"


def test_project_update_is_authorized_and_organization_scoped(postgres_api) -> None:
    client, _ = postgres_api
    org_slug = f"project-admin-{uuid4().hex[:10]}"
    password = "a-long-test-password-project"
    assert client.post("/api/v1/auth/register", json={
        "organization_name": "Project Admin Test", "organization_slug": org_slug,
        "email": "owner@example.com", "password": password,
    }).status_code == 201
    owner_token = client.post("/api/v1/auth/login", json={
        "organization_slug": org_slug, "email": "owner@example.com", "password": password,
    }).json()["access_token"]
    owner = {"Authorization": f"Bearer {owner_token}"}
    project = client.post("/api/v1/projects", headers=owner,
                          json={"name": "Orders", "slug": "orders"}).json()
    second = client.post("/api/v1/projects", headers=owner,
                         json={"name": "Payments", "slug": "payments"}).json()

    listed = client.get("/api/v1/projects", headers=owner)
    assert listed.status_code == 200
    assert {p["id"]: p["membership_role"] for p in listed.json()} == {
        project["id"]: "organization_admin", second["id"]: "organization_admin",
    }
    updated = client.put(f"/api/v1/projects/{project['id']}", headers=owner, json={
        "name": "  Orders Platform  ", "slug": "orders-platform",
    })
    assert updated.status_code == 200, updated.text
    assert updated.json()["name"] == "Orders Platform"
    assert updated.json()["slug"] == "orders-platform"

    assert client.put(f"/api/v1/projects/{second['id']}", headers=owner, json={
        "name": "Duplicate", "slug": "orders-platform",
    }).status_code == 409
    assert client.put(f"/api/v1/projects/{second['id']}", headers=owner, json={
        "name": "   ", "slug": "valid-slug",
    }).status_code == 422

    admin_invitation = client.post(f"/api/v1/projects/{second['id']}/invitations", headers=owner, json={
        "project_id": second["id"], "email": "project-admin@example.com", "role": "project_admin",
    }).json()
    assert client.post("/api/v1/invitations/accept", json={
        "invitation_token": admin_invitation["invitation_token"],
        "password": "a-long-project-admin-password",
    }).status_code == 204
    project_admin_token = client.post("/api/v1/auth/login", json={
        "organization_slug": org_slug, "email": "project-admin@example.com",
        "password": "a-long-project-admin-password",
    }).json()["access_token"]
    project_admin_result = client.put(f"/api/v1/projects/{second['id']}",
        headers={"Authorization": f"Bearer {project_admin_token}"}, json={
            "name": "Payments Administered", "slug": "payments-administered",
        })
    assert project_admin_result.status_code == 200
    assert project_admin_result.json()["membership_role"] == "project_admin"

    invitation = client.post(f"/api/v1/projects/{project['id']}/invitations", headers=owner, json={
        "project_id": project["id"], "email": "viewer@example.com", "role": "viewer",
    }).json()
    assert client.post("/api/v1/invitations/accept", json={
        "invitation_token": invitation["invitation_token"],
        "password": "a-long-viewer-password",
    }).status_code == 204
    viewer_token = client.post("/api/v1/auth/login", json={
        "organization_slug": org_slug, "email": "viewer@example.com",
        "password": "a-long-viewer-password",
    }).json()["access_token"]
    viewer = {"Authorization": f"Bearer {viewer_token}"}
    visible = client.get("/api/v1/projects", headers=viewer)
    assert visible.status_code == 200
    assert visible.json()[0]["membership_role"] == "viewer"
    assert client.put(f"/api/v1/projects/{project['id']}", headers=viewer, json={
        "name": "Unauthorized", "slug": "unauthorized",
    }).status_code == 403
    assert client.put(f"/api/v1/projects/{second['id']}", headers=viewer, json={
        "name": "Cross project", "slug": "cross-project",
    }).status_code == 404

    other_slug = f"other-{uuid4().hex[:10]}"
    assert client.post("/api/v1/auth/register", json={
        "organization_name": "Other organization", "organization_slug": other_slug,
        "email": "other@example.com", "password": "a-long-other-password",
    }).status_code == 201
    other_token = client.post("/api/v1/auth/login", json={
        "organization_slug": other_slug, "email": "other@example.com",
        "password": "a-long-other-password",
    }).json()["access_token"]
    assert client.put(f"/api/v1/projects/{project['id']}",
                      headers={"Authorization": f"Bearer {other_token}"}, json={
                          "name": "Cross tenant", "slug": "cross-tenant",
                      }).status_code == 404
