"""Evidence ingestion primitives. Only normalized provider adapters can issue authority."""

import hashlib
import json
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.models import Component, EvidenceRecord, Incident


def _content_hash(payload: dict[str, Any]) -> str:
    content = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def record_provider_evidence(
    db: Session,
    *,
    organization_id: UUID,
    component_id: UUID,
    provider: str,
    source_ref: str,
    evidence_type: str,
    payload: dict[str, Any],
    observed_at: datetime,
    environment: str,
    region: str | None,
    verified_at: datetime | None = None,
    source_metadata: dict[str, Any] | None = None,
    confidence: float | None = None,
    incident_id: UUID | None = None,
) -> EvidenceRecord:
    """Create evidence that a configured provider adapter has verified.

    This function is deliberately not exposed as an API input. Callers must be provider
    adapters in trusted server code; LLM output must use record_untrusted_evidence.
    """
    if provider.strip().lower() in {"llm", "language-model", "model-generated"}:
        raise ValueError("LLM output cannot be recorded as authoritative provider evidence")
    component = db.scalar(select(Component).where(
        Component.id == component_id, Component.organization_id == organization_id
    ))
    if component is None:
        raise ValueError("Provider evidence component must belong to its organization")
    if incident_id and db.scalar(select(Incident.id).where(
        Incident.id == incident_id, Incident.organization_id == organization_id,
        Incident.project_id == component.project_id,
    )) is None:
        raise ValueError("Provider evidence incident must belong to its organization")
    verified = verified_at or db.scalar(select(func.clock_timestamp())) or datetime.now(timezone.utc)
    if verified.tzinfo is None or observed_at.tzinfo is None:
        raise ValueError("Evidence timestamps must be timezone-aware")
    if verified < observed_at:
        raise ValueError("Evidence cannot be verified before it was observed")
    record = EvidenceRecord(
        organization_id=organization_id,
        component_id=component_id,
        incident_id=incident_id,
        provider=provider,
        source_ref=source_ref,
        evidence_type=evidence_type,
        payload=payload,
        observed_at=observed_at,
        verified_at=verified,
        authority="authoritative",
        source_kind="provider",
        environment=environment,
        region=region,
        source_metadata=source_metadata or {},
        confidence=confidence,
        content_hash=_content_hash(payload),
    )
    db.add(record)
    db.flush()
    return record


def record_untrusted_evidence(
    db: Session,
    *,
    organization_id: UUID,
    component_id: UUID | None,
    provider: str,
    source_ref: str,
    evidence_type: str,
    payload: dict[str, Any],
    observed_at: datetime,
    authority: str = "unverified",
    environment: str | None = None,
    region: str | None = None,
    source_metadata: dict[str, Any] | None = None,
    incident_id: UUID | None = None,
) -> EvidenceRecord:
    if authority not in {"unverified", "synthetic"}:
        raise HTTPException(status_code=422, detail="Client-submitted evidence cannot claim authority")
    if incident_id:
        incident = db.scalar(select(Incident).where(
            Incident.id == incident_id, Incident.organization_id == organization_id
        ))
        if incident is None:
            raise HTTPException(status_code=404, detail="Incident not found")
        if component_id:
            component = db.scalar(select(Component).where(
                Component.id == component_id, Component.organization_id == organization_id
            ))
            if component is None:
                raise HTTPException(status_code=404, detail="Component not found")
            if component.project_id != incident.project_id:
                raise HTTPException(status_code=422, detail="Evidence incident and service must share a project")
    record = EvidenceRecord(
        organization_id=organization_id,
        incident_id=incident_id,
        component_id=component_id,
        provider=provider,
        source_ref=source_ref,
        evidence_type=evidence_type,
        payload=payload,
        observed_at=observed_at,
        authority=authority,
        source_kind="synthetic" if authority == "synthetic" else "human",
        environment=environment,
        region=region,
        source_metadata=source_metadata or {},
        content_hash=_content_hash(payload),
    )
    db.add(record)
    db.flush()
    return record
