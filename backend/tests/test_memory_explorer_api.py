from datetime import datetime, timedelta, timezone
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

import backend.config
from backend import api as api_module
from backend import worker as worker_module
from backend.models import Component, EvidenceRecord, IncidentOutcome, VerificationResult
from backend.services import memory_retention
from backend.services.experience_memory import recall_local_experiences
from backend.services.memory_retention import retain_confirmed_outcome


def _workspace(client: TestClient):
    slug = f"memory-{uuid4().hex[:10]}"
    email = f"owner-{uuid4().hex[:8]}@example.com"
    assert client.post("/api/v1/auth/register", json={
        "organization_name": "Memory test", "organization_slug": slug,
        "email": email, "password": "a-long-test-password-123",
    }).status_code == 201
    token = client.post("/api/v1/auth/login", json={
        "organization_slug": slug, "email": email, "password": "a-long-test-password-123",
    }).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    project = client.post("/api/v1/projects", headers=headers,
                          json={"name": "Commerce", "slug": "commerce"}).json()
    component = client.post("/api/v1/components", headers=headers, json={
        "project_id": project["id"], "external_id": "orders", "name": "Orders",
        "kind": "service", "environment": "development",
    }).json()
    incident = client.post("/api/v1/incidents", headers=headers, json={
        "project_id": project["id"], "title": "Connection exhaustion",
    }).json()
    return headers, project, component, incident


def test_memory_library_detail_versions_and_project_isolation(postgres_api):
    client, _ = postgres_api
    headers, project, component, incident = _workspace(client)
    resolved = client.post(f"/api/v1/incidents/{incident['id']}/resolve", headers=headers, json={
        "component_id": component["id"],
        "root_cause": "Direct connection pool exhausted",
        "remediation": "Use a bounded database connection pool",
        "outcome": "Connection count returned to normal",
        "lessons": "Re-check topology after deployment changes",
    })
    assert resolved.status_code == 201, resolved.text
    outcome_id = resolved.json()["id"]
    overview = client.get(f"/api/v1/memory/overview?project_id={project['id']}", headers=headers)
    assert overview.status_code == 200
    assert overview.json()["total_confirmed_outcomes"] == 1
    analytics = overview.json()["analytics"]
    assert analytics["timeline"][-1]["count"] == 1
    assert analytics["by_environment"] == {"development": 1}
    assert analytics["by_component"] == {"Orders": 1}
    assert analytics["by_record_type"] == {"confirmed_incident_experience": 1}
    library = client.get(f"/api/v1/memory/library?project_id={project['id']}&environment=development",
                         headers=headers)
    assert library.status_code == 200
    assert [row["id"] for row in library.json()] == [outcome_id]
    assert client.get(f"/api/v1/memory/library?project_id={project['id']}&sort_by=not_a_field",
                      headers=headers).status_code == 422
    detail = client.get(f"/api/v1/memory/outcomes/{outcome_id}", headers=headers)
    assert detail.status_code == 200
    structured = detail.json()["structured_memory"]
    assert structured["source"] == "postgresql_incident_outcome"
    assert structured["provenance"]["incident_id"] == incident["id"]
    versions = client.get(f"/api/v1/memory/outcomes/{outcome_id}/versions", headers=headers)
    assert versions.status_code == 200
    assert [row["version"] for row in versions.json()] == [1]
    assert client.get(f"/api/v1/memory/overview?project_id={uuid4()}", headers=headers).status_code == 404


def test_memory_correction_is_append_only_and_retries_stable_outcome(postgres_api):
    client, _ = postgres_api
    headers, project, component, incident = _workspace(client)
    created = client.post(f"/api/v1/incidents/{incident['id']}/resolve", headers=headers, json={
        "component_id": component["id"], "root_cause": "Direct connection pool exhausted",
        "remediation": "Use a bounded database connection pool",
        "outcome": "Connection count returned to normal",
    })
    assert created.status_code == 201, created.text
    outcome_id = created.json()["id"]
    corrected = client.post(f"/api/v1/memory/outcomes/{outcome_id}/correct", headers=headers, json={
        "root_cause": "Unbounded worker fan-out exhausted connections",
        "remediation": "Bound concurrent workers and connection pools",
        "outcome": "Connections returned below the configured limit",
        "lessons": "Size concurrency against pool capacity",
        "change_reason": "Reviewed incident evidence corrected the initial diagnosis",
    })
    assert corrected.status_code == 200, corrected.text
    assert corrected.json()["id"] == outcome_id
    assert corrected.json()["memory_version"] == 2
    versions = client.get(f"/api/v1/memory/outcomes/{outcome_id}/versions", headers=headers).json()
    assert [row["version"] for row in versions] == [1, 2]
    assert versions[1]["change_reason"].startswith("Reviewed incident evidence")
    assert client.get(f"/api/v1/memory/overview?project_id={project['id']}", headers=headers).json()["total_confirmed_outcomes"] == 1


def test_memory_critic_records_deterministic_conflict_without_resolving_it(postgres_api):
    client, _ = postgres_api
    headers, project, component, first_incident = _workspace(client)
    first = client.post(f"/api/v1/incidents/{first_incident['id']}/resolve", headers=headers, json={
        "component_id": component["id"], "root_cause": "Connection pool exhausted",
        "remediation": "Reduce worker concurrency", "outcome": "Recovered",
    })
    second_incident = client.post("/api/v1/incidents", headers=headers, json={
        "project_id": project["id"], "title": "Recurring pool exhaustion",
    }).json()
    second = client.post(f"/api/v1/incidents/{second_incident['id']}/resolve", headers=headers, json={
        "component_id": component["id"], "root_cause": "Database credentials expired",
        "remediation": "Rotate application credentials", "outcome": "Recovered after rotation",
    })
    assert first.status_code == second.status_code == 201
    result = client.post(f"/api/v1/memory/critic?project_id={project['id']}", headers=headers)
    assert result.status_code == 200, result.text
    conflicts = client.get(f"/api/v1/memory/conflicts?project_id={project['id']}", headers=headers)
    assert conflicts.status_code == 200
    assert len(conflicts.json()) == 1
    conflict = conflicts.json()[0]
    assert conflict["status"] == "open"
    assert set(conflict["memory_ids"]) == {first.json()["id"], second.json()["id"]}
    assert conflict["finding"]["human_review_required"] is True


def test_memory_critic_surfaces_assumption_and_similar_memory_candidates_advisorially(postgres_api):
    client, sessions = postgres_api
    headers, project, component, first_incident = _workspace(client)
    first = client.post(f"/api/v1/incidents/{first_incident['id']}/resolve", headers=headers, json={
        "component_id": component["id"], "root_cause": "Connection pool exhausted",
        "remediation": "Reduce worker concurrency", "outcome": "Recovered",
    })
    second_incident = client.post("/api/v1/incidents", headers=headers, json={
        "project_id": project["id"], "title": "Pool exhaustion recurred",
    }).json()
    second = client.post(f"/api/v1/incidents/{second_incident['id']}/resolve", headers=headers, json={
        "component_id": component["id"], "root_cause": "Connection pool exhausted",
        "remediation": "Increase pool capacity", "outcome": "Recovered after resizing",
    })
    assert first.status_code == second.status_code == 201
    with sessions() as db:
        for outcome_id, expected in ((first.json()["id"], 10), (second.json()["id"], 20)):
            row = db.get(IncidentOutcome, outcome_id)
            memory = dict(row.structured_memory)
            memory["assumptions"] = [{"precondition_key": "pool.maximum_connections",
                                      "expected": expected, "source_evidence_ids": []}]
            row.structured_memory = memory
        db.commit()
    result = client.post(f"/api/v1/memory/critic?project_id={project['id']}", headers=headers)
    assert result.status_code == 200, result.text
    findings = client.get(f"/api/v1/memory/conflicts?project_id={project['id']}", headers=headers).json()
    kinds = {item["conflict_type"] for item in findings}
    assert "conflicting_assumptions" in kinds
    assert "similar_memory_candidate" in kinds
    assert all(item["status"] == "open" for item in findings)
    assert all(item["finding"]["human_review_required"] is True for item in findings)


def test_retention_failure_recovers_with_stable_idempotency_key(postgres_api, monkeypatch):
    client, sessions = postgres_api
    headers, _project, component, incident = _workspace(client)
    monkeypatch.setattr(backend.config, "get_settings", lambda: type("Settings", (), {"hindsight_api_key": object()})())
    attempts = []
    def fail_once(org_id, content, *, document_id, project_id, metadata):
        attempts.append(document_id)
        raise httpx.TimeoutException("provider timeout")
    monkeypatch.setattr(api_module, "retain_outcome", fail_once)
    response = client.post(f"/api/v1/incidents/{incident['id']}/resolve", headers=headers, json={
        "component_id": component["id"], "root_cause": "Direct database connections saturated",
        "remediation": "Bound worker and pool concurrency", "outcome": "Connections normalized",
    })
    assert response.status_code == 201, response.text
    assert response.json()["memory_status"] == "failed"
    assert response.json()["memory_attempt_count"] == 1
    outcome_id = response.json()["id"]
    with sessions() as db:
        outcome = db.get(IncidentOutcome, outcome_id)
        returned = retain_confirmed_outcome(
            db, outcome,
            retain_fn=lambda org_id, content, *, document_id, project_id, metadata:
                attempts.append(document_id) or "provider-memory-id",
        )
        assert returned.memory_status == "retained"
        assert returned.memory_attempt_count == 2
        assert returned.memory_id == "provider-memory-id"
    assert attempts == [outcome.id, outcome.id]


def test_concurrent_manual_retention_is_not_restarted(postgres_api, monkeypatch):
    client, sessions = postgres_api
    headers, _project, component, incident = _workspace(client)
    created = client.post(f"/api/v1/incidents/{incident['id']}/resolve", headers=headers, json={
        "component_id": component["id"], "root_cause": "Direct database connections saturated",
        "remediation": "Bound worker and pool concurrency", "outcome": "Connections normalized",
    })
    assert created.status_code == 201
    with sessions() as db:
        outcome = db.get(IncidentOutcome, created.json()["id"])
        outcome.memory_status = "processing"
        db.commit()
    response = client.post(f"/api/v1/outcomes/{created.json()['id']}/retain", headers=headers)
    assert response.status_code == 409


def test_worker_reclaims_stale_memory_attempt_and_recovers(postgres_api, monkeypatch):
    client, sessions = postgres_api
    headers, _project, component, incident = _workspace(client)
    created = client.post(f"/api/v1/incidents/{incident['id']}/resolve", headers=headers, json={
        "component_id": component["id"], "root_cause": "Direct database connections saturated",
        "remediation": "Bound worker and pool concurrency", "outcome": "Connections normalized",
    })
    assert created.status_code == 201
    with sessions() as db:
        outcome = db.get(IncidentOutcome, created.json()["id"])
        outcome.memory_status = "processing"
        outcome.memory_processing_started_at = datetime.now(timezone.utc) - timedelta(minutes=11)
        db.commit()
    monkeypatch.setattr(backend.config, "get_settings",
                        lambda: type("Settings", (), {"hindsight_api_key": object()})())
    monkeypatch.setattr(worker_module, "retain_confirmed_outcome",
                        lambda db, record: memory_retention.retain_confirmed_outcome(
                            db, record,
                            retain_fn=lambda org_id, content, *, document_id, project_id, metadata: "recovered-id",
                        ))
    assert worker_module._process_one_memory_retry(session_factory=sessions) is True
    with sessions() as db:
        outcome = db.get(IncidentOutcome, created.json()["id"])
        assert outcome.memory_status == "retained"
        assert outcome.memory_id == "recovered-id"
        assert outcome.memory_attempt_count == 2


def test_effectiveness_requires_fresh_authoritative_evidence(postgres_api):
    client, sessions = postgres_api
    headers, project, component, incident = _workspace(client)
    remediation = client.post("/api/v1/remediations", headers=headers, json={
        "project_id": project["id"], "title": "Bound database connections",
        "strategy": "Limit worker concurrency to the verified pool capacity",
    })
    assert remediation.status_code == 201, remediation.text
    now = datetime.now(timezone.utc)
    applied_at = now - timedelta(days=2)
    execution = client.post(f"/api/v1/memory/remediation?project_id={project['id']}",
                            headers=headers, json={
        "remediation_id": remediation.json()["id"], "incident_id": incident["id"],
        "component_id": component["id"], "applied_at": applied_at.isoformat(),
        "recovery_status": "recovered",
    })
    assert execution.status_code == 201, execution.text
    assert execution.json()["effectiveness"] == "unverified"
    organization_id = project["organization_id"]
    with sessions() as db:
        stale = EvidenceRecord(
            organization_id=organization_id, incident_id=incident["id"],
            component_id=component["id"], provider="verified-provider",
            source_ref="test:stale", evidence_type="recovery.check",
            payload={"healthy": True}, observed_at=now - timedelta(hours=30),
            verified_at=now - timedelta(hours=30), authority="authoritative",
            source_kind="provider", environment="development",
        )
        fresh = EvidenceRecord(
            organization_id=organization_id, incident_id=incident["id"],
            component_id=component["id"], provider="verified-provider",
            source_ref="test:fresh", evidence_type="recovery.check",
            payload={"healthy": True}, observed_at=now - timedelta(hours=1),
            verified_at=now - timedelta(hours=1), authority="authoritative",
            source_kind="provider", environment="development",
        )
        db.add_all([stale, fresh])
        db.commit()
        stale_id, fresh_id = str(stale.id), str(fresh.id)
    review_path = f"/api/v1/memory/remediation/{execution.json()['id']}/review"
    payload = {"effectiveness": "effective", "review_note": "Recovery verified after application.",
               "evidence_ids": [stale_id]}
    assert client.post(review_path, headers=headers, json=payload).status_code == 422
    payload["evidence_ids"] = [fresh_id]
    reviewed = client.post(review_path, headers=headers, json=payload)
    assert reviewed.status_code == 200, reviewed.text
    assert reviewed.json()["effectiveness"] == "effective"
    assert reviewed.json()["review_note"] == payload["review_note"]


def test_recurrence_rate_requires_complete_window_and_verified_evidence(postgres_api):
    client, sessions = postgres_api
    headers, project, component, incident = _workspace(client)
    remediation = client.post("/api/v1/remediations", headers=headers, json={
        "project_id": project["id"], "title": "Cap database connections",
        "strategy": "Match workers to measured server pool capacity",
    }).json()
    now = datetime.now(timezone.utc)
    applied_at = now - timedelta(days=40)
    execution = client.post(f"/api/v1/memory/remediation?project_id={project['id']}",
                            headers=headers, json={
        "remediation_id": remediation["id"], "incident_id": incident["id"],
        "component_id": component["id"], "applied_at": applied_at.isoformat(),
        "recovery_status": "recovered",
    })
    assert execution.status_code == 201, execution.text
    observed_through = applied_at + timedelta(days=31)
    with sessions() as db:
        evidence = EvidenceRecord(
            organization_id=project["organization_id"], incident_id=incident["id"],
            component_id=component["id"], provider="verified-provider", source_ref="test:window",
            evidence_type="recovery.window", payload={"monitoring_window_closed": True},
            observed_at=observed_through, verified_at=now, authority="authoritative",
            source_kind="provider", environment="development",
        )
        fresh_review_evidence = EvidenceRecord(
            organization_id=project["organization_id"], incident_id=incident["id"],
            component_id=component["id"], provider="verified-provider", source_ref="test:fresh-review",
            evidence_type="recovery.check", payload={"healthy": True},
            observed_at=now - timedelta(hours=1), verified_at=now - timedelta(hours=1),
            authority="authoritative", source_kind="provider", environment="development",
        )
        db.add_all([evidence, fresh_review_evidence])
        db.commit()
        evidence_id, fresh_evidence_id = str(evidence.id), str(fresh_review_evidence.id)
    recurrence_path = f"/api/v1/memory/remediation/{execution.json()['id']}/recurrence"
    premature = client.post(recurrence_path, headers=headers, json={
        "observed_through": (applied_at + timedelta(days=10)).isoformat(),
        "evidence_ids": [fresh_evidence_id],
    })
    assert premature.status_code == 422
    review = client.post(f"/api/v1/memory/remediation/{execution.json()['id']}/review",
                         headers=headers, json={
        "effectiveness": "effective", "review_note": "Recovery verified from authoritative data.",
        "evidence_ids": [fresh_evidence_id],
    })
    assert review.status_code == 200, review.text
    measured = client.post(recurrence_path, headers=headers, json={
        "observed_through": observed_through.isoformat(), "evidence_ids": [evidence_id],
    })
    assert measured.status_code == 200, measured.text
    assert measured.json()["recurrence_window_days"] == 30
    assert measured.json()["recurrence_reviewed_at"]
    overview = client.get(f"/api/v1/memory/overview?project_id={project['id']}", headers=headers).json()
    assert overview["remediation"]["recurrence_rate"] == 0
    assert overview["remediation"]["analytics"]["recurrence_observed_records"] == 1


def test_legacy_memory_with_unknown_environment_is_not_used_as_scoped_context(postgres_api):
    client, sessions = postgres_api
    headers, _project, component, incident = _workspace(client)
    created = client.post(f"/api/v1/incidents/{incident['id']}/resolve", headers=headers, json={
        "component_id": component["id"], "root_cause": "Direct database connections saturated",
        "remediation": "Bound worker and pool concurrency", "outcome": "Connections normalized",
    })
    assert created.status_code == 201, created.text
    with sessions() as db:
        outcome = db.get(IncidentOutcome, created.json()["id"])
        memory = dict(outcome.structured_memory)
        memory["environment"] = None
        memory["architecture_fingerprint"] = None
        memory["architecture_snapshot"] = {}
        outcome.structured_memory = memory
        db.commit()
        rows = recall_local_experiences(
            db, outcome.organization_id, "connections saturated", project_id=outcome.project_id,
        )
        scoped_rows = recall_local_experiences(
            db, outcome.organization_id, "connections saturated", project_id=outcome.project_id,
            environment="development",
        )
        assert len(rows) == 1
        assert rows[0]["scope_verified"] is False
        assert rows[0]["environment"] is None
        assert scoped_rows == []


def test_memory_critic_flags_changed_architecture_without_creating_verdict(postgres_api):
    client, sessions = postgres_api
    headers, project, component, incident = _workspace(client)
    created = client.post(f"/api/v1/incidents/{incident['id']}/resolve", headers=headers, json={
        "component_id": component["id"], "root_cause": "Direct database connections saturated",
        "remediation": "Bound worker and pool concurrency", "outcome": "Connections normalized",
    })
    assert created.status_code == 201, created.text
    with sessions() as db:
        current_component = db.get(Component, component["id"])
        current_component.environment = "staging"
        db.commit()
    result = client.post(f"/api/v1/memory/critic?project_id={project['id']}", headers=headers)
    assert result.status_code == 200, result.text
    conflicts = client.get(f"/api/v1/memory/conflicts?project_id={project['id']}", headers=headers).json()
    assert len(conflicts) == 1
    assert conflicts[0]["conflict_type"] == "architecture_changed_since_memory"
    assert "environment" in conflicts[0]["finding"]["changed_fields"]
    with sessions() as db:
        assert db.query(VerificationResult).filter(
            VerificationResult.organization_id == project["organization_id"],
        ).count() == 0


def test_architecture_memory_compares_dependency_events_without_claiming_applicability(postgres_api):
    client, _sessions = postgres_api
    headers, project, component, incident = _workspace(client)
    related = client.post("/api/v1/components", headers=headers, json={
        "project_id": project["id"], "external_id": "postgres", "name": "PostgreSQL",
        "kind": "database", "environment": "development",
    })
    outcome = client.post(f"/api/v1/incidents/{incident['id']}/resolve", headers=headers, json={
        "component_id": component["id"], "root_cause": "Pool topology changed",
        "remediation": "Bound database connections", "outcome": "Connections recovered",
    })
    assert outcome.status_code == 201, outcome.text
    evidence = client.post("/api/v1/evidence", headers=headers, json={
        "incident_id": incident["id"], "component_id": component["id"],
        "provider": "test-provider", "source_ref": "architecture:dependency",
        "evidence_type": "configuration_snapshot", "payload": {"dependency": "postgres"},
        "observed_at": datetime.now(timezone.utc).isoformat(),
    })
    assert evidence.status_code == 201, evidence.text
    event = client.post("/api/v1/architecture/events", headers=headers, json={
        "project_id": project["id"], "component_id": component["id"],
        "environment": "development", "event_kind": "dependency_added",
        "related_component_id": related.json()["id"], "evidence_id": evidence.json()["id"],
        "valid_from": datetime.now(timezone.utc).isoformat(), "note": "Dependency asserted by configuration evidence",
    })
    assert event.status_code == 201, event.text
    response = client.get(f"/api/v1/memory/architecture?project_id={project['id']}&component_id={component['id']}",
                          headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["history"][0]["added_dependencies"] == [related.json()["id"]]
    assert body["history"][0]["remediation_applicability"] == "not_evaluated"
    assert body["architecture_events"][0]["id"] == event.json()["id"]
    assert body["architecture_events"][0]["evidence_id"] == evidence.json()["id"]
