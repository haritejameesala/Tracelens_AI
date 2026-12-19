"""PostgreSQL-backed worker for durable LangGraph investigation jobs.

Run as a separate Railway process with ``python -m backend.worker``. PostgreSQL
row locks allow multiple worker replicas without Redis or duplicate job claims.
"""

from __future__ import annotations

import logging
import signal
import sys
import time
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.database import SessionLocal
from backend.models import IncidentOutcome, InvestigationJob, InvestigationRun, User
from backend.services.investigation import run_investigation
from backend.services.memory_retention import retain_confirmed_outcome

logger = logging.getLogger("tracelens.worker")
MAX_ATTEMPTS = 3
STALE_AFTER = timedelta(minutes=10)
POLL_SECONDS = 2
HEARTBEAT_SECONDS = 60
MEMORY_STALE_AFTER = timedelta(minutes=10)
_stopping = False


def _recover_stale_jobs(db: Session, now: datetime) -> None:
    stale = list(db.scalars(select(InvestigationJob).where(
        InvestigationJob.status == "running",
        InvestigationJob.updated_at < now - STALE_AFTER,
    ).with_for_update(skip_locked=True).limit(100)))
    for job in stale:
        if job.attempts < MAX_ATTEMPTS:
            job.status = "queued"
            job.error = "Worker lease expired; safely returned to queue"
        else:
            job.status = "failed"
            job.error = "Worker lease expired after maximum attempts"
        job.updated_at = now
    if stale:
        db.commit()
        logger.warning(
            "Recovered stale investigation jobs",
            extra={"recovered_jobs": len(stale)},
        )


def _claim_one(db: Session) -> UUID | None:
    now = datetime.now(timezone.utc)
    _recover_stale_jobs(db, now)
    job = db.scalar(select(InvestigationJob).where(
        InvestigationJob.status == "queued", InvestigationJob.attempts < MAX_ATTEMPTS,
    ).order_by(InvestigationJob.created_at, InvestigationJob.id)
      .with_for_update(skip_locked=True).limit(1))
    if job is None:
        db.rollback()
        return None
    job.status = "running"
    job.attempts += 1
    job.error = None
    job.updated_at = now
    job_id = job.id
    attempt = job.attempts
    db.commit()
    logger.info(
        "Claimed investigation job",
        extra={"job_id": str(job_id), "attempt": attempt},
    )
    return job_id


def _process_one_memory_retry(*, session_factory=SessionLocal) -> bool:
    """Retry one due outcome using PostgreSQL row locks as the durable outbox lease."""
    now = datetime.now(timezone.utc)
    with session_factory() as db:
        stale = list(db.scalars(select(IncidentOutcome).where(
            IncidentOutcome.memory_status == "processing",
            (IncidentOutcome.memory_processing_started_at.is_(None)
             | (IncidentOutcome.memory_processing_started_at < now - MEMORY_STALE_AFTER)),
        ).with_for_update(skip_locked=True).limit(20)))
        for record in stale:
            record.memory_status = "failed"
            record.memory_processing_started_at = None
            record.memory_next_attempt_at = now
            record.memory_error = "worker_lease_expired"
            record.memory_updated_at = now
        if stale:
            db.commit()
        record = db.scalar(select(IncidentOutcome).where(
            IncidentOutcome.memory_status.in_(("pending", "failed", "not_configured")),
            (IncidentOutcome.memory_next_attempt_at.is_(None)
             | (IncidentOutcome.memory_next_attempt_at <= now)),
        ).order_by(IncidentOutcome.memory_next_attempt_at.nullsfirst(),
                   IncidentOutcome.confirmed_at, IncidentOutcome.id)
         .with_for_update(skip_locked=True).limit(1))
        if record is None:
            db.rollback()
            return False
        retain_confirmed_outcome(db, record)
        return True


def process_job(job_id: UUID, *, session_factory=SessionLocal) -> None:
    started = time.monotonic()
    with session_factory() as db:
        job = db.scalar(select(InvestigationJob).where(InvestigationJob.id == job_id).with_for_update())
        if job is None or job.status != "running":
            logger.warning(
                "Skipped investigation job that is missing or no longer running",
                extra={"job_id": str(job_id)},
            )
            return
        actor = db.get(User, job.actor_user_id) if job.actor_user_id else None
        if actor is None:
            job.status = "failed"
            job.error = "Investigation requester is no longer available"
            job.updated_at = datetime.now(timezone.utc)
            db.commit()
            logger.error(
                "Investigation job permanently failed: requester unavailable",
                extra={"job_id": str(job_id), "attempt": job.attempts},
            )
            return
        request: dict[str, Any] = job.request
        try:
            report = run_investigation(
                db=db, organization_id=job.organization_id, actor=actor,
                incident_id=job.incident_id, component_id=job.component_id,
                environment=request["environment"], region=request.get("region"),
                query=request.get("query", ""),
            )
            run = InvestigationRun(
                organization_id=job.organization_id, project_id=job.project_id,
                incident_id=job.incident_id, component_id=job.component_id,
                actor_user_id=actor.id, status="completed", report=report,
            )
            db.add(run)
            db.flush()
            job.investigation_id = run.id
            job.status = "completed"
            job.error = None
            job.updated_at = datetime.now(timezone.utc)
            db.commit()
            logger.info(
                "Investigation job completed",
                extra={
                    "job_id": str(job_id),
                    "investigation_id": str(run.id),
                    "attempt": job.attempts,
                    "duration_ms": round((time.monotonic() - started) * 1000),
                },
            )
        except Exception as exc:
            db.rollback()
            job = db.scalar(select(InvestigationJob).where(InvestigationJob.id == job_id).with_for_update())
            if job is None:
                logger.exception(
                    "Investigation job disappeared after processing error",
                    extra={"job_id": str(job_id)},
                )
                return
            # Do not expose provider response bodies, prompts, or secrets in the API.
            job.error = f"Investigation failed ({type(exc).__name__})"
            job.status = "queued" if job.attempts < MAX_ATTEMPTS else "failed"
            job.updated_at = datetime.now(timezone.utc)
            logger.exception(
                "Investigation job failed",
                extra={
                    "job_id": str(job.id),
                    "organization_id": str(job.organization_id),
                    "attempt": job.attempts,
                    "will_retry": job.status == "queued",
                    "duration_ms": round((time.monotonic() - started) * 1000),
                },
            )
            db.commit()


def run_worker(*, session_factory=SessionLocal, poll_seconds: float = POLL_SECONDS) -> None:
    """Poll the durable queue and process jobs until SIGTERM/SIGINT."""
    started = time.monotonic()
    last_heartbeat = started
    logger.info(
        "TraceLens investigation worker starting",
        extra={"poll_seconds": poll_seconds, "max_attempts": MAX_ATTEMPTS},
    )
    try:
        # Fail fast on bad DB configuration/connectivity instead of silently
        # retrying forever without telling the operator the worker is alive.
        with session_factory() as db:
            db.execute(select(1))
        logger.info("Worker database connectivity verified")
    except Exception:
        logger.exception("Worker startup database connectivity check failed")
        raise

    logger.info("Worker entered PostgreSQL investigation queue polling loop")
    while not _stopping:
        try:
            did_retry_memory = _process_one_memory_retry(session_factory=session_factory)
            with session_factory() as db:
                job_id = _claim_one(db)
            if did_retry_memory:
                last_heartbeat = time.monotonic()
            if job_id is None:
                now = time.monotonic()
                if now - last_heartbeat >= HEARTBEAT_SECONDS:
                    logger.info(
                        "Worker heartbeat: polling; no queued jobs",
                        extra={"uptime_seconds": round(now - started)},
                    )
                    last_heartbeat = now
                time.sleep(poll_seconds)
            else:
                process_job(job_id, session_factory=session_factory)
                last_heartbeat = time.monotonic()
        except Exception:
            logger.exception("Investigation queue poll failed")
            time.sleep(max(poll_seconds, 1))
    logger.info(
        "TraceLens investigation worker stopped",
        extra={"uptime_seconds": round(time.monotonic() - started)},
    )


def _stop(_signum: int, _frame: object) -> None:
    global _stopping
    _stopping = True


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        stream=sys.stdout,
    )
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    run_worker()
