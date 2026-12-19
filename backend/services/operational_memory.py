"""Build verified, typed operational memories from durable PostgreSQL records."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from backend.models import (
    AssumptionSource,
    Component,
    EvidenceRecord,
    Incident,
    IncidentOutcome,
    OperationalAssumption,
    VerificationResult,
)
from backend.services.architecture import REMOVED, ArchitectureScope, current_state


def architecture_snapshot(db: Session, organization_id: UUID, component: Component) -> tuple[Any, dict[str, Any]]:
    """Reconstruct a modeled architecture snapshot and its event provenance."""
    state = current_state(
        db, organization_id=organization_id, component_id=component.id,
        scope=ArchitectureScope(environment=component.environment, region=component.region),
    )
    attributes = {
        key: "<removed>" if assertion.value is REMOVED else assertion.value
        for key, assertion in sorted(state.attributes.items())
    }
    dependencies = sorted(str(component_id) for component_id in state.dependencies)
    snapshot = {
        "component_id": str(component.id), "external_id": component.external_id,
        "kind": component.kind, "environment": component.environment,
        "region": component.region, "attributes": attributes,
        "dependencies": dependencies,
        "identity": state.identity.value if state.identity else None,
        "conflicts": {key: sorted(str(event_id) for event_id in event_ids)
                      for key, event_ids in sorted(state.conflicts.items())},
    }
    return state, snapshot


def fingerprint_architecture(snapshot: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(
        snapshot, sort_keys=True, separators=(",", ":"), default=str,
    ).encode()).hexdigest()


def build_confirmed_memory(db: Session, outcome: IncidentOutcome) -> dict[str, Any]:
    """Capture only persisted outcome, evidence, architecture and accepted assumptions.

    Narrative text and model output are never used to create accepted assumptions.
    """
    component = db.scalar(select(Component).where(
        Component.id == outcome.component_id,
        Component.organization_id == outcome.organization_id,
        Component.project_id == outcome.project_id,
    ))
    incident = db.scalar(select(Incident).where(
        Incident.id == outcome.incident_id,
        Incident.organization_id == outcome.organization_id,
        Incident.project_id == outcome.project_id,
    ))
    if component is None or incident is None:
        raise ValueError("Confirmed outcome scope could not be reconstructed")

    scoped_component_ids = select(Component.id).where(
        Component.organization_id == outcome.organization_id,
        Component.project_id == outcome.project_id,
    )
    evidence = list(db.scalars(select(EvidenceRecord).where(
        EvidenceRecord.organization_id == outcome.organization_id,
        EvidenceRecord.incident_id == outcome.incident_id,
        or_(EvidenceRecord.component_id.is_(None),
            EvidenceRecord.component_id.in_(scoped_component_ids)),
    ).order_by(EvidenceRecord.observed_at, EvidenceRecord.id).limit(500)))
    evidence_ids = {row.id for row in evidence}

    accepted_assumptions = list(db.scalars(select(OperationalAssumption).where(
        OperationalAssumption.organization_id == outcome.organization_id,
        OperationalAssumption.project_id == outcome.project_id,
        OperationalAssumption.component_id == outcome.component_id,
        OperationalAssumption.environment == component.environment,
        OperationalAssumption.lifecycle_status == "accepted",
        exists_assumption_source(outcome, evidence_ids),
    ).order_by(OperationalAssumption.created_at, OperationalAssumption.id)))
    assumptions = []
    for assumption in accepted_assumptions:
        sources = list(db.scalars(select(AssumptionSource).where(
            AssumptionSource.assumption_id == assumption.id,
            AssumptionSource.organization_id == outcome.organization_id,
        )))
        assumptions.append({
            "assumption_id": str(assumption.id),
            "precondition_key": assumption.precondition_key,
            "origin": assumption.origin,
            "lifecycle_status": assumption.lifecycle_status,
            "predicate_target": assumption.predicate_target,
            "attribute_path": assumption.attribute_path,
            "related_component_id": str(assumption.related_component_id) if assumption.related_component_id else None,
            "operator": assumption.operator,
            "expected": assumption.expected,
            "required": assumption.required,
            "source_refs": [source.source_ref for source in sources],
            "source_evidence_ids": [str(source.evidence_id) for source in sources if source.evidence_id],
            "source_incident_ids": [str(source.incident_id) for source in sources if source.incident_id],
        })

    state, architecture_snapshot_data = architecture_snapshot(db, outcome.organization_id, component)
    fingerprint = fingerprint_architecture(architecture_snapshot_data)

    latest_verification = db.scalar(select(VerificationResult).where(
        VerificationResult.organization_id == outcome.organization_id,
        VerificationResult.incident_id == outcome.incident_id,
        VerificationResult.component_id == outcome.component_id,
        VerificationResult.environment == component.environment,
    ).order_by(VerificationResult.evaluated_at.desc()).limit(1))
    now = datetime.now(timezone.utc).isoformat()
    confirmed_at = outcome.confirmed_at.isoformat()
    return {
        "memory_id": str(outcome.id),
        "organization_id": str(outcome.organization_id),
        "project_id": str(outcome.project_id),
        "component_id": str(outcome.component_id),
        "environment": component.environment,
        "incident_id": str(outcome.incident_id),
        "outcome_id": str(outcome.id),
        "record_type": "confirmed_incident_experience",
        "title": incident.title,
        "root_cause": outcome.root_cause,
        "symptoms": [incident.description] if incident.description else [],
        "evidence_ids": [str(row.id) for row in evidence],
        "architecture_fingerprint": fingerprint,
        "architecture_version": "architecture-fingerprint/v1",
        "architecture_snapshot": architecture_snapshot_data,
        "assumptions": assumptions,
        "remediation": outcome.remediation,
        "verification_method": "deterministic_arbiter" if latest_verification else None,
        "verification": ({"verdict": latest_verification.verdict,
                          "verification_id": str(latest_verification.id),
                          "evidence_refs": latest_verification.explanation.get("evidence_refs", [])}
                         if latest_verification else None),
        "outcome": outcome.outcome,
        "lessons": outcome.lessons,
        "confidence": None,
        "confirmed_at": confirmed_at,
        "created_at": confirmed_at,
        "updated_at": now,
        "memory_version": outcome.memory_version,
        "source": "postgresql_incident_outcome",
        "provenance": {
            "outcome_id": str(outcome.id), "incident_id": str(outcome.incident_id),
            "confirmed_by": str(outcome.confirmed_by) if outcome.confirmed_by else None,
            "evidence_ids": [str(row.id) for row in evidence],
            "architecture_event_ids": [str(event_id) for event_id in state.event_ids],
            "assumption_ids": [item["assumption_id"] for item in assumptions],
        },
    }


def exists_assumption_source(outcome: IncidentOutcome, evidence_ids: set[UUID]):
    source_match = select(AssumptionSource.id).where(
        AssumptionSource.organization_id == outcome.organization_id,
        AssumptionSource.assumption_id == OperationalAssumption.id,
        or_(AssumptionSource.incident_id == outcome.incident_id,
            AssumptionSource.evidence_id.in_(evidence_ids) if evidence_ids else False),
    ).exists()
    return source_match
