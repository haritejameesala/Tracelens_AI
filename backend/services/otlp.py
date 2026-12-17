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


def _record_time(record: dict[str, Any], signal: str) -> datetime:
    value = record.get("startTimeUnixNano") or record.get("timeUnixNano") or record.get("timestamp")
    if value is None and signal == "metrics":
        for metric_data in record.values():
            if not isinstance(metric_data, dict) or "dataPoints" not in metric_data:
                continue
            points = metric_data.get("dataPoints", [])
            if points:
                value = points[0].get("timeUnixNano") or points[0].get("startTimeUnixNano")
                break
    return _time(value)


def normalize_otlp(payload: dict[str, Any], signal: str, *, organization_id: UUID | None = None,
                   project_id: UUID | None = None) -> list[dict[str, Any]]:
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
        project = resource.get("tracelens.project.id")
        if not service:
            raise ValueError("resource attributes require service.name")
        if organization_id is None:
            raise ValueError("authenticated project scope is required")
        if org is not None and str(org) != str(organization_id):
            raise ValueError("tracelens.organization.id does not match authenticated credential")
        if project_id is not None and project is not None and str(project) != str(project_id):
            raise ValueError("tracelens.project.id does not match authenticated credential")
        scopes = batch.get(scope_key, [])
        if not isinstance(scopes, list):
            raise TypeError(f"{scope_key} must be an array")
        for scope_entry in scopes:
            scope = scope_entry.get("scope", scope_entry.get("instrumentationLibrary", {}))
            records = scope_entry.get(record_key, [])
            for record in records:
                timestamp = _record_time(record, signal)
                item = {"signal": signal, "organization_id": organization_id, "project_id": project_id,
                        "service_name": str(service), "resource": resource, "scope": scope,
                        "timestamp": timestamp, "attributes": _attrs(record.get("attributes", [])),
                        "data": record}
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


def persist_otlp(db: Session, payload: dict[str, Any], signal: str, *,
                 organization_id: UUID, project_id: UUID) -> int:
    records = normalize_otlp(payload, signal, organization_id=organization_id, project_id=project_id)
    added = 0
    for record in records:
        org_id = record["organization_id"]
        component = db.scalar(select(Component).where(
            Component.organization_id == org_id,
            Component.project_id == project_id,
            Component.external_id == record["service_name"],
        ))
        if component is None:
            raise LookupError("OTLP service is not registered in the organization")
        emitted_environment = record["resource"].get("deployment.environment.name")
        if emitted_environment and str(emitted_environment) != component.environment:
            raise ValueError("deployment.environment.name does not match registered service environment")
        emitted_region = record["resource"].get("cloud.region")
        if component.region and emitted_region and str(emitted_region) != component.region:
            raise ValueError("cloud.region does not match registered service region")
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
            region=str(emitted_region) if emitted_region else component.region,
            source_metadata={"protocol": "otlp-http-json", "signal": signal},
            content_hash=source_ref,
        )
        db.add(evidence)
        added += 1
    db.commit()
    return added
