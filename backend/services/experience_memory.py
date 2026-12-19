"""Hindsight Cloud adapter. The database remains the durable local outbox."""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID, uuid4

import httpx
from sqlalchemy import func, literal_column, select
from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.models import Component, IncidentOutcome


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


def _bank_id(organization_id: UUID, project_id: UUID | None = None) -> str:
    # Project banks isolate experiences across projects in one organization.
    return f"org-{organization_id}-project-{project_id}" if project_id else f"org-{organization_id}"


def retain_outcome(organization_id: UUID, text: str, document_id: UUID | str | None = None,
                   project_id: UUID | None = None, metadata: dict[str, Any] | None = None) -> str | None:
    base, headers = _base_and_headers()
    bank_id = _bank_id(organization_id, project_id)
    stable_document_id = str(document_id or uuid4())
    encoded_metadata = ({str(key): json.dumps(value, separators=(",", ":"), sort_keys=True)
                         for key, value in metadata.items()} if metadata is not None else None)
    with httpx.Client(timeout=8.0) as client:
        _ensure_bank(client, base, headers, bank_id)
        response = client.post(
            f"{base}/v1/default/banks/{bank_id}/memories", headers=headers,
            # Hindsight upserts by document_id, so an API retry never creates a
            # second experience for the same engineer-confirmed outcome.
            json={"async": False, "items": [{
                "content": text,
                "document_id": stable_document_id,
                "update_mode": "replace",
                **({"metadata": encoded_metadata} if encoded_metadata is not None else {}),
            }]},
        )
        response.raise_for_status()
        payload: Any = response.json()
    if not isinstance(payload, dict) or payload.get("success") is not True:
        raise ValueError("Hindsight retention response did not confirm success")
    if payload.get("items_count") != 1 or payload.get("bank_id") != bank_id or payload.get("async") is not False:
        raise ValueError("Hindsight retention response did not match the synchronous request")
    # The documented synchronous response contains no memory ID. TraceLens's
    # stable document ID is the provider's update key and its durable identity.
    return stable_document_id


def recall_experiences(organization_id: UUID, query: str, limit: int = 10,
                       project_id: UUID | None = None, component_id: UUID | None = None,
                       environment: str | None = None) -> list[dict[str, Any]]:
    base, headers = _base_and_headers()
    bank_id = _bank_id(organization_id, project_id)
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
    normalized = []
    for item in results:
        if not isinstance(item, dict):
            continue
        raw_metadata = item.get("metadata")
        metadata: dict[str, Any] = {}
        if isinstance(raw_metadata, dict):
            for key, value in raw_metadata.items():
                if isinstance(value, str):
                    try:
                        metadata[str(key)] = json.loads(value)
                    except ValueError:
                        metadata[str(key)] = value
                else:
                    metadata[str(key)] = value
        raw_text = str(item.get("text", item.get("content", "")))
        # TraceLens stores a structured JSON experience in the memory content as
        # well as provider metadata. Older memories may have no provider metadata;
        # recover the embedded provenance, but never infer missing scope.
        try:
            embedded = json.loads(raw_text)
        except (TypeError, ValueError):
            embedded = {}
        if isinstance(embedded, dict):
            for key in ("organization_id", "project_id", "incident_id", "component_id",
                        "environment", "confirmed_at", "outcome_id", "record_type"):
                if key not in metadata and embedded.get(key) is not None:
                    metadata[key] = embedded[key]
        checks = (("organization_id", organization_id), ("project_id", project_id),
                  ("component_id", component_id), ("environment", environment))
        # The bank identifier is server-derived from the authenticated tenant and
        # project. Explicit contradictory metadata is never allowed to escape
        # that boundary, even when the provider search returns it.
        if any(expected is not None and metadata.get(key) is not None
               and str(metadata[key]) != str(expected)
               for key, expected in checks):
            continue
        # The project bank is derived from the authenticated organization and
        # project IDs; additionally require project metadata where requested so
        # malformed/legacy provider records cannot be presented as verified.
        scope_verified = all(
            expected is None or (key == "organization_id" or
                                 (metadata.get(key) is not None and
                                  str(metadata[key]) == str(expected)))
            for key, expected in checks
        )
        normalized.append({"id": str(item.get("id", "")),
                           "document_id": str(item.get("document_id", "")) or None,
                           "incident_id": str(metadata.get("incident_id", "")) or None,
                           "project_id": str(metadata.get("project_id", "")) or None,
                           "component_id": str(metadata.get("component_id", "")) or None,
                           "environment": str(metadata.get("environment", "")) or None,
                           "text": raw_text[:2000],
                           "source": "hindsight_cloud", "relevance": item.get("score"),
                           "historical_at": metadata.get("confirmed_at"),
                           "scope_verified": scope_verified,
                           "provenance": metadata})
        if len(normalized) >= limit:
            break
    return normalized


def recall_local_experiences(db: Session, organization_id: UUID, query: str, limit: int = 10,
                             project_id: UUID | None = None, component_id: UUID | None = None,
                             environment: str | None = None) -> list[dict[str, Any]]:
    """Search engineer-confirmed outcomes from PostgreSQL when Hindsight is unavailable."""
    text = (IncidentOutcome.root_cause + literal_column("' '") + IncidentOutcome.remediation
            + literal_column("' '") + IncidentOutcome.outcome + literal_column("' '")
            + IncidentOutcome.lessons)
    vector = func.to_tsvector(literal_column("'english'::regconfig"), text)
    terms = func.websearch_to_tsquery("english", query.strip())
    stmt = select(IncidentOutcome.id, IncidentOutcome.incident_id, IncidentOutcome.project_id,
                                  IncidentOutcome.component_id, IncidentOutcome.confirmed_at,
                                  IncidentOutcome.root_cause,
                                  IncidentOutcome.remediation, IncidentOutcome.outcome,
                                  IncidentOutcome.lessons, IncidentOutcome.structured_memory).join(
        Component, Component.id == IncidentOutcome.component_id).where(
        IncidentOutcome.organization_id == organization_id,
        vector.op("@@")(terms),
    )
    if project_id is not None:
        stmt = stmt.where(IncidentOutcome.project_id == project_id)
    if component_id is not None:
        stmt = stmt.where(IncidentOutcome.component_id == component_id)
    if environment is not None:
        stmt = stmt.where(IncidentOutcome.structured_memory["environment"].astext == environment)
    rows = list(db.execute(stmt.order_by(func.ts_rank(vector, terms).desc(),
                                          IncidentOutcome.confirmed_at.desc()).limit(limit)))
    return [{"id": str(row.id), "incident_id": str(row.incident_id),
             "project_id": str(row.project_id), "component_id": str(row.component_id),
             "environment": (row.structured_memory or {}).get("environment"),
             "historical_at": row.confirmed_at.isoformat(),
             "source": "postgresql_fallback", "relevance": None,
             "scope_verified": bool((row.structured_memory or {}).get("environment")),
             "provenance": {"outcome_id": str(row.id), "incident_id": str(row.incident_id)}, "text": (
        f"Confirmed incident outcome. Root cause: {row.root_cause}. Remediation: {row.remediation}. "
        f"Outcome: {row.outcome}. Lessons: {row.lessons}")} for row in rows]
