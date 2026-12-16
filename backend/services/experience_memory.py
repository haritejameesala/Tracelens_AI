"""Hindsight Cloud adapter. The database remains the durable local outbox."""

from __future__ import annotations

from typing import Any
from uuid import UUID

import httpx
from sqlalchemy import func, literal_column, select
from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.models import IncidentOutcome


def _base_and_headers() -> tuple[str, dict[str, str]]:
    settings = get_settings()
    if not settings.hindsight_api_key:
        raise RuntimeError("Hindsight is not configured")
    return settings.hindsight_base_url.rstrip("/"), {
        "Authorization": f"Bearer {settings.hindsight_api_key.get_secret_value()}",
        "Content-Type": "application/json",
    }


def _ensure_bank(client: httpx.Client, base: str, headers: dict[str, str], bank_id: str) -> None:
    response = client.put(
        f"{base}/v1/default/banks/{bank_id}", headers=headers,
        json={"name": "TraceLens incident experience", "mission": (
            "Remember confirmed SRE incident causes, remediations, outcomes, and operational lessons. "
            "Treat memories as advisory historical context; deterministic verification is authoritative."
        )},
    )
    response.raise_for_status()


def retain_outcome(organization_id: UUID, text: str, document_id: UUID | str | None = None) -> str | None:
    base, headers = _base_and_headers()
    bank_id = f"org-{organization_id}"
    with httpx.Client(timeout=8.0) as client:
        _ensure_bank(client, base, headers, bank_id)
        response = client.post(
            f"{base}/v1/default/banks/{bank_id}/memories", headers=headers,
            # Hindsight upserts by document_id, so an API retry never creates a
            # second experience for the same engineer-confirmed outcome.
            json={"items": [{"content": text, **({"document_id": str(document_id)} if document_id else {})}]},
        )
        response.raise_for_status()
        payload: Any = response.json()
    if isinstance(payload, dict):
        items = payload.get("items", payload.get("memories", []))
        if isinstance(items, list) and items and isinstance(items[0], dict):
            return str(items[0].get("id") or "") or None
        return str(payload.get("id") or "") or None
    return None


def recall_experiences(organization_id: UUID, query: str, limit: int = 10) -> list[dict[str, str]]:
    base, headers = _base_and_headers()
    bank_id = f"org-{organization_id}"
    with httpx.Client(timeout=5.0) as client:
        _ensure_bank(client, base, headers, bank_id)
        response = client.post(
            f"{base}/v1/default/banks/{bank_id}/memories/recall", headers=headers,
            json={"query": query, "max_tokens": 1800},
        )
        response.raise_for_status()
        payload: Any = response.json()
    results = payload.get("results", payload.get("memories", [])) if isinstance(payload, dict) else []
    if not isinstance(results, list):
        return []
    return [{"id": str(item.get("id", "")), "text": str(item.get("text", item.get("content", "")))[:2000]}
            for item in results[:limit] if isinstance(item, dict)]


def recall_local_experiences(db: Session, organization_id: UUID, query: str, limit: int = 10) -> list[dict[str, str]]:
    """Search engineer-confirmed outcomes from PostgreSQL when Hindsight is unavailable."""
    text = (IncidentOutcome.root_cause + literal_column("' '") + IncidentOutcome.remediation
            + literal_column("' '") + IncidentOutcome.outcome + literal_column("' '")
            + IncidentOutcome.lessons)
    vector = func.to_tsvector(literal_column("'english'::regconfig"), text)
    terms = func.websearch_to_tsquery("english", query.strip())
    rows = list(db.execute(select(IncidentOutcome.id, IncidentOutcome.root_cause,
                                  IncidentOutcome.remediation, IncidentOutcome.outcome,
                                  IncidentOutcome.lessons).where(
        IncidentOutcome.organization_id == organization_id,
        vector.op("@@")(terms),
    ).order_by(func.ts_rank(vector, terms).desc(), IncidentOutcome.confirmed_at.desc()).limit(limit)))
    return [{"id": str(row.id), "text": (
        f"Confirmed incident outcome. Root cause: {row.root_cause}. Remediation: {row.remediation}. "
        f"Outcome: {row.outcome}. Lessons: {row.lessons}")} for row in rows]
