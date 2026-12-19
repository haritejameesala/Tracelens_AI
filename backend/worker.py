"""PostgreSQL-backed worker for durable LangGraph investigation jobs.

Run as a separate Railway process with ``python -m backend.worker``. PostgreSQL
row locks allow multiple worker replicas without Redis or duplicate job claims.
"""

from __future__ import annotations

import logging
import signal
import time
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.database import SessionLocal
from backend.models import InvestigationJob, InvestigationRun, User
from backend.services.investigation import run_investigation

logger = logging.getLogger("tracelens.worker")
MAX_ATTEMPTS = 3
STALE_AFTER = timedelta(minutes=10)
POLL_SECONDS = 2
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
    db.commit()
    return job_id


def process_job(job_id: UUID, *, session_factory=SessionLocal) -> None:
    with session_factory() as db:
        job = db.scalar(select(InvestigationJob).where(InvestigationJob.id == job_id).with_for_update())
        if job is None or job.status != "running":
            return
        actor = db.get(User, job.actor_user_id) if job.actor_user_id else None
        if actor is None:
            job.status = "failed"
            job.error = "Investigation requester is no longer available"
            job.updated_at = datetime.now(timezone.utc)
            db.commit()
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
        except Exception as exc:
            db.rollback()
            job = db.scalar(select(InvestigationJob).where(InvestigationJob.id == job_id).with_for_update())
            if job is None:
                return
            # Do not expose provider response bodies, prompts, or secrets in the API.
            job.error = f"Investigation failed ({type(exc).__name__})"
            job.status = "queued" if job.attempts < MAX_ATTEMPTS else "failed"
            job.updated_at = datetime.now(timezone.utc)
            logger.exception("Investigation job failed", extra={
                "job_id": str(job.id), "organization_id": str(job.organization_id),
                "attempt": job.attempts,
            })
            db.commit()


def run_worker(*, session_factory=SessionLocal, poll_seconds: float = POLL_SECONDS) -> None:
    while not _stopping:
        try:
            with session_factory() as db:
                job_id = _claim_one(db)
            if job_id is None:
                time.sleep(poll_seconds)
            else:
                process_job(job_id, session_factory=session_factory)
        except Exception:
            logger.exception("Investigation queue poll failed")
            time.sleep(max(poll_seconds, 1))


def _stop(_signum: int, _frame: object) -> None:
    global _stopping
    _stopping = True


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    run_worker()
