"""Durable incident-outcome retention lifecycle shared by API and worker."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from backend import config
from backend.models import IncidentOutcome
from backend.services.experience_memory import retain_outcome as _retain_outcome
from backend.services.operational_memory import build_confirmed_memory

logger = logging.getLogger(__name__)
MAX_BACKOFF = timedelta(hours=6)
UNCONFIGURED_RETRY = timedelta(hours=1)


def _next_retry(attempt: int, now: datetime) -> datetime:
    seconds = min(30 * (2 ** max(0, attempt - 1)), int(MAX_BACKOFF.total_seconds()))
    return now + timedelta(seconds=seconds)


def retain_confirmed_outcome(db: Session, record: IncidentOutcome, *, retain_fn=_retain_outcome) -> IncidentOutcome:
    """Commit a processing lease before network I/O and persist its result afterward."""
    now = datetime.now(timezone.utc)
    record.memory_status = "processing"
    record.memory_attempt_count += 1
    record.memory_attempted_at = now
    record.memory_processing_started_at = now
    record.memory_next_attempt_at = None
    record.memory_updated_at = now
    record.memory_error = None
    if not record.structured_memory:
        try:
            record.structured_memory = build_confirmed_memory(db, record)
        except (ValueError, KeyError, TypeError) as exc:
            record.memory_status = "failed"
            record.memory_next_attempt_at = _next_retry(record.memory_attempt_count, now)
            record.memory_processing_started_at = None
            record.memory_error = type(exc).__name__
            db.commit()
            db.refresh(record)
            return record
    db.commit()
    db.refresh(record)

    settings = config.get_settings()
    if not settings.hindsight_api_key:
        record.memory_status = "not_configured"
        record.memory_next_attempt_at = now + UNCONFIGURED_RETRY
        record.memory_processing_started_at = None
        record.memory_error = None
        record.memory_updated_at = datetime.now(timezone.utc)
        db.commit()
        return record

    structured = record.structured_memory
    content = (
        f"Confirmed incident experience: {structured.get('title', 'Incident')}. "
        f"Root cause: {record.root_cause}. Remediation: {record.remediation}. "
        f"Outcome: {record.outcome}. Lessons: {record.lessons or 'Not recorded.'}"
    )
    try:
        memory_id = retain_fn(
            record.organization_id, content, document_id=record.id,
            project_id=record.project_id, metadata=structured,
        )
        record.memory_id = memory_id
        record.memory_status = "retained"
        record.memory_error = None
        record.memory_next_attempt_at = None
    except Exception as exc:  # noqa: BLE001 - provider failures must always re-enter retry state.
        attempt = record.memory_attempt_count
        delay = _next_retry(attempt, now)
        record.memory_status = "failed"
        record.memory_next_attempt_at = delay
        # Keep provider response bodies and exception messages out of the DB/API.
        record.memory_error = type(exc).__name__
        logger.warning(
            "Operational memory retention failed",
            extra={"outcome_id": str(record.id), "attempt": attempt,
                   "error_type": type(exc).__name__, "retry_at": delay.isoformat()},
        )
    record.memory_processing_started_at = None
    record.memory_updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(record)
    return record
