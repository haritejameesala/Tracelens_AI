from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, update
from sqlalchemy.exc import SQLAlchemyError

from backend.models import ArchitectureEvent
from backend.services.architecture import ArchitectureScope, state_at
from backend.services.evidence import record_provider_evidence

UTC = timezone.utc


def _auth_and_project(client):
    org_slug = f"arch-{uuid4().hex[:10]}"
    email = f"sre-{uuid4().hex[:8]}@example.com"
    registered = client.post("/api/v1/auth/register", json={
        "organization_name": "Architecture test workspace", "organization_slug": org_slug,
        "email": email, "password": "test-password-long-enough-42",
    })
    assert registered.status_code == 201, registered.text
    org = registered.json()
    login = client.post("/api/v1/auth/login", json={
        "organization_slug": org_slug, "email": email,
        "password": "test-password-long-enough-42",
    })
    assert login.status_code == 200, login.text
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    project = client.post("/api/v1/projects", headers=headers,
                          json={"name": "Payments", "slug": "payments"})
    assert project.status_code == 201, project.text
    return org, headers, project.json()["id"]


def _component(client, headers, project_id: str, external_id: str, name: str) -> str:
    response = client.post("/api/v1/components", headers=headers, json={
        "project_id": project_id, "external_id": external_id, "name": name,
        "kind": "service", "environment": "production", "region": "ap-south-1",
    })
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _provider_evidence(sessions, *, organization_id, component_id, payload,
                       observed_at, scope, source_ref, incident_id=None):
    with sessions() as db:
        record = record_provider_evidence(
            db, organization_id=UUID(str(organization_id)), component_id=UUID(str(component_id)),
            provider="fixture:verified-config-adapter", source_ref=source_ref,
            evidence_type="configuration_snapshot", payload=payload,
            observed_at=observed_at, environment=scope[0], region=scope[1],
            incident_id=UUID(str(incident_id)) if incident_id else None,
            source_metadata={"fixture": True, "purpose": "isolated deterministic test"},
        )
        db.commit()
        return str(record.id)


def _event(client, headers, project_id, component_id, evidence_id, scope,
           valid_from, *, kind="attribute_set", path=None, value=None,
           related_component_id=None, supersedes_event_id=None, identity_value=None):
    payload = {
        "project_id": project_id, "component_id": component_id,
        "environment": scope[0], "region": scope[1], "event_kind": kind,
        "valid_from": valid_from.isoformat(), "evidence_id": evidence_id,
        "attribute_path": path, "value": value,
        "related_component_id": related_component_id,
        "identity_value": identity_value, "supersedes_event_id": supersedes_event_id,
    }
    response = client.post("/api/v1/architecture/events", headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _create_remediation(client, headers, project_id, title="Prior PostgreSQL remediation"):
    response = client.post("/api/v1/remediations", headers=headers, json={
        "project_id": project_id, "title": title,
        "strategy": "Adjust application connection pool and PostgreSQL connection limits.",
        "root_cause_confidence": 0.82, "historical_success_rate": 0.75,
    })
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _accepted_precondition(client, headers, remediation_id, component_id,
                           source_incident_ids, *, key, path=None, expected=None,
                           target="attribute", related_component_id=None,
                           operator="equals", environment="production",
                           region="ap-south-1", ttl=86400, origin="implicit"):
    payload = {
        "component_id": component_id, "environment": environment, "region": region,
        "precondition_key": key, "origin": origin, "predicate_target": target,
        "attribute_path": path, "related_component_id": related_component_id,
        "operator": operator, "expected": expected,
        "freshness_ttl_seconds": ttl, "required": True,
        "incident_ids": source_incident_ids, "evidence_ids": [],
    }
    created = client.post(f"/api/v1/remediations/{remediation_id}/preconditions",
                          headers=headers, json=payload)
    assert created.status_code == 201, created.text
    assumption = created.json()
    assert len(assumption["sources"]) == len(set(source_incident_ids))
    linked = client.post(f"/api/v1/assumptions/{assumption['id']}/lifecycle",
                         headers=headers, json={"to_status": "evidence_linked", "reason": "Sources attached"})
    assert linked.status_code == 200, linked.text
    if origin == "implicit":
        corroborated = client.post(f"/api/v1/assumptions/{assumption['id']}/lifecycle",
                                   headers=headers, json={"to_status": "corroborated", "reason": "Two independent incidents"})
        assert corroborated.status_code == 200, corroborated.text
    accepted = client.post(f"/api/v1/assumptions/{assumption['id']}/lifecycle",
                           headers=headers, json={"to_status": "accepted", "reason": "Reviewed by test organization admin"})
    assert accepted.status_code == 200, accepted.text
    history = client.get(f"/api/v1/assumptions/{assumption['id']}/lifecycle", headers=headers)
    assert sorted(item["to_status"] for item in history.json()) == sorted([
        "candidate", "evidence_linked", *( ["corroborated"] if origin == "implicit" else [] ), "accepted"
    ])
    return assumption["id"]


def _verify(client, headers, remediation_id, component_id, *, environment="production",
            region="ap-south-1", valid_time=None, known_at=None, incident_id=None):
    response = client.post("/api/v1/verification", headers=headers, json={
        "remediation_id": remediation_id, "component_id": component_id,
        "environment": environment, "region": region,
        "valid_time": valid_time.isoformat() if valid_time else None,
        "known_at": known_at.isoformat() if known_at else None,
        "incident_id": incident_id,
    })
    assert response.status_code == 201, response.text
    return response.json()


def test_canonical_partial_migration_temporal_rollback_and_audited_verdicts(postgres_api, monkeypatch):
    # Keep this deterministic integration test offline and independent from developer credentials.
    from types import SimpleNamespace

    import backend.api as api_module
    import backend.config as config_module
    import backend.services.investigation as investigation_service

    monkeypatch.setattr(investigation_service, "get_settings", lambda: SimpleNamespace(
        groq_api_key=None, hindsight_api_key=None))
    recalled = [{"id": "memory-orders", "outcome_id": "outcome-orders", "incident_id": "historical-orders",
                 "project_id": "project-scope", "component_id": "orders-api", "environment": "production",
                 "source": "postgresql_fallback", "text": "Historical pool remediation: bounded direct PostgreSQL pool.",
                 "provenance": {"outcome_id": "outcome-orders", "incident_id": "historical-orders"}}]
    monkeypatch.setattr(investigation_service, "recall_local_experiences", lambda *args, **kwargs: recalled)
    monkeypatch.setattr(api_module, "retain_outcome", lambda org_id, content, document_id=None, project_id=None, metadata=None: "memory-orders")
    monkeypatch.setattr(config_module, "get_settings", lambda: SimpleNamespace(hindsight_api_key=object()))
    client, sessions = postgres_api
    org, headers, project_id = _auth_and_project(client)
    scope = ("production", "ap-south-1")
    now = datetime.now(UTC)
    initial_valid = now - timedelta(days=1)
    orders = _component(client, headers, project_id, "svc:orders-api", "orders-api")
    legacy = _component(client, headers, project_id, "svc:legacy-worker", "legacy-worker")
    postgres = _component(client, headers, project_id, "db:postgres-primary", "postgres-primary")
    pooler = _component(client, headers, project_id, "proxy:pgbouncer", "PgBouncer")
    incident_ids = []
    for title in ("Initial exhaustion", "Repeated connection saturation"):
        incident = client.post("/api/v1/incidents", headers=headers, json={
            "project_id": project_id, "title": title,
        })
        assert incident.status_code == 201, incident.text
        incident_ids.append(incident.json()["id"])

    retained_outcome = client.post(f"/api/v1/incidents/{incident_ids[0]}/resolve", headers=headers, json={
        "component_id": orders, "root_cause": "Direct connection pool exhaustion",
        "remediation": "Bound the application pool and restore database requests",
        "outcome": "Confirmed recovered", "lessons": "Recheck connectivity assumptions after migration",
    })
    assert retained_outcome.status_code == 201, retained_outcome.text
    assert retained_outcome.json()["memory_status"] == "retained"
    assert retained_outcome.json()["memory_id"] == "memory-orders"

    remediation_id = _create_remediation(client, headers, project_id)
    path_values = {
        "database.connection_mode": "direct_postgres",
        "deployment.environment": "production",
        "database.cluster": "postgres-primary",
        "database.pool_config_version": "v1",
    }
    initial_event_ids = {}
    for component_id in (orders, legacy):
        evidence_id = _provider_evidence(
            sessions, organization_id=org["id"], component_id=component_id,
            payload={"attributes": path_values, "dependencies": [postgres]},
            observed_at=now - timedelta(minutes=5), scope=scope,
            source_ref=f"fixture://verified-config/{component_id}/initial",
        )
        for path, value in path_values.items():
            event = _event(client, headers, project_id, component_id, evidence_id,
                           scope, initial_valid, path=path, value=value)
            if path == "database.connection_mode":
                initial_event_ids[component_id] = event["id"]
        dep_event = _event(client, headers, project_id, component_id, evidence_id,
                           scope, initial_valid, kind="dependency_added",
                           related_component_id=postgres)
        initial_event_ids[f"{component_id}_dependency"] = dep_event["id"]
        if component_id == legacy:
            _event(client, headers, project_id, component_id, evidence_id, scope,
                   initial_valid, kind="identity_changed", identity_value="svc:legacy-worker")
        for path, value in path_values.items():
            _accepted_precondition(client, headers, remediation_id, component_id,
                                   incident_ids, key=path, path=path, expected=value)
        _accepted_precondition(client, headers, remediation_id, component_id,
                               incident_ids, key="direct PostgreSQL dependency", target="dependency",
                               related_component_id=postgres, operator="exists", expected=None)

    retrieved = client.get("/api/v1/remediations/search", headers=headers, params={
        "project_id": project_id, "component_id": orders,
        "environment": scope[0], "region": scope[1], "q": "connection pool",
    })
    assert retrieved.status_code == 200, retrieved.text
    assert [item["id"] for item in retrieved.json()] == [remediation_id]

    before_migration = _verify(client, headers, remediation_id, legacy)
    assert before_migration["verdict"] == "APPLICABLE"
    assert before_migration["explanation"]["root_cause_confidence"] == 0.82
    assert before_migration["explanation"]["historical_success_rate"] == 0.75
    assert client.get(f"/api/v1/verification/{before_migration['id']}", headers=headers).json() == before_migration

    migration_valid = now - timedelta(hours=1)
    migration_evidence = _provider_evidence(
        sessions, organization_id=org["id"], component_id=orders,
        payload={"attributes": {"database.connection_mode": "pgbouncer_transaction"},
                 "dependencies": [pooler]},
        observed_at=now - timedelta(minutes=2), scope=scope,
        source_ref="fixture://verified-config/orders-api/pgbouncer-migration",
    )
    migration_mode = _event(client, headers, project_id, orders, migration_evidence,
                            scope, migration_valid, path="database.connection_mode",
                            value="pgbouncer_transaction",
                            supersedes_event_id=initial_event_ids[orders])
    remove_direct = _event(client, headers, project_id, orders, migration_evidence,
                           scope, migration_valid, kind="dependency_removed",
                           related_component_id=postgres,
                           supersedes_event_id=initial_event_ids[f"{orders}_dependency"])
    pool_event = _event(client, headers, project_id, orders, migration_evidence,
                        scope, migration_valid, kind="dependency_added",
                        related_component_id=pooler)
    assert migration_mode["sequence_no"] < pool_event["sequence_no"]
    for mutation in (
        update(ArchitectureEvent).where(ArchitectureEvent.id == UUID(migration_mode["id"]))
        .values(note="tampered"),
        delete(ArchitectureEvent).where(ArchitectureEvent.id == UUID(migration_mode["id"])),
    ):
        with sessions() as db:
            with pytest.raises(SQLAlchemyError):
                db.execute(mutation)
                db.flush()
            db.rollback()

    contradicted = _verify(client, headers, remediation_id, orders)
    assert contradicted["verdict"] == "CONTRADICTED"
    assert contradicted["explanation"]["violated_conditions"]
    assert all(item["evidence_refs"] for item in contradicted["explanation"]["evaluated_preconditions"]
               if item["state"] == "violated")
    investigation_response = client.post(
        f"/api/v1/incidents/{incident_ids[0]}/investigations", headers=headers,
        json={"component_id": orders, "environment": scope[0], "region": scope[1],
              "query": "connection pool PostgreSQL exhaustion PgBouncer"},
    )
    assert investigation_response.status_code == 201, investigation_response.text
    investigation = investigation_response.json()
    assert investigation["status"] == "completed"
    assert investigation["report"]["ai_status"] == "evidence_only"
    assert investigation["report"]["remediations"], "scoped historical candidate should survive query terms"
    assert investigation["report"]["verification"][0]["verdict"] == "CONTRADICTED"
    saved_memory = investigation["report"]["memory"][0]
    assert saved_memory["source"] == "postgresql_fallback"
    assert saved_memory["incident_id"] == "historical-orders"
    assert saved_memory["provenance"]["outcome_id"] == "outcome-orders"
    assert migration_mode["id"] in investigation["report"]["provenance"]["architecture_event_ids"]
    assert client.get(f"/api/v1/investigations/{investigation['id']}", headers=headers).json() == investigation
    investigation_history = client.get(
        f"/api/v1/incidents/{incident_ids[0]}/investigations", headers=headers)
    assert investigation_history.status_code == 200
    assert investigation_history.json()[0]["id"] == investigation["id"]
    still_works = _verify(client, headers, remediation_id, legacy)
    assert still_works["verdict"] == "APPLICABLE"
    assert still_works["explanation"]["scope"]["component_id"] == legacy
    legacy_state = client.get(f"/api/v1/architecture/components/{legacy}/state",
                              headers=headers, params={"environment": scope[0], "region": scope[1]})
    assert legacy_state.json()["identity"] == "svc:legacy-worker"
    assert legacy_state.json()["dependencies"] == [postgres]

    record_time = datetime.fromisoformat(migration_mode["recorded_at"].replace("Z", "+00:00"))
    historical_state = client.get(
        f"/api/v1/architecture/components/{orders}/state",
        headers=headers, params={"environment": scope[0], "region": scope[1],
                                "valid_time": (now - timedelta(minutes=30)).isoformat(),
                                "known_at": (record_time - timedelta(microseconds=1)).isoformat()},
    )
    assert historical_state.status_code == 200, historical_state.text
    assert historical_state.json()["attributes"], historical_state.json()
    historical = _verify(client, headers, remediation_id, orders,
                         valid_time=now - timedelta(minutes=30),
                         known_at=record_time - timedelta(microseconds=1))
    assert historical["verdict"] == "APPLICABLE", [
        (item["key"], item["state"], item["reason"])
        for item in historical["explanation"]["evaluated_preconditions"]
    ]
    assert historical_state.json()["attributes"]["database.connection_mode"] == "direct_postgres"

    rollback_evidence = _provider_evidence(
        sessions, organization_id=org["id"], component_id=orders,
        payload={"attributes": {"database.connection_mode": "direct_postgres"},
                 "dependencies": [postgres]},
        observed_at=now - timedelta(minutes=1), scope=scope,
        source_ref="fixture://verified-config/orders-api/confirmed-rollback",
    )
    rollback_valid = now - timedelta(minutes=20)
    rollback_mode = _event(client, headers, project_id, orders, rollback_evidence,
                           scope, rollback_valid, path="database.connection_mode",
                           value="direct_postgres", supersedes_event_id=migration_mode["id"])
    _event(client, headers, project_id, orders, rollback_evidence, scope,
           rollback_valid, kind="dependency_added", related_component_id=postgres,
           supersedes_event_id=remove_direct["id"] if remove_direct else None)
    restored = _verify(client, headers, remediation_id, orders)
    assert restored["verdict"] == "APPLICABLE"
    between_events = client.get(
        f"/api/v1/architecture/components/{orders}/state", headers=headers,
        params={"environment": scope[0], "region": scope[1],
                "valid_time": (migration_valid + timedelta(minutes=20)).isoformat()},
    )
    assert between_events.json()["attributes"]["database.connection_mode"] == "pgbouncer_transaction"
    current = client.get(f"/api/v1/architecture/components/{orders}/state",
                         headers=headers, params={"environment": scope[0], "region": scope[1]})
    assert current.json()["attributes"]["database.connection_mode"] == "direct_postgres"
    assert rollback_mode["supersedes_event_id"] == migration_mode["id"]
    _other_org, other_headers, _other_project = _auth_and_project(client)
    assert client.get("/api/v1/remediations/search", headers=other_headers, params={
        "project_id": project_id, "component_id": orders,
        "environment": scope[0], "region": scope[1], "q": "connection pool",
    }).status_code == 404
    tenant_probe = client.get(
        f"/api/v1/architecture/components/{orders}/events", headers=other_headers,
        params={"environment": scope[0], "region": scope[1]},
    )
    assert tenant_probe.status_code == 404
    assert client.get(f"/api/v1/verification/{before_migration['id']}",
                      headers=other_headers).status_code == 404
    assert client.get(f"/api/v1/investigations/{investigation['id']}",
                      headers=other_headers).status_code == 404


def test_verifier_abstains_for_missing_stale_conflicting_unverified_and_scope_mismatch(postgres_api):
    client, sessions = postgres_api
    org, headers, project_id = _auth_and_project(client)
    scope = ("production", "ap-south-1")
    now = datetime.now(UTC)
    component_id = _component(client, headers, project_id, "svc:policy-test", "policy-test")
    incidents = []
    for index in range(2):
        incident = client.post("/api/v1/incidents", headers=headers, json={
            "project_id": project_id, "title": f"Verifier source {index}",
        })
        incidents.append(incident.json()["id"])

    def setup_case(name, *, ttl=3600, environment="production"):
        remediation = _create_remediation(client, headers, project_id, title=name)
        _accepted_precondition(client, headers, remediation, component_id, incidents,
                               key=name, path=f"test.{name.replace('-', '_')}",
                               expected="expected", environment=environment,
                               ttl=ttl, origin="explicit")
        return remediation, f"test.{name.replace('-', '_')}"

    missing_remediation, _missing_path = setup_case("missing")
    assert _verify(client, headers, missing_remediation, component_id)["verdict"] == "REQUIRES_REVALIDATION"

    stale_remediation, stale_path = setup_case("stale", ttl=60)
    stale_evidence = _provider_evidence(
        sessions, organization_id=org["id"], component_id=component_id,
        payload={"attributes": {stale_path: "expected"}},
        observed_at=now - timedelta(hours=2), scope=scope,
        source_ref="fixture://verified-config/policy-test/stale",
    )
    _event(client, headers, project_id, component_id, stale_evidence, scope,
           now - timedelta(hours=2), path=stale_path, value="expected")
    stale_result = _verify(client, headers, stale_remediation, component_id)
    assert stale_result["verdict"] == "REQUIRES_REVALIDATION"
    assert stale_result["explanation"]["stale_evidence"], [
        (item["state"], item["reason"], item["evidence_refs"])
        for item in stale_result["explanation"]["evaluated_preconditions"]
    ]

    conflict_remediation, conflict_path = setup_case("conflict")
    for value in ("expected", "other"):
        evidence_id = _provider_evidence(
            sessions, organization_id=org["id"], component_id=component_id,
            payload={"attributes": {conflict_path: value}}, observed_at=now - timedelta(minutes=1),
            scope=scope, source_ref=f"fixture://verified-config/policy-test/conflict/{value}",
        )
        _event(client, headers, project_id, component_id, evidence_id, scope,
               now - timedelta(minutes=1), path=conflict_path, value=value)
    conflict_result = _verify(client, headers, conflict_remediation, component_id)
    assert conflict_result["verdict"] == "REQUIRES_REVALIDATION"
    conflict_rows = [item for item in conflict_result["explanation"]["evaluated_preconditions"]
                     if item["state"] == "conflict"]
    assert conflict_rows and all(item["evidence_refs"] for item in conflict_rows)

    unverified_remediation, unverified_path = setup_case("unverified")
    unverified_evidence = client.post("/api/v1/evidence", headers=headers, json={
        "component_id": component_id, "provider": "user-upload", "source_ref": "upload://config-1",
        "evidence_type": "configuration", "payload": {"attributes": {unverified_path: "expected"}},
        "observed_at": now.isoformat(), "environment": scope[0], "region": scope[1],
    })
    assert unverified_evidence.status_code == 201, unverified_evidence.text
    _event(client, headers, project_id, component_id, unverified_evidence.json()["id"],
           scope, now - timedelta(seconds=1), path=unverified_path, value="expected")
    unverified_result = _verify(client, headers, unverified_remediation, component_id)
    assert unverified_result["verdict"] == "REQUIRES_REVALIDATION"
    assert any(item["reason"] == "evidence_not_authoritative"
               for item in unverified_result["explanation"]["evaluated_preconditions"])

    scope_remediation, _ = setup_case("scope-mismatch")
    scope_result = _verify(client, headers, scope_remediation, component_id, environment="staging")
    assert scope_result["verdict"] == "REQUIRES_REVALIDATION"
    assert any(item["reason"] == "precondition_scope_mismatch"
               for item in scope_result["explanation"]["evaluated_preconditions"])

    operator_path = "test.predicate_value"
    operator_evidence = _provider_evidence(
        sessions, organization_id=org["id"], component_id=component_id,
        payload={"attributes": {operator_path: "mode-b"}}, observed_at=now - timedelta(minutes=1),
        scope=scope, source_ref="fixture://verified-config/policy-test/operators",
    )
    _event(client, headers, project_id, component_id, operator_evidence, scope,
           now - timedelta(seconds=30), path=operator_path, value="mode-b")
    removal_path = "test.removed_attribute"
    removal_evidence = _provider_evidence(
        sessions, organization_id=org["id"], component_id=component_id,
        payload={"removed_attributes": [removal_path]}, observed_at=now - timedelta(minutes=1),
        scope=scope, source_ref="fixture://verified-config/policy-test/removed",
    )
    _event(client, headers, project_id, component_id, removal_evidence, scope,
           now - timedelta(seconds=20), kind="attribute_removed", path=removal_path)
    for key, path, operator, expected in (
        ("not-equals", operator_path, "not_equals", "other"),
        ("in", operator_path, "in", ["mode-a", "mode-b"]),
        ("exists", operator_path, "exists", None),
        ("absent", removal_path, "absent", None),
    ):
        remediation = _create_remediation(client, headers, project_id, title=f"Predicate {key}")
        _accepted_precondition(client, headers, remediation, component_id, incidents,
                               key=key, path=path, expected=expected, operator=operator,
                               origin="explicit")
        operator_result = _verify(client, headers, remediation, component_id)
        assert operator_result["verdict"] == "APPLICABLE", operator_result["explanation"]

    temporal_remediation_response = client.post("/api/v1/remediations", headers=headers, json={
        "project_id": project_id, "title": "Not yet known historical remediation",
        "strategy": "Historical strategy", "root_cause_confidence": 0.9,
        "historical_success_rate": 0.8,
    })
    assert temporal_remediation_response.status_code == 201
    temporal_remediation = temporal_remediation_response.json()
    not_yet_known = _verify(
        client, headers, temporal_remediation["id"], component_id,
        known_at=datetime.fromisoformat(temporal_remediation["created_at"].replace("Z", "+00:00"))
        - timedelta(microseconds=1),
    )
    assert not_yet_known["verdict"] == "REQUIRES_REVALIDATION"
    assert not_yet_known["explanation"]["unknown_conditions"] == ["remediation"]
    assert not_yet_known["explanation"]["root_cause_confidence"] is None

    review_remediation = _create_remediation(client, headers, project_id, title="Future approval check")
    review_assumption = client.post(f"/api/v1/remediations/{review_remediation}/preconditions",
                                    headers=headers, json={
        "component_id": component_id, "environment": scope[0], "region": scope[1],
        "precondition_key": "future-review", "origin": "explicit", "predicate_target": "attribute",
        "attribute_path": "test.future_review", "operator": "equals", "expected": "ready",
        "freshness_ttl_seconds": 3600, "incident_ids": incidents,
    }).json()
    linked = client.post(f"/api/v1/assumptions/{review_assumption['id']}/lifecycle",
                         headers=headers, json={"to_status": "evidence_linked", "reason": "Sources attached"})
    assert linked.status_code == 200
    accepted = client.post(f"/api/v1/assumptions/{review_assumption['id']}/lifecycle",
                           headers=headers, json={"to_status": "accepted", "reason": "Human review"})
    assert accepted.status_code == 200
    lifecycle = client.get(f"/api/v1/assumptions/{review_assumption['id']}/lifecycle",
                           headers=headers).json()
    acceptance_time = datetime.fromisoformat(lifecycle[-1]["recorded_at"].replace("Z", "+00:00"))
    before_acceptance = _verify(client, headers, review_remediation, component_id,
                                known_at=acceptance_time - timedelta(microseconds=1))
    assert before_acceptance["verdict"] == "REQUIRES_REVALIDATION"
    assert before_acceptance["explanation"]["evaluated_preconditions"][0]["reason"] == "assumption_not_accepted"


def test_assumption_lifecycle_events_have_strictly_increasing_known_at_order(postgres_api):
    client, _sessions = postgres_api
    _org, headers, project_id = _auth_and_project(client)
    component_id = _component(client, headers, project_id, "svc:lifecycle-order", "lifecycle-order")
    incidents = [client.post("/api/v1/incidents", headers=headers, json={
        "project_id": project_id, "title": f"Lifecycle source {index}",
    }).json()["id"] for index in range(2)]
    remediation_id = _create_remediation(client, headers, project_id)
    created = client.post(f"/api/v1/remediations/{remediation_id}/preconditions", headers=headers, json={
        "component_id": component_id, "environment": "production", "region": "ap-south-1",
        "precondition_key": "pool.mode", "origin": "implicit", "predicate_target": "attribute",
        "attribute_path": "database.connection_mode", "operator": "equals", "expected": "direct",
        "freshness_ttl_seconds": 3600, "required": True, "incident_ids": incidents,
        "evidence_ids": [],
    })
    assert created.status_code == 201, created.text
    assumption_id = created.json()["id"]
    for status in ("evidence_linked", "corroborated", "accepted"):
        response = client.post(f"/api/v1/assumptions/{assumption_id}/lifecycle", headers=headers,
                               json={"to_status": status, "reason": "Lifecycle ordering regression test"})
        assert response.status_code == 200, response.text
    events = client.get(f"/api/v1/assumptions/{assumption_id}/lifecycle", headers=headers).json()
    timestamps = [datetime.fromisoformat(event["recorded_at"].replace("Z", "+00:00"))
                  for event in events]
    assert timestamps == sorted(timestamps)
    assert len(timestamps) == len(set(timestamps))


def test_read_only_project_user_cannot_approve_operational_assumption(postgres_api):
    client, sessions = postgres_api
    org, headers, project_id = _auth_and_project(client)
    component_id = _component(client, headers, project_id, "svc:approval-policy", "approval-policy")
    incident = client.post("/api/v1/incidents", headers=headers, json={
        "project_id": project_id, "title": "Approval policy source",
    }).json()
    remediation_id = _create_remediation(client, headers, project_id, "Approval policy remediation")
    assumption = client.post(f"/api/v1/remediations/{remediation_id}/preconditions", headers=headers, json={
        "component_id": component_id, "environment": "production", "region": "ap-south-1",
        "precondition_key": "admin-approved", "origin": "explicit", "predicate_target": "attribute",
        "attribute_path": "service.connection_mode", "operator": "equals", "expected": "pooled",
        "freshness_ttl_seconds": 3600, "incident_ids": [incident["id"]],
    }).json()
    from backend.models import ProjectMembership, User
    from backend.security import issue_token
    with sessions() as db:
        viewer = User(organization_id=UUID(org["id"]), email=f"viewer-{uuid4().hex[:8]}@example.com",
                      password_hash="unused", role="member")
        db.add(viewer)
        db.flush()
        db.add(ProjectMembership(organization_id=UUID(org["id"]), project_id=UUID(project_id),
                                 user_id=viewer.id, role="viewer"))
        token, _ = issue_token(viewer)
        db.commit()
    response = client.post(f"/api/v1/assumptions/{assumption['id']}/lifecycle",
        headers={"Authorization": f"Bearer {token}"},
        json={"to_status": "accepted", "reason": "Unapproved attempted transition"})
    assert response.status_code == 403
    history = client.get(f"/api/v1/assumptions/{assumption['id']}/lifecycle", headers=headers).json()
    assert [event["to_status"] for event in history] == ["candidate"]


def test_late_ingestion_and_same_incident_observations_do_not_leak_or_corroborate(postgres_api):
    client, sessions = postgres_api
    org, headers, project_id = _auth_and_project(client)
    scope = ("production", "ap-south-1")
    component_id = _component(client, headers, project_id, "svc:late-worker", "late-worker")
    incident = client.post("/api/v1/incidents", headers=headers, json={
        "project_id": project_id, "title": "Single source incident",
    }).json()["id"]
    remediation_id = _create_remediation(client, headers, project_id, title="Late-ingested fact")
    now = datetime.now(UTC)
    same_incident_evidence = [
        _provider_evidence(
            sessions, organization_id=org["id"], component_id=component_id,
            payload={"attributes": {"database.connection_mode": "direct_postgres"}},
            observed_at=now - timedelta(minutes=1), scope=scope,
            source_ref=f"fixture://same-incident-observation/{index}", incident_id=incident,
        )
        for index in range(2)
    ]
    assumption = client.post(f"/api/v1/remediations/{remediation_id}/preconditions",
                             headers=headers, json={
        "component_id": component_id, "environment": scope[0], "region": scope[1],
        "precondition_key": "late-config", "origin": "implicit", "predicate_target": "attribute",
        "attribute_path": "database.connection_mode", "operator": "equals",
        "expected": "direct_postgres", "freshness_ttl_seconds": 86400,
        "incident_ids": [], "evidence_ids": same_incident_evidence,
    }).json()
    linked = client.post(f"/api/v1/assumptions/{assumption['id']}/lifecycle", headers=headers,
                         json={"to_status": "evidence_linked", "reason": "Single incident source"})
    assert linked.status_code == 200
    duplicate_corroboration = client.post(
        f"/api/v1/assumptions/{assumption['id']}/lifecycle", headers=headers,
        json={"to_status": "corroborated", "reason": "Duplicate same source"},
    )
    assert duplicate_corroboration.status_code == 409

    fact_valid_time = now - timedelta(hours=5)
    evidence_id = _provider_evidence(
        sessions, organization_id=org["id"], component_id=component_id,
        payload={"attributes": {"database.connection_mode": "direct_postgres"}},
        observed_at=fact_valid_time, scope=scope,
        source_ref="fixture://verified-config/late-worker/delayed-arrival",
    )
    event = _event(client, headers, project_id, component_id, evidence_id, scope,
                   fact_valid_time, path="database.connection_mode", value="direct_postgres")
    recorded = datetime.fromisoformat(event["recorded_at"].replace("Z", "+00:00"))
    earlier_knowledge = client.get(
        f"/api/v1/architecture/components/{component_id}/state", headers=headers,
        params={"environment": scope[0], "region": scope[1],
                "valid_time": now.isoformat(),
                "known_at": (recorded - timedelta(seconds=1)).isoformat()},
    )
    assert earlier_knowledge.status_code == 200
    assert "database.connection_mode" not in earlier_knowledge.json()["attributes"]
    known_now = client.get(
        f"/api/v1/architecture/components/{component_id}/state", headers=headers,
        params={"environment": scope[0], "region": scope[1],
                "valid_time": now.isoformat(), "known_at": (recorded + timedelta(seconds=1)).isoformat()},
    )
    assert known_now.json()["attributes"]["database.connection_mode"] == "direct_postgres"

    with sessions() as db:
        current = state_at(db, organization_id=UUID(org["id"]), component_id=UUID(component_id),
                           scope=ArchitectureScope(*scope), valid_time=now,
                           known_at=recorded + timedelta(seconds=1))
        assert current.attributes["database.connection_mode"].event_id == UUID(event["id"])
        row = db.get(ArchitectureEvent, UUID(event["id"]))
        assert row is not None and row.valid_from < row.recorded_at
