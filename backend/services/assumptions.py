"""Creation and auditable lifecycle transitions for typed remediation assumptions."""

from datetime import timedelta
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.models import (
    AssumptionLifecycleEvent,
    AssumptionSource,
    Component,
    EvidenceRecord,
    Incident,
    OperationalAssumption,
    Project,
    Remediation,
    User,
)


def create_remediation(
    db: Session, *, organization_id: UUID, project_id: UUID, title: str,
    strategy: str, root_cause_confidence: float | None,
    historical_success_rate: float | None,
) -> Remediation:
    project = db.scalar(select(Project).where(
        Project.id == project_id, Project.organization_id == organization_id
    ))
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    remediation = Remediation(
        organization_id=organization_id, project_id=project_id, title=title, strategy=strategy,
        root_cause_confidence=root_cause_confidence,
        historical_success_rate=historical_success_rate,
    )
    db.add(remediation)
    db.flush()
    return remediation


def create_assumption(
    db: Session, *, organization_id: UUID, actor: User, remediation_id: UUID,
    component_id: UUID, environment: str, region: str | None, precondition_key: str,
    origin: str, predicate_target: str, attribute_path: str | None,
    related_component_id: UUID | None, operator: str, expected: object,
    freshness_ttl_seconds: int, required: bool, evidence_ids: list[UUID],
    incident_ids: list[UUID],
) -> OperationalAssumption:
    remediation = db.scalar(select(Remediation).where(
        Remediation.id == remediation_id, Remediation.organization_id == organization_id
    ))
    component = db.scalar(select(Component).where(
        Component.id == component_id, Component.organization_id == organization_id
    ))
    if remediation is None or component is None or remediation.project_id != component.project_id:
        raise HTTPException(status_code=404, detail="Remediation or component not found")
    if related_component_id:
        related = db.scalar(select(Component.id).where(
            Component.id == related_component_id,
            Component.organization_id == organization_id,
            Component.project_id == remediation.project_id,
        ))
        if related is None:
            raise HTTPException(status_code=404, detail="Related component not found")
    assumption = OperationalAssumption(
        organization_id=organization_id, project_id=remediation.project_id,
        remediation_id=remediation_id, component_id=component_id,
        environment=environment, region=region, precondition_key=precondition_key,
        origin=origin, lifecycle_status="candidate", predicate_target=predicate_target,
        attribute_path=attribute_path, related_component_id=related_component_id,
        operator=operator, expected=expected, freshness_ttl_seconds=freshness_ttl_seconds,
        required=required,
    )
    db.add(assumption)
    db.flush()
    for incident_id in set(incident_ids):
        incident = db.scalar(select(Incident.id).where(
            Incident.id == incident_id, Incident.organization_id == organization_id,
            Incident.project_id == remediation.project_id,
        ))
        if incident is None:
            raise HTTPException(status_code=404, detail="Source incident not found")
        db.add(AssumptionSource(
            organization_id=organization_id, assumption_id=assumption.id,
            incident_id=incident_id, source_ref=f"incident:{incident_id}",
        ))
    for evidence_id in set(evidence_ids):
        evidence = db.scalar(select(EvidenceRecord).where(
            EvidenceRecord.id == evidence_id, EvidenceRecord.organization_id == organization_id
        ))
        if evidence is None:
            raise HTTPException(status_code=404, detail="Source evidence not found")
        if evidence.component_id not in (None, component_id):
            raise HTTPException(status_code=422, detail="Source evidence belongs to another component")
        if evidence.environment not in (None, environment) or evidence.region not in (None, region):
            raise HTTPException(status_code=422, detail="Source evidence scope differs from the precondition")
        db.add(AssumptionSource(
            organization_id=organization_id, assumption_id=assumption.id,
            evidence_id=evidence_id, source_ref=evidence.source_ref,
        ))
    if not evidence_ids and not incident_ids:
        raise HTTPException(status_code=422, detail="Every assumption requires at least one provenance source")
    db.add(AssumptionLifecycleEvent(
        organization_id=organization_id, assumption_id=assumption.id,
        from_status=None, to_status="candidate", actor_user_id=actor.id,
        reason="Assumption created with provenance",
    ))
    db.flush()
    return assumption


def transition_assumption(
    db: Session, *, organization_id: UUID, assumption_id: UUID, actor: User,
    to_status: str, reason: str,
) -> OperationalAssumption:
    assumption = db.scalar(select(OperationalAssumption).where(
        OperationalAssumption.id == assumption_id,
        OperationalAssumption.organization_id == organization_id,
    ).with_for_update())
    if assumption is None:
        raise HTTPException(status_code=404, detail="Assumption not found")
    if actor.role != "admin":
        raise HTTPException(status_code=403, detail="Organization admin review is required")
    current = assumption.lifecycle_status
    allowed = {
        "candidate": {"evidence_linked", "rejected"},
        "evidence_linked": {"corroborated", "accepted", "rejected"},
        "corroborated": {"accepted", "rejected"},
        "accepted": set(),
        "rejected": set(),
    }
    if to_status not in allowed.get(current, set()):
        raise HTTPException(status_code=409, detail=f"Invalid lifecycle transition: {current} -> {to_status}")
    sources = list(db.scalars(select(AssumptionSource).where(
        AssumptionSource.assumption_id == assumption.id,
        AssumptionSource.organization_id == organization_id,
    )))
    if to_status == "evidence_linked" and not sources:
        raise HTTPException(status_code=409, detail="Evidence or incident provenance is required")
    if to_status == "corroborated":
        incident_ids = {source.incident_id for source in sources if source.incident_id}
        for source in sources:
            if source.evidence_id:
                evidence = db.get(EvidenceRecord, source.evidence_id)
                if evidence and evidence.incident_id:
                    incident_ids.add(evidence.incident_id)
        if len(incident_ids) < 2:
            raise HTTPException(status_code=409, detail="Corroboration requires two distinct source incidents")
    if to_status == "accepted" and assumption.origin == "implicit" and current != "corroborated":
        raise HTTPException(status_code=409, detail="Implicit assumptions must be corroborated before acceptance")
    last_recorded_at = db.scalar(select(func.max(AssumptionLifecycleEvent.recorded_at)).where(
        AssumptionLifecycleEvent.assumption_id == assumption.id,
        AssumptionLifecycleEvent.organization_id == organization_id,
    ))
    recorded_at = db.scalar(select(func.clock_timestamp()))
    if last_recorded_at is not None and recorded_at <= last_recorded_at:
        recorded_at = last_recorded_at + timedelta(microseconds=1)
    assumption.lifecycle_status = to_status
    db.add(AssumptionLifecycleEvent(
        organization_id=organization_id, assumption_id=assumption.id,
        from_status=current, to_status=to_status, actor_user_id=actor.id, reason=reason,
        recorded_at=recorded_at,
    ))
    db.flush()
    return assumption
