from datetime import datetime, timedelta, timezone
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
    monkeypatch.setattr(api_module, "retain_outcome", lambda org_id, content, document_id=None, project_id=None, metadata=None: retained.append((org_id, content, document_id, project_id)) or "memory-1")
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
    }).status_code == 200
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
    }).status_code == 200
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
    }).status_code == 200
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


def test_access_admin_org_update_membership_and_invitation_lifecycle(postgres_api) -> None:
    client, _ = postgres_api
    suffix = uuid4().hex[:10]
    org_slug = f"access-{suffix}"
    password = "a-long-admin-password-access"
    assert client.post("/api/v1/auth/register", json={
        "organization_name": "Access Test", "organization_slug": org_slug,
        "email": "root@example.com", "password": password,
    }).status_code == 201
    root = client.post("/api/v1/auth/login", json={
        "organization_slug": org_slug, "email": "root@example.com", "password": password,
    }).json()["access_token"]
    root_headers = {"Authorization": f"Bearer {root}"}
    project = client.post("/api/v1/projects", headers=root_headers,
                          json={"name": "Access Project", "slug": "access-project"}).json()
    project_id = project["id"]

    changed_org = client.put("/api/v1/organizations/me", headers=root_headers,
                             json={"name": "Access Test Updated", "slug": org_slug})
    assert changed_org.status_code == 200
    assert changed_org.json()["name"] == "Access Test Updated"
    duplicate_slug = f"duplicate-{suffix}"
    assert client.post("/api/v1/auth/register", json={
        "organization_name": "Slug Owner", "organization_slug": duplicate_slug,
        "email": "slug-owner@example.com", "password": "a-long-slug-owner-password",
    }).status_code == 201
    assert client.put("/api/v1/organizations/me", headers=root_headers,
                      json={"name": "Duplicate", "slug": duplicate_slug}).status_code == 409
    invite = client.post(f"/api/v1/projects/{project_id}/invitations", headers=root_headers, json={
        "project_id": project_id, "email": f"engineer-{suffix}@example.com", "role": "engineer",
    })
    assert invite.status_code == 201
    invite_id, secret = invite.json()["id"], invite.json()["invitation_token"]
    listed = client.get(f"/api/v1/projects/{project_id}/invitations", headers=root_headers)
    assert listed.status_code == 200
    assert listed.json()[0]["status"] == "pending"
    assert "invitation_token" not in listed.json()[0] and "token_hash" not in listed.json()[0]
    assert client.delete(f"/api/v1/projects/{project_id}/invitations/{invite_id}",
                         headers=root_headers).status_code == 204
    revoked = client.get(f"/api/v1/projects/{project_id}/invitations", headers=root_headers).json()[0]
    assert revoked["status"] == "revoked"
    assert revoked["revoked_at"] is not None
    assert client.post("/api/v1/invitations/accept", json={
        "invitation_token": secret, "password": "a-long-invitee-password",
    }).status_code == 404

    accepted_invite = client.post(f"/api/v1/projects/{project_id}/invitations", headers=root_headers, json={
        "project_id": project_id, "email": f"member-{suffix}@example.com", "role": "viewer",
    }).json()
    assert client.post("/api/v1/invitations/accept", json={
        "invitation_token": accepted_invite["invitation_token"],
        "password": "a-long-invited-member-password",
    }).status_code == 200
    member_email = f"member-{suffix}@example.com"
    member_token = client.post("/api/v1/auth/login", json={
        "organization_slug": org_slug, "email": member_email,
        "password": "a-long-invited-member-password",
    }).json()["access_token"]
    member_headers = {"Authorization": f"Bearer {member_token}"}
    assert client.put("/api/v1/organizations/me", headers=member_headers,
                      json={"name": "Unauthorized", "slug": org_slug}).status_code == 403
    assert client.post(f"/api/v1/projects/{project_id}/invitations", headers=member_headers, json={
        "project_id": project_id, "email": f"blocked-{suffix}@example.com", "role": "viewer",
    }).status_code == 403

    second_project = client.post("/api/v1/projects", headers=root_headers, json={
        "name": "Second Access Project", "slug": f"second-access-{suffix}",
    }).json()
    second_invite = client.post(
        f"/api/v1/projects/{second_project['id']}/invitations", headers=root_headers,
        json={"project_id": second_project["id"], "email": member_email, "role": "engineer"},
    ).json()
    second_acceptance = client.post("/api/v1/invitations/accept", json={
        "invitation_token": second_invite["invitation_token"],
        # Existing users must prove account ownership with their current password.
        "password": "a-long-invited-member-password",
    })
    assert second_acceptance.status_code == 200, second_acceptance.text
    assert second_acceptance.json()["requires_existing_login"] is True
    invited_member_id = next(
        row["user_id"] for row in client.get(
            f"/api/v1/projects/{project_id}/members", headers=root_headers,
        ).json() if row["email"] == member_email
    )
    assert client.patch(f"/api/v1/projects/{project_id}/members/{invited_member_id}",
                        headers=member_headers, json={"role": "engineer"}).status_code == 403
    assert client.delete(f"/api/v1/projects/{project_id}/members/{invited_member_id}",
                         headers=member_headers).status_code == 403
    assert client.patch(f"/api/v1/projects/{project_id}/members/{invited_member_id}",
                        headers=root_headers, json={"role": "engineer"}).status_code == 200
    multi_project_membership = client.get("/api/v1/organizations/members", headers=root_headers).json()
    member_record = next(row for row in multi_project_membership if row["email"] == member_email)
    assert {item["project_id"] for item in member_record["project_memberships"]} == {
        project_id, second_project["id"],
    }
    assert client.delete(f"/api/v1/projects/{project_id}/members/{invited_member_id}",
                         headers=root_headers).status_code == 204
    remaining_membership = client.get("/api/v1/organizations/members", headers=root_headers).json()
    member_record = next(row for row in remaining_membership if row["email"] == member_email)
    assert len(member_record["project_memberships"]) == 1
    assert member_record["project_memberships"][0]["project_id"] == second_project["id"]
    member_rows = client.get("/api/v1/organizations/members", headers=root_headers).json()
    invited_member = next(row for row in member_rows if row["email"] == member_email)
    assert invited_member["organization_role"] == "member"
    assert invited_member["project_memberships"][0]["project_id"] == second_project["id"]
    assert invited_member["project_memberships"][0]["role"] == "engineer"

    member_list = client.get("/api/v1/organizations/members", headers=root_headers)
    assert member_list.status_code == 200
    assert all("token_hash" not in row and "password_hash" not in row for row in member_list.json())
    assert any(row["organization_role"] == "admin" for row in member_list.json())
    assert client.get(f"/api/v1/projects/{project_id}/members", headers=root_headers).status_code == 200

    other_slug = f"other-{suffix}"
    assert client.post("/api/v1/auth/register", json={
        "organization_name": "Other", "organization_slug": other_slug,
        "email": "other@example.com", "password": "a-long-other-password",
    }).status_code == 201
    other_token = client.post("/api/v1/auth/login", json={
        "organization_slug": other_slug, "email": "other@example.com",
        "password": "a-long-other-password",
    }).json()["access_token"]
    other_headers = {"Authorization": f"Bearer {other_token}"}
    assert client.get("/api/v1/organizations/members", headers=other_headers).json()[0]["email"] == "other@example.com"
    assert client.get(f"/api/v1/projects/{project_id}/invitations", headers=other_headers).status_code == 404
    assert client.patch(f"/api/v1/projects/{project_id}/members/{uuid4()}",
                        headers=other_headers, json={"role": "viewer"}).status_code == 404


def test_alert_key_listing_never_discloses_secret_and_revoked_key_is_rejected(postgres_api) -> None:
    client, _ = postgres_api
    suffix = uuid4().hex[:10]
    assert client.post("/api/v1/auth/register", json={
        "organization_name": "Key Test", "organization_slug": f"keys-{suffix}",
        "email": "key-admin@example.com", "password": "a-long-key-admin-password",
    }).status_code == 201
    token = client.post("/api/v1/auth/login", json={
        "organization_slug": f"keys-{suffix}", "email": "key-admin@example.com",
        "password": "a-long-key-admin-password",
    }).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    project = client.post("/api/v1/projects", headers=headers,
                          json={"name": "Key Project", "slug": "key-project"}).json()
    component = client.post("/api/v1/components", headers=headers, json={
        "project_id": project["id"], "external_id": "key-service", "name": "Key service",
        "kind": "service", "environment": "test",
    }).json()
    created = client.post("/api/v1/alert-ingest-keys", headers=headers, json={
        "project_id": project["id"], "name": "provider-key",
    })
    assert created.status_code == 201
    raw = created.json()["ingest_key"]
    rows = client.get(f"/api/v1/alert-ingest-keys?project_id={project['id']}", headers=headers)
    assert rows.status_code == 200 and rows.json()[0]["status"] == "active"
    assert "key_hash" not in rows.json()[0] and "ingest_key" not in rows.json()[0]
    assert client.delete(f"/api/v1/alert-ingest-keys/{created.json()['id']}", headers=headers).status_code == 204
    assert client.get(f"/api/v1/alert-ingest-keys?project_id={project['id']}", headers=headers).json()[0]["status"] == "revoked"
    rejected = client.post("/api/v1/alerts/ingest", headers={"Authorization": f"Bearer {raw}"}, json={
        "external_id": "test-alert", "component_id": component["id"], "fingerprint": "test-fp",
        "title": "Test alert", "severity": "warning",
    })
    assert rejected.status_code == 401


def test_project_analytics_uses_scoped_authoritative_otlp_and_keeps_synthetic_separate(postgres_api) -> None:
    client, _ = postgres_api
    suffix = uuid4().hex[:10]
    slug, email, password = f"analytics-{suffix}", f"analytics-{suffix}@example.com", "a-long-analytics-password"
    assert client.post("/api/v1/auth/register", json={
        "organization_name": "Analytics", "organization_slug": slug,
        "email": email, "password": password,
    }).status_code == 201
    token = client.post("/api/v1/auth/login", json={
        "organization_slug": slug, "email": email, "password": password,
    }).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    project = client.post("/api/v1/projects", headers=headers, json={
        "name": "Analytics Project", "slug": "analytics-project",
    }).json()
    component = client.post("/api/v1/components", headers=headers, json={
        "project_id": project["id"], "external_id": "api", "name": "API",
        "kind": "service", "environment": "staging", "region": "region-a",
    }).json()
    prod_credential = client.post("/api/v1/otlp-ingest-credentials", headers=headers, json={
        "project_id": project["id"], "name": "prod-collector", "trust_classification": "production",
        "trust_review_note": "Reviewed production API telemetry source.",
    }).json()
    synthetic_credential = client.post("/api/v1/otlp-ingest-credentials", headers=headers, json={
        "project_id": project["id"], "name": "lab-collector", "trust_classification": "synthetic_lab",
    }).json()
    observed = datetime.now(timezone.utc) - timedelta(seconds=20)
    start_ns = int(observed.timestamp() * 1_000_000_000)
    end_ns = start_ns + 25_000_000

    def resource(synthetic: bool = False) -> dict:
        attributes = [
            {"key": "service.name", "value": {"stringValue": "api"}},
            {"key": "deployment.environment.name", "value": {"stringValue": "staging"}},
            {"key": "cloud.region", "value": {"stringValue": "region-a"}},
        ]
        if synthetic:
            attributes.append({"key": "tracelens.synthetic", "value": {"boolValue": True}})
        return {"attributes": attributes}

    def span_payload(marked: bool = False) -> dict:
        return {"resourceSpans": [{"resource": resource(marked), "scopeSpans": [{
            "spans": [{"traceId": uuid4().hex, "spanId": uuid4().hex[:16],
                       "startTimeUnixNano": str(start_ns), "endTimeUnixNano": str(end_ns),
                       "status": {"code": 2 if not marked else 1}}],
        }]}]}
    prod_headers = {"Authorization": f"Bearer {prod_credential['credential']}"}
    synthetic_headers = {"Authorization": f"Bearer {synthetic_credential['credential']}"}
    assert client.post("/api/v1/otlp/v1/traces", headers=prod_headers,
                       json=span_payload()).status_code == 200
    metric_payload = {"resourceMetrics": [{"resource": resource(), "scopeMetrics": [{"metrics": [{
        "name": "http.server.request.count", "sum": {"dataPoints": [{
            "timeUnixNano": str(start_ns), "asInt": "7",
        }]},
    }]}]}]}
    assert client.post("/api/v1/otlp/v1/metrics", headers=prod_headers,
                       json=metric_payload).status_code == 200
    log_payload = {"resourceLogs": [{"resource": resource(), "scopeLogs": [{"logRecords": [{
        "timeUnixNano": str(start_ns), "severityText": "ERROR", "body": {"stringValue": "timeout"},
    }]}]}]}
    assert client.post("/api/v1/otlp/v1/logs", headers=prod_headers,
                       json=log_payload).status_code == 200
    assert client.post("/api/v1/otlp/v1/traces", headers=synthetic_headers,
                       json=span_payload(True)).status_code == 200

    start, end = (observed - timedelta(minutes=1)).isoformat(), (observed + timedelta(minutes=1)).isoformat()
    url = f"/api/v1/projects/{project['id']}/analytics"
    production = client.get(url, headers=headers, params={
        "start": start, "end": end, "service_id": component["id"],
        "environment": "staging", "region": "region-a", "classification": "production",
    })
    assert production.status_code == 200, production.text
    body = production.json()
    assert body["summary"]["traces"] == 1
    assert body["summary"]["metric_points"] == 1
    assert body["summary"]["logs"] == 1
    assert body["summary"]["error_rate"] == 1.0
    assert round(body["summary"]["span_p50_ms"], 1) == 25.0
    assert round(body["summary"]["span_p95_ms"], 1) == 25.0
    assert body["logs_by_severity"] == {"error": 1}
    assert body["classification"] == "production" and body["authority"] == "authoritative"
    assert body["services"][0]["health"] == "critical"
    assert "availability" not in body["summary"]
    assert any(value == 7 for point in body["series"]
               for key, value in point["metrics"].items()
               if key.endswith("· http.server.request.count"))

    synthetic = client.get(url, headers=headers, params={
        "start": start, "end": end, "service_id": component["id"], "classification": "synthetic",
    })
    assert synthetic.status_code == 200
    assert synthetic.json()["summary"]["traces"] == 1
    assert synthetic.json()["classification"] == "synthetic"
    assert synthetic.json()["authority"] == "synthetic"
    assert client.get(url, params={"start": start, "end": end}).status_code == 401
    assert client.get(url, headers=headers, params={"start": end, "end": start}).status_code == 422
    assert client.get(url, headers=headers, params={
        "start": (observed - timedelta(days=9)).isoformat(), "end": end,
    }).status_code == 422
    assert client.get(url, headers=headers, params={
        "start": start, "end": end, "service_id": str(uuid4()),
    }).status_code == 404
    foreign_slug = f"foreign-{suffix}"
    assert client.post("/api/v1/auth/register", json={
        "organization_name": "Foreign", "organization_slug": foreign_slug,
        "email": f"foreign-{suffix}@example.com", "password": password,
    }).status_code == 201
    foreign_token = client.post("/api/v1/auth/login", json={
        "organization_slug": foreign_slug, "email": f"foreign-{suffix}@example.com",
        "password": password,
    }).json()["access_token"]
    denied = client.get(url, headers={"Authorization": f"Bearer {foreign_token}"},
                        params={"start": start, "end": end})
    assert denied.status_code in (403, 404)
    assert "orders-api" not in denied.text


def test_incident_workspace_is_project_scoped_and_returns_saved_provenance(postgres_api) -> None:
    client, _ = postgres_api
    suffix = uuid4().hex[:10]
    slug, email, password = f"incident-ws-{suffix}", f"incident-ws-{suffix}@example.com", "a-long-incident-workspace-password"
    client.post("/api/v1/auth/register", json={"organization_name": "Incident", "organization_slug": slug,
        "email": email, "password": password})
    token = client.post("/api/v1/auth/login", json={"organization_slug": slug, "email": email,
        "password": password}).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    project = client.post("/api/v1/projects", headers=headers, json={"name": "Project", "slug": "project"}).json()
    incident = client.post("/api/v1/incidents", headers=headers, json={
        "project_id": project["id"], "title": "Workspace incident", "description": "Investigate safely",
    }).json()
    component = client.post("/api/v1/components", headers=headers, json={
        "project_id": project["id"], "external_id": "api", "name": "API", "kind": "service",
        "environment": "test",
    }).json()
    evidence = client.post("/api/v1/evidence", headers=headers, json={
        "incident_id": incident["id"], "component_id": component["id"], "provider": "review",
        "source_ref": "review://evidence-1", "evidence_type": "configuration",
        "payload": {"setting": "pool"}, "observed_at": datetime.now(timezone.utc).isoformat(),
        "authority": "unverified", "environment": "test",
    }).json()
    workspace = client.get(f"/api/v1/incidents/{incident['id']}/workspace", headers=headers)
    assert workspace.status_code == 200, workspace.text
    assert workspace.json()["affected_services"][0]["id"] == component["id"]
    assert workspace.json()["evidence"][0]["id"] == evidence["id"]
    assert workspace.json()["evidence"][0]["authority"] == "unverified"
    assert workspace.json()["timeline"][0]["type"] == "incident_occurred"
    assert client.get(f"/api/v1/incidents/{incident['id']}/workspace").status_code == 401
