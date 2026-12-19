"""Deterministic conflict detection over confirmed, project-scoped memories."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.models import Component, IncidentOutcome, MemoryConflict
from backend.services.operational_memory import architecture_snapshot, fingerprint_architecture

MAX_CRITIC_OUTCOMES = 1000


def evaluate_project_memory_conflicts(db: Session, organization_id: UUID,
                                      project_id: UUID) -> list[dict]:
    """Return conflict candidates only for the authorized project's confirmed records.

    Narrative similarity is deliberately not inferred: differing confirmed root causes or
    remediations for an identical component/environment/fingerprint are review candidates.
    Findings never mutate outcomes or affect Arbiter decisions.
    """
    outcomes = list(db.scalars(select(IncidentOutcome).where(
        IncidentOutcome.organization_id == organization_id,
        IncidentOutcome.project_id == project_id,
    ).order_by(IncidentOutcome.confirmed_at.desc(), IncidentOutcome.id).limit(MAX_CRITIC_OUTCOMES)))
    groups: dict[tuple[str, str, str], list[IncidentOutcome]] = {}
    for outcome in outcomes:
        memory = outcome.structured_memory or {}
        fingerprint = memory.get("architecture_fingerprint")
        environment = memory.get("environment")
        if fingerprint and environment:
            groups.setdefault((str(outcome.component_id), str(environment), fingerprint), []).append(outcome)

    candidates: list[dict] = []
    for (component_id, environment, fingerprint), records in groups.items():
        if len(records) < 2:
            continue
        variants = {(row.root_cause.strip().casefold(), row.remediation.strip().casefold()) for row in records}
        if len(variants) < 2:
            continue
        ids = sorted(str(row.id) for row in records)
        conflict_type = "root_cause_and_remediation_divergence"
        variants = [{
            "outcome_id": str(row.id),
            "root_cause": row.root_cause,
            "remediation": row.remediation,
            "outcome": row.outcome,
            "evidence_ids": (row.structured_memory or {}).get("evidence_ids", []),
        } for row in records]
        conflict_fingerprint = hashlib.sha256(json.dumps(
            [component_id, environment, fingerprint,
             [(item["outcome_id"], item["root_cause"].strip().casefold(),
               item["remediation"].strip().casefold()) for item in variants]],
            separators=(",", ":"),
        ).encode()).hexdigest()
        candidates.append({
            "fingerprint": conflict_fingerprint,
            "conflict_type": conflict_type,
            "memory_ids": ids,
            "finding": {
                "component_id": component_id,
                "environment": environment,
                "architecture_fingerprint": fingerprint,
                "outcome_variants": variants,
                "explanation": "Confirmed outcomes for the same component, environment, and architecture fingerprint disagree.",
                "confidence": None,
                "confidence_semantics": "deterministic_rule_match; not a probability",
                "human_review_required": True,
                "recommended_resolution": "Review the incident evidence and append a documented correction if needed.",
                "scan": {"examined_outcomes": len(outcomes), "limit": MAX_CRITIC_OUTCOMES,
                         "bounded": len(outcomes) == MAX_CRITIC_OUTCOMES},
            },
        })
    # Deterministic lexical candidates complement, but do not replace, model-based
    # semantic review. They are explicitly advisory and never mutate a memory.
    by_scope: dict[tuple[str, str], list[IncidentOutcome]] = {}
    now = datetime.now(timezone.utc)
    for row in outcomes:
        memory = row.structured_memory or {}
        by_scope.setdefault((str(row.component_id), str(memory.get("environment", "unknown"))), []).append(row)
        confirmed_at = row.confirmed_at
        if confirmed_at and confirmed_at.tzinfo is None:
            confirmed_at = confirmed_at.replace(tzinfo=timezone.utc)
        if confirmed_at and confirmed_at < now - timedelta(days=365):
            candidates.append({
                "fingerprint": hashlib.sha256(f"stale:{row.id}:{row.memory_version}".encode()).hexdigest(),
                "conflict_type": "stale_memory_review",
                "memory_ids": [str(row.id)],
                "finding": {"outcome_id": str(row.id), "confirmed_at": confirmed_at.isoformat(),
                            "age_days": (now - confirmed_at).days,
                            "explanation": "This confirmed memory is older than the one-year review threshold; age alone does not make it incorrect.",
                            "confidence": None, "confidence_semantics": "age_threshold; not a probability",
                            "human_review_required": True,
                            "recommended_resolution": "Re-check current evidence and architecture before relying on this memory."},
            })
    for (component_id, environment), records in by_scope.items():
        for index, left in enumerate(records):
            left_words = set(re.findall(r"[a-z0-9]+", left.root_cause.casefold()))
            if not left_words:
                continue
            for right in records[index + 1:]:
                right_words = set(re.findall(r"[a-z0-9]+", right.root_cause.casefold()))
                overlap = len(left_words & right_words) / max(1, len(left_words | right_words))
                if overlap < 0.72:
                    continue
                ids = sorted([str(left.id), str(right.id)])
                left_memory, right_memory = left.structured_memory or {}, right.structured_memory or {}
                contradictory_remediation = left.remediation.strip().casefold() != right.remediation.strip().casefold()
                candidates.append({
                    "fingerprint": hashlib.sha256(json.dumps(["similar_memory_candidate", ids], separators=(",", ":")).encode()).hexdigest(),
                    "conflict_type": "similar_memory_candidate", "memory_ids": ids,
                    "finding": {"component_id": component_id, "environment": environment,
                                "candidate_similarity": overlap,
                                "similarity_method": "lexical_jaccard_candidate; not an embedding score",
                                "contradictory_remediation": contradictory_remediation,
                                "outcome_variants": [{"outcome_id": str(row.id), "root_cause": row.root_cause,
                                                      "remediation": row.remediation, "outcome": row.outcome}
                                                     for row in (left, right)],
                                "evidence_ids": sorted(set(left_memory.get("evidence_ids", []))
                                                        | set(right_memory.get("evidence_ids", []))),
                                "provenance_explanation": "Candidate pairs use persisted confirmed outcome narratives and evidence references within one project/component/environment.",
                                "explanation": ("Lexically similar confirmed causes also have different remediation recommendations; "
                                                "both similarity and applicability require human review." if contradictory_remediation
                                                else "Lexically similar confirmed causes may be duplicate memories; confirm against source evidence."),
                                "confidence": None, "confidence_semantics": "lexical_jaccard_candidate; not a probability",
                                "human_review_required": True,
                                "review_status": "open_advisory_candidate",
                                "recommended_resolution": "Review linked evidence; select an authoritative record only if supported, otherwise retain both."},
                })
                left_assumptions = left_memory.get("assumptions", [])
                right_assumptions = right_memory.get("assumptions", [])
                if not isinstance(left_assumptions, list) or not isinstance(right_assumptions, list):
                    continue
                for left_assumption in left_assumptions:
                    if not isinstance(left_assumption, dict):
                        continue
                    for right_assumption in right_assumptions:
                        if not isinstance(right_assumption, dict):
                            continue
                        if left_assumption.get("precondition_key") != right_assumption.get("precondition_key"):
                            continue
                        if json.dumps(left_assumption.get("expected"), sort_keys=True) == json.dumps(
                                right_assumption.get("expected"), sort_keys=True):
                            continue
                        assumption_ids = sorted([str(left.id), str(right.id)])
                        key = str(left_assumption.get("precondition_key"))
                        candidates.append({
                            "fingerprint": hashlib.sha256(json.dumps(
                                ["conflicting_assumptions", assumption_ids, key], separators=(",", ":"),
                            ).encode()).hexdigest(),
                            "conflict_type": "conflicting_assumptions", "memory_ids": assumption_ids,
                            "finding": {"precondition_key": key,
                                        "assumption_variants": [left_assumption, right_assumption],
                                        "evidence_ids": sorted(set(left_assumption.get("source_evidence_ids", []))
                                                                | set(right_assumption.get("source_evidence_ids", []))),
                                        "provenance_explanation": "Different persisted accepted assumptions share a key; compare their source evidence before use.",
                                        "explanation": "Confirmed outcomes reference conflicting accepted assumptions for the same precondition key.",
                                        "confidence": None,
                                        "confidence_semantics": "deterministic_assumption_key_conflict; not a probability",
                                        "human_review_required": True, "review_status": "open_advisory_candidate",
                                        "recommended_resolution": "Review assumption lifecycle and source evidence; do not automatically replace either assumption."},
                        })
    current_snapshots: dict[str, tuple[dict, list[str]]] = {}
    for outcome in outcomes:
        memory = outcome.structured_memory or {}
        historical_fingerprint = memory.get("architecture_fingerprint")
        historical_snapshot = memory.get("architecture_snapshot")
        if not historical_fingerprint or not isinstance(historical_snapshot, dict):
            continue
        component_key = str(outcome.component_id)
        if component_key not in current_snapshots:
            component = db.scalar(select(Component).where(
                Component.id == outcome.component_id,
                Component.organization_id == organization_id,
                Component.project_id == project_id,
            ))
            if component is None:
                continue
            state, snapshot = architecture_snapshot(db, organization_id, component)
            current_snapshots[component_key] = (
                snapshot, [str(event_id) for event_id in state.event_ids],
            )
        current_snapshot, current_event_ids = current_snapshots[component_key]
        current_fingerprint = fingerprint_architecture(current_snapshot)
        if historical_fingerprint == current_fingerprint:
            continue
        changed_fields = sorted(
            key for key in set(historical_snapshot) | set(current_snapshot)
            if historical_snapshot.get(key) != current_snapshot.get(key)
        )
        outcome_id = str(outcome.id)
        conflict_fingerprint = hashlib.sha256(json.dumps(
            ["architecture_changed", outcome_id, historical_fingerprint, current_fingerprint],
            separators=(",", ":"),
        ).encode()).hexdigest()
        candidates.append({
            "fingerprint": conflict_fingerprint,
            "conflict_type": "architecture_changed_since_memory",
            "memory_ids": [outcome_id],
            "finding": {
                "component_id": component_key,
                "environment": memory.get("environment"),
                "historical_architecture_fingerprint": historical_fingerprint,
                "current_architecture_fingerprint": current_fingerprint,
                "changed_fields": changed_fields,
                "evidence_ids": memory.get("evidence_ids", []),
                "architecture_event_ids": current_event_ids,
                "explanation": "The current modeled architecture fingerprint differs from the confirmed outcome snapshot.",
                "confidence": None,
                "confidence_semantics": "deterministic_fingerprint_difference; not a probability",
                "human_review_required": True,
                "recommended_resolution": "Re-evaluate historical assumptions against current authoritative evidence.",
                "scan": {"examined_outcomes": len(outcomes), "limit": MAX_CRITIC_OUTCOMES,
                         "bounded": len(outcomes) == MAX_CRITIC_OUTCOMES},
            },
        })
    return candidates


def detect_memory_conflicts(db: Session, organization_id: UUID, project_id: UUID) -> list[MemoryConflict]:
    """Persist conflict candidates for the project; findings remain advisory."""
    created: list[MemoryConflict] = []
    for candidate in evaluate_project_memory_conflicts(db, organization_id, project_id):
        existing = db.scalar(select(MemoryConflict).where(
            MemoryConflict.organization_id == organization_id,
            MemoryConflict.project_id == project_id,
            MemoryConflict.fingerprint == candidate["fingerprint"],
        ).with_for_update())
        if existing:
            created.append(existing)
            continue
        conflict = MemoryConflict(
            organization_id=organization_id,
            project_id=project_id,
            fingerprint=candidate["fingerprint"],
            conflict_type=candidate["conflict_type"],
            memory_ids=candidate["memory_ids"],
            finding=candidate["finding"],
        )
        db.add(conflict)
        created.append(conflict)
    try:
        db.commit()
    except IntegrityError:
        # Another worker may have persisted the same deterministic fingerprint.
        db.rollback()
        fingerprints = [item["fingerprint"] for item in evaluate_project_memory_conflicts(
            db, organization_id, project_id,
        )]
        if not fingerprints:
            raise
        created = list(db.scalars(select(MemoryConflict).where(
            MemoryConflict.organization_id == organization_id,
            MemoryConflict.project_id == project_id,
            MemoryConflict.fingerprint.in_(fingerprints),
        )))
    for conflict in created:
        db.refresh(conflict)
    return created
