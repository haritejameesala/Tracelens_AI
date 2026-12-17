"""OTLP/HTTP JSON decoding and persistence into TraceLens evidence."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models import Component, EvidenceRecord


def _value(value: dict[str, Any]) -> Any:
    for key in ("stringValue", "boolValue", "intValue", "doubleValue", "bytesValue",
                "arrayValue", "kvlistValue"):
        if key in value:
            return value[key]
    return value


def _attrs(items: list[dict[str, Any]]) -> dict[str, Any]:
    if not isinstance(items, list):
        raise TypeError("attributes must be an array")
    return {item["key"]: _value(item.get("value", {})) for item in items
            if isinstance(item, dict) and isinstance(item.get("key"), str)}


def _time(value: Any) -> datetime:
    if value is None:
        return datetime.now(timezone.utc)
    try:
        return datetime.fromtimestamp(int(value) / 1_000_000_000, timezone.utc)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("invalid OTLP Unix nanosecond timestamp") from exc


def normalize_otlp(payload: dict[str, Any], signal: str) -> list[dict[str, Any]]:
    roots = {"traces": ("resourceSpans", "scopeSpans", "spans"),
             "metrics": ("resourceMetrics", "scopeMetrics", "metrics"),
             "logs": ("resourceLogs", "scopeLogs", "logRecords")}
    if signal not in roots:
        raise ValueError("unsupported OTLP signal")
    root, scope_key, record_key = roots[signal]
    batches = payload.get(root)
    if not isinstance(batches, list):
        raise TypeError(f"{root} must be an array")
    output = []
    for batch in batches:
        if not isinstance(batch, dict):
            raise TypeError("resource batch must be an object")
        resource = _attrs(batch.get("resource", {}).get("attributes", []))
        service = resource.get("service.name")
        org = resource.get("tracelens.organization.id")
        if not service or not org:
            raise ValueError("resource attributes require service.name and tracelens.organization.id")
        try:
            organization_id = UUID(str(org))
        except ValueError as exc:
            raise ValueError("tracelens.organization.id must be a UUID") from exc
        scopes = batch.get(scope_key, [])
        if not isinstance(scopes, list):
            raise TypeError(f"{scope_key} must be an array")
        for scope_entry in scopes:
            scope = scope_entry.get("scope", scope_entry.get("instrumentationLibrary", {}))
            records = scope_entry.get(record_key, [])
            for record in records:
                timestamp = _time(record.get("startTimeUnixNano") or record.get("timeUnixNano") or record.get("timestamp"))
                item = {"signal": signal, "organization_id": organization_id,
                        "service_name": str(service), "resource": resource,
                        "scope": scope, "timestamp": timestamp,
                        "attributes": _attrs(record.get("attributes", [])), "data": record}
                if signal == "traces":
                    item.update(trace_id=record.get("traceId"), span_id=record.get("spanId"))
                elif signal == "logs":
                    item.update(severity_number=record.get("severityNumber"),
                                severity_text=record.get("severityText"))
                else:
                    item.update(metric_name=record.get("name"), metric_type=next(
                        (key for key in record if key.endswith("Data")), "unknown"))
                output.append(item)
    return output


def persist_otlp(db: Session, payload: dict[str, Any], signal: str) -> int:
    records = normalize_otlp(payload, signal)
    added = 0
    for record in records:
        org_id = record["organization_id"]
        component = db.scalar(select(Component).where(
            Component.organization_id == org_id,
            Component.external_id == record["service_name"],
        ))
        if component is None:
            raise LookupError("OTLP service is not registered in the organization")
        serialized = json.dumps(record["data"], sort_keys=True, separators=(",", ":"), default=str)
        source_ref = hashlib.sha256(f"{signal}:{record['service_name']}:{serialized}".encode()).hexdigest()
        existing = db.scalar(select(EvidenceRecord.id).where(
            EvidenceRecord.organization_id == org_id,
            EvidenceRecord.component_id == component.id,
            EvidenceRecord.provider == "otlp",
            EvidenceRecord.source_ref == source_ref,
        ))
        if existing:
            continue
        evidence = EvidenceRecord(
            organization_id=org_id, component_id=component.id, provider="otlp",
            source_ref=source_ref, evidence_type=f"telemetry.{signal}",
            payload={key: (str(value) if isinstance(value, UUID) else
                           value.isoformat() if isinstance(value, datetime) else value)
                     for key, value in record.items()},
            observed_at=record["timestamp"], authority="authoritative", source_kind="provider",
            verified_at=datetime.now(timezone.utc), environment=component.environment,
            region=component.region, source_metadata={"protocol": "otlp-http-json", "signal": signal},
            content_hash=source_ref,
        )
        db.add(evidence)
        added += 1
    db.commit()
    return added
