"""Strict OTLP normalization and project-credential-scoped evidence persistence."""
from __future__ import annotations

import copy
import hashlib
import json
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models import Component, EvidenceRecord, OTLPIngestCredential
from backend.services.evidence import record_provider_evidence, record_untrusted_evidence

_METRIC_TYPES = ("gauge", "sum", "histogram", "exponentialHistogram", "summary")
_METRIC_TYPE_ALIASES = {
    "exponential_histogram": "exponentialHistogram",
}
_MAX_FUTURE_SKEW = timedelta(minutes=5)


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


def _time(value: Any, *, now: datetime | None = None) -> datetime:
    """Parse positive OTLP Unix nanoseconds; never invent an observation time."""
    if isinstance(value, bool) or value is None:
        raise ValueError("OTLP observation timestamp is required")
    if isinstance(value, int):
        nanoseconds = value
    elif isinstance(value, str) and value.isascii() and value.isdigit():
        nanoseconds = int(value)
    else:
        raise ValueError("invalid OTLP Unix nanosecond timestamp")
    if nanoseconds <= 0:
        raise ValueError("OTLP Unix nanosecond timestamp must be positive")
    try:
        timestamp = datetime.fromtimestamp(nanoseconds / 1_000_000_000, timezone.utc)
    except (OverflowError, OSError, ValueError) as exc:
        raise ValueError("invalid OTLP Unix nanosecond timestamp") from exc
    upper_bound = (now or datetime.now(timezone.utc)) + _MAX_FUTURE_SKEW
    if timestamp > upper_bound:
        raise ValueError("OTLP observation timestamp is unreasonably far in the future")
    return timestamp


def _record_timestamps(record: dict[str, Any], signal: str) -> list[tuple[datetime, dict[str, Any]]]:
    if signal == "traces":
        return [(_time(record.get("startTimeUnixNano", record.get("start_time_unix_nano"))), record)]
    if signal == "logs":
        event_time = record.get("timeUnixNano", record.get("time_unix_nano"))
        if event_time in (None, 0, "0"):
            event_time = record.get("observedTimeUnixNano", record.get("observed_time_unix_nano"))
        return [(_time(event_time), record)]

    for canonical_type in _METRIC_TYPES:
        alias = next((key for key, value in _METRIC_TYPE_ALIASES.items()
                      if value == canonical_type), canonical_type)
        metric_type = canonical_type if canonical_type in record else alias
        metric_data = record.get(metric_type)
        if not isinstance(metric_data, dict):
            continue
        points = metric_data.get("dataPoints", metric_data.get("data_points"))
        if points is None:
            continue
        if not isinstance(points, list) or not points:
            raise ValueError("OTLP metric data must contain at least one data point")
        normalized: list[tuple[datetime, dict[str, Any]]] = []
        for point in points:
            if not isinstance(point, dict):
                raise TypeError("OTLP metric data point must be an object")
            point_time = point.get("timeUnixNano", point.get("time_unix_nano"))
            if point_time in (None, 0, "0"):
                point_time = point.get("startTimeUnixNano", point.get("start_time_unix_nano"))
            timestamp = _time(point_time)
            point_record = copy.deepcopy(record)
            points_key = "dataPoints" if "dataPoints" in point_record[metric_type] else "data_points"
            point_record[metric_type][points_key] = [point]
            normalized.append((timestamp, point_record))
        return normalized

    # Reject metric records without a supported data-point structure/timestamp.
    raise ValueError("OTLP metric must contain timestamped gauge, sum, histogram, exponentialHistogram, or summary data")


def normalize_otlp(payload: dict[str, Any], signal: str, *, organization_id: UUID,
                   project_id: UUID) -> list[dict[str, Any]]:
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
        resource_block = batch.get("resource", {})
        if not isinstance(resource_block, dict):
            raise TypeError("resource must be an object")
        resource = _attrs(resource_block.get("attributes", []))
        service = resource.get("service.name")
        org = resource.get("tracelens.organization.id")
        project = resource.get("tracelens.project.id")
        if not isinstance(service, str) or not service.strip():
            raise ValueError("resource attributes require service.name")
        if org is not None and str(org) != str(organization_id):
            raise ValueError("tracelens.organization.id does not match authenticated credential")
        if project is not None and str(project) != str(project_id):
            raise ValueError("tracelens.project.id does not match authenticated credential")
        scopes = batch.get(scope_key, [])
        if not isinstance(scopes, list):
            raise TypeError(f"{scope_key} must be an array")
        for scope_entry in scopes:
            if not isinstance(scope_entry, dict):
                raise TypeError("OTLP scope entry must be an object")
            scope = scope_entry.get("scope", scope_entry.get("instrumentationLibrary", {}))
            records = scope_entry.get(record_key, [])
            if not isinstance(records, list):
                raise TypeError(f"{record_key} must be an array")
            for record in records:
                if not isinstance(record, dict):
                    raise TypeError("OTLP record must be an object")
                attributes = _attrs(record.get("attributes", []))
                metric_type = next((kind for kind in _METRIC_TYPES if kind in record), "unknown")
                for timestamp, observed_record in _record_timestamps(record, signal):
                    item = {"signal": signal, "organization_id": organization_id,
                            "project_id": project_id, "service_name": service,
                            "resource": resource, "scope": scope, "timestamp": timestamp,
                            "attributes": attributes, "data": observed_record}
                    if signal == "traces":
                        item.update(trace_id=record.get("traceId"), span_id=record.get("spanId"))
                    elif signal == "logs":
                        item.update(severity_number=record.get("severityNumber"),
                                    severity_text=record.get("severityText"))
                    else:
                        item.update(metric_name=record.get("name"), metric_type=metric_type)
                    output.append(item)
    return output


def _client_marks_synthetic(record: dict[str, Any]) -> bool:
    def marked(value: Any) -> bool:
        return value is True or (isinstance(value, str) and value.lower() == "true")

    return any(marked(attrs.get(key)) for attrs in (record["resource"], record["attributes"])
               for key in ("tracelens.synthetic", "synthetic"))


def persist_otlp(db: Session, payload: dict[str, Any], signal: str, *,
                 credential: OTLPIngestCredential) -> int:
    records = normalize_otlp(payload, signal, organization_id=credential.organization_id,
                             project_id=credential.project_id)
    added = 0
    for record in records:
        org_id, project_id = record["organization_id"], record["project_id"]
        component = db.scalar(select(Component).where(
            Component.organization_id == org_id, Component.project_id == project_id,
            Component.external_id == record["service_name"],
        ))
        if component is None:
            raise LookupError("OTLP service is not registered in the authenticated project")
        emitted_environment = record["resource"].get("deployment.environment.name")
        if emitted_environment is not None and str(emitted_environment) != component.environment:
            raise ValueError("deployment.environment.name does not match registered service environment")
        emitted_region = record["resource"].get("cloud.region")
        if emitted_region is not None and str(emitted_region) != component.region:
            raise ValueError("cloud.region does not match registered service region")
        serialized = json.dumps(record["data"], sort_keys=True, separators=(",", ":"), default=str)
        source_ref = hashlib.sha256(
            f"{signal}:{record['service_name']}:{serialized}".encode(),
        ).hexdigest()
        existing = db.scalar(select(EvidenceRecord.id).where(
            EvidenceRecord.organization_id == org_id, EvidenceRecord.component_id == component.id,
            EvidenceRecord.provider == "otlp", EvidenceRecord.source_ref == source_ref,
        ))
        if existing is not None:
            continue
        observed_payload = {
            key: value.isoformat() if isinstance(value, datetime)
            else str(value) if isinstance(value, UUID) else value
            for key, value in record.items()
        }
        client_synthetic = _client_marks_synthetic(record)
        credential_synthetic = credential.trust_classification == "synthetic_lab"
        approved_production = (
            credential.trust_classification == "production"
            and credential.trust_reviewed_at is not None
            and credential.trust_reviewed_by is not None
        )
        metadata = {"protocol": "otlp-http", "signal": signal,
                    "credential_classification": credential.trust_classification,
                    "credential_id": str(credential.id),
                    "credential_reviewed_at": (credential.trust_reviewed_at.isoformat()
                                                if credential.trust_reviewed_at else None),
                    "credential_reviewed_by": (str(credential.trust_reviewed_by)
                                                if credential.trust_reviewed_by else None),
                    "provider_connected": approved_production and not client_synthetic,
                    "trust_note": "Only an explicitly reviewed project credential can create authoritative evidence."}
        if credential_synthetic or client_synthetic:
            metadata["classification"] = (
                "synthetic_lab_otlp" if credential_synthetic else "synthetic_otlp"
            )
            record_untrusted_evidence(
                db, organization_id=org_id, component_id=component.id, provider="otlp",
                source_ref=source_ref, evidence_type=f"telemetry.{signal}", payload=observed_payload,
                observed_at=record["timestamp"], authority="synthetic",
                environment=component.environment, region=component.region, source_metadata=metadata,
            )
        elif approved_production:
            metadata["classification"] = "production_classified_otlp"
            record_provider_evidence(
                db, organization_id=org_id, component_id=component.id, provider="otlp",
                source_ref=source_ref, evidence_type=f"telemetry.{signal}", payload=observed_payload,
                observed_at=record["timestamp"], environment=component.environment,
                region=component.region, source_metadata=metadata,
            )
        else:
            metadata["classification"] = "pending_review_otlp"
            record_untrusted_evidence(
                db, organization_id=org_id, component_id=component.id, provider="otlp",
                source_ref=source_ref, evidence_type=f"telemetry.{signal}", payload=observed_payload,
                observed_at=record["timestamp"], authority="unverified",
                environment=component.environment, region=component.region, source_metadata=metadata,
            )
        added += 1
    db.commit()
    return added
