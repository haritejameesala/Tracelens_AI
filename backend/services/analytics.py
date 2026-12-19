"""Bounded project-scoped analytics over persisted OTLP evidence and incidents."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from math import ceil, isfinite
from typing import Any
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from backend.models import Alert, Component, EvidenceRecord, Incident

MAX_WINDOW = 7 * 24 * 60 * 60
MAX_EVIDENCE_ROWS = 5000
MAX_COMPONENTS = 500
MAX_INCIDENTS = 200
ALLOWED_AUTHORITIES = {"production": "authoritative", "synthetic": "synthetic",
                       "unverified": "unverified", "corroborated": "corroborated"}


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if isfinite(number) else None


def _span_duration_ms(data: dict[str, Any]) -> float | None:
    direct = _number(data.get("durationMs", data.get("duration_ms")))
    if direct is not None and direct >= 0:
        return direct
    start, end = _number(data.get("startTimeUnixNano")), _number(data.get("endTimeUnixNano"))
    if start is not None and end is not None and end >= start:
        return (end - start) / 1_000_000
    return None


def _span_is_error(data: dict[str, Any]) -> bool:
    status = data.get("status")
    if not isinstance(status, dict):
        return False
    code = status.get("code")
    return code in (2, "2", "ERROR", "STATUS_CODE_ERROR")


def _metric_value(data: dict[str, Any]) -> tuple[str | None, float | None]:
    name = data.get("name") if isinstance(data.get("name"), str) else None
    for kind in ("gauge", "sum", "summary", "histogram", "exponentialHistogram"):
        block = data.get(kind)
        points = block.get("dataPoints") if isinstance(block, dict) else None
        if not isinstance(points, list) or not points:
            continue
        point = points[0]
        if not isinstance(point, dict):
            continue
        for field in ("asDouble", "asInt", "as_double", "as_int", "sum", "count"):
            number = _number(point.get(field))
            if number is not None:
                return name, number
    return name, None


def _bucket_start(value: datetime, interval_seconds: int) -> datetime:
    epoch = int(value.timestamp())
    return datetime.fromtimestamp(epoch - epoch % interval_seconds, timezone.utc)


def project_analytics(
    db: Session, *, organization_id: UUID, project_id: UUID,
    start: datetime, end: datetime, service_id: UUID | None = None,
    environment: str | None = None, region: str | None = None,
    classification: str = "production",
) -> dict[str, Any]:
    """Return capped aggregates; identity and authority come from persisted rows."""
    if start.tzinfo is None or end.tzinfo is None or start >= end:
        raise ValueError("start and end must be timezone-aware and start must precede end")
    if (end - start).total_seconds() > MAX_WINDOW:
        raise ValueError("Analytics time windows are limited to seven days")
    authority = ALLOWED_AUTHORITIES.get(classification)
    if authority is None:
        raise ValueError("Unsupported data classification")

    project_components = select(Component.id).where(
        Component.organization_id == organization_id,
        Component.project_id == project_id,
    )
    components_stmt = select(Component).where(
        Component.organization_id == organization_id,
        Component.project_id == project_id,
    )
    if service_id is not None:
        components_stmt = components_stmt.where(Component.id == service_id)
    if environment is not None:
        components_stmt = components_stmt.where(Component.environment == environment)
    if region is not None:
        components_stmt = components_stmt.where(Component.region == region)
    components = list(db.scalars(
        components_stmt.order_by(Component.name).limit(MAX_COMPONENTS + 1)
    ))
    if service_id is not None and not components:
        raise LookupError("Service not found in this project")
    components_truncated = len(components) > MAX_COMPONENTS
    components = components[:MAX_COMPONENTS]
    component_ids = [component.id for component in components]

    interval = max(60, ceil((end - start).total_seconds() / 120))
    interval = int(ceil(interval / 60) * 60)
    scope = {"organization_id": str(organization_id), "project_id": str(project_id),
             "service_id": str(service_id) if service_id else None,
             "environment": environment, "region": region,
             "start": start.isoformat(), "end": end.isoformat(),
             "interval_seconds": interval}
    if not component_ids:
        return {"scope": scope, "classification": classification, "authority": authority,
                "completeness": "complete", "freshness": None,
                "summary": {"services": 0, "traces": 0, "metric_points": 0, "logs": 0,
                            "error_rate": None, "span_p50_ms": None, "span_p95_ms": None,
                            "span_p99_ms": None,
                            "derived_metrics_sampled": False, "error_rate_sampled": False,
                            "latency_percentiles_sampled": False,
                            "active_incidents": 0, "resolved_incidents": 0},
                "derived_metrics_sampled": False, "logs_by_severity_sampled": False,
                "aggregate_counts_scope_limited": False, "incidents_sampled": False,
                "series": [], "services": [], "incidents": [], "logs_by_severity": {},
                "available_environments": [], "available_regions": []}

    base = select(EvidenceRecord).where(
        EvidenceRecord.organization_id == organization_id,
        EvidenceRecord.component_id.in_(component_ids),
        EvidenceRecord.provider == "otlp",
        EvidenceRecord.evidence_type.in_(
            ("telemetry.traces", "telemetry.metrics", "telemetry.logs")),
        EvidenceRecord.authority == authority,
        EvidenceRecord.observed_at >= start,
        EvidenceRecord.observed_at <= end,
    )
    counts_stmt = select(EvidenceRecord.evidence_type, func.count(EvidenceRecord.id)).where(
        EvidenceRecord.organization_id == organization_id,
        EvidenceRecord.component_id.in_(component_ids),
        EvidenceRecord.provider == "otlp",
        EvidenceRecord.evidence_type.in_(
            ("telemetry.traces", "telemetry.metrics", "telemetry.logs")),
        EvidenceRecord.authority == authority,
        EvidenceRecord.observed_at >= start,
        EvidenceRecord.observed_at <= end,
    ).group_by(EvidenceRecord.evidence_type)
    signal_counts = {kind.removeprefix("telemetry."): count for kind, count in db.execute(counts_stmt)}
    latest_by_service = dict(db.execute(select(
        EvidenceRecord.component_id, func.max(EvidenceRecord.observed_at),
    ).where(
        EvidenceRecord.organization_id == organization_id,
        EvidenceRecord.component_id.in_(component_ids),
        EvidenceRecord.provider == "otlp",
        EvidenceRecord.evidence_type.in_(
            ("telemetry.traces", "telemetry.metrics", "telemetry.logs")),
        EvidenceRecord.authority == authority,
        EvidenceRecord.observed_at >= start,
        EvidenceRecord.observed_at <= end,
    ).group_by(EvidenceRecord.component_id)).all())
    latest = max(latest_by_service.values(), default=None)
    service_counts: dict[UUID, dict[str, int]] = defaultdict(dict)
    for component_key, kind, count in db.execute(
        select(EvidenceRecord.component_id, EvidenceRecord.evidence_type,
               func.count(EvidenceRecord.id)).where(
            EvidenceRecord.organization_id == organization_id,
            EvidenceRecord.component_id.in_(component_ids),
            EvidenceRecord.provider == "otlp",
            EvidenceRecord.evidence_type.in_(
                ("telemetry.traces", "telemetry.metrics", "telemetry.logs")),
            EvidenceRecord.authority == authority,
            EvidenceRecord.observed_at >= start,
            EvidenceRecord.observed_at <= end,
        ).group_by(EvidenceRecord.component_id, EvidenceRecord.evidence_type)
    ):
        service_counts[component_key][kind.removeprefix("telemetry.")] = count
    rows = list(db.scalars(base.order_by(EvidenceRecord.observed_at.desc()).limit(MAX_EVIDENCE_ROWS + 1)))
    truncated = len(rows) > MAX_EVIDENCE_ROWS
    rows = list(reversed(rows[:MAX_EVIDENCE_ROWS]))

    services_by_id = {component.id: component for component in components}
    traces_by_bucket: dict[datetime, list[tuple[bool, float | None]]] = defaultdict(list)
    metrics_by_bucket: dict[datetime, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    logs_by_bucket: dict[datetime, int] = defaultdict(int)
    logs_by_severity: dict[str, int] = defaultdict(int)
    durations: list[float] = []
    trace_total = sampled_trace_total = error_total = metric_total = log_total = 0
    per_service: dict[UUID, dict[str, Any]] = {
        component.id: {"component_id": str(component.id), "name": component.name,
                       "service_name": component.external_id, "kind": component.kind,
                       "environment": component.environment, "region": component.region,
                       "traces": 0, "metric_points": 0, "logs": 0, "latest_observed_at": None}
        for component in components
    }
    for row in rows:
        component = services_by_id.get(row.component_id)
        if component is None:
            continue
        service = per_service[row.component_id]
        service["latest_observed_at"] = row.observed_at.isoformat()
        payload = row.payload if isinstance(row.payload, dict) else {}
        data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
        bucket = _bucket_start(row.observed_at, interval)
        if row.evidence_type == "telemetry.traces":
            duration = _span_duration_ms(data)
            is_error = _span_is_error(data)
            traces_by_bucket[bucket].append((is_error, duration))
            trace_total += 1
            sampled_trace_total += 1
            error_total += int(is_error)
            service["traces"] += 1
            service["errors"] = service.get("errors", 0) + int(is_error)
            if duration is not None:
                service.setdefault("span_durations_ms", []).append(duration)
            if duration is not None:
                durations.append(duration)
        elif row.evidence_type == "telemetry.metrics":
            name, value = _metric_value(data)
            metric_total += 1
            service["metric_points"] += 1
            if name and value is not None:
                metrics_by_bucket[bucket][f"{component.external_id} [{component.id}] · {name}"].append(value)
        elif row.evidence_type == "telemetry.logs":
            severity = data.get("severityText")
            if not isinstance(severity, str) or not severity.strip():
                severity_number = _number(data.get("severityNumber"))
                severity = ("unspecified" if severity_number is None else
                            "trace" if severity_number <= 4 else "debug" if severity_number <= 8 else
                            "info" if severity_number <= 12 else "warn" if severity_number <= 16 else
                            "error" if severity_number <= 20 else "fatal")
            severity = severity.lower()
            logs_by_severity[severity] += 1
            logs_by_bucket[bucket] += 1
            log_total += 1
            service["logs"] += 1

    # Include exact signal record counts even if the capped payload sample was truncated.
    trace_total = signal_counts.get("traces", trace_total)
    metric_total = signal_counts.get("metrics", metric_total)
    log_total = signal_counts.get("logs", log_total)
    alerts_by_service: dict[UUID, dict[str, int]] = defaultdict(dict)
    for component_key, severity, count in db.execute(select(
        Alert.component_id, Alert.severity, func.count(Alert.id),
    ).where(
        Alert.organization_id == organization_id, Alert.project_id == project_id,
        Alert.component_id.in_(component_ids), Alert.status == "active",
    ).group_by(Alert.component_id, Alert.severity)):
        alerts_by_service[component_key][severity] = count
    for component in components:
        service = per_service[component.id]
        exact_counts = service_counts.get(component.id, {})
        sampled_service_traces = service["traces"]
        sampled_service_metrics = service["metric_points"]
        sampled_service_logs = service["logs"]
        service["traces"] = exact_counts.get("traces", 0)
        service["metric_points"] = exact_counts.get("metrics", 0)
        service["logs"] = exact_counts.get("logs", 0)
        service["sampled_traces"] = sampled_service_traces
        service["sampled_metric_points"] = sampled_service_metrics
        service["sampled_logs"] = sampled_service_logs
        service["errors_sampled"] = truncated
        service["trace_counts_sampled"] = truncated
        service["latest_observed_at"] = (
            latest_by_service[component.id].isoformat() if latest_by_service.get(component.id) else None
        )
        service["sampled_error_ratio"] = truncated
        service["sampled_latency_percentiles"] = truncated
        alerts = alerts_by_service.get(component.id, {})
        service["active_alerts"] = sum(alerts.values())
        service["active_critical_alerts"] = alerts.get("critical", 0)
        service_durations = sorted(service.pop("span_durations_ms", []))
        service["error_rate"] = (service.get("errors", 0) / sampled_service_traces
                                 if sampled_service_traces else None)
        service["span_p95_ms"] = (service_durations[max(0, ceil(len(service_durations) * .95) - 1)]
                                  if service_durations else None)
        service_error_rate = service["error_rate"]
        if truncated:
            service["health"] = "unknown"
            service["health_basis"] = f"{classification} trace sample is capped; classification-specific health is incomplete"
        elif sampled_service_traces and service_error_rate is not None:
            service["health"] = "critical" if service_error_rate >= 1 else "degraded" if service_error_rate > 0 else "healthy"
            service["health_basis"] = f"{classification} OTLP span status in selected window; alerts are displayed separately"
        else:
            service["health"] = "unknown"
            service["health_basis"] = f"no {classification} trace status signal in selected window"

    evidence_incident_scope = select(EvidenceRecord.incident_id).join(
        Incident, Incident.id == EvidenceRecord.incident_id,
    ).where(
        EvidenceRecord.organization_id == organization_id,
        Incident.organization_id == organization_id,
        Incident.project_id == project_id,
        EvidenceRecord.incident_id.is_not(None),
        or_(EvidenceRecord.component_id.is_(None),
            EvidenceRecord.component_id.in_(project_components)),
    )
    homogeneous_incident_authority = select(EvidenceRecord.incident_id).join(
        Incident, Incident.id == EvidenceRecord.incident_id,
    ).where(
        EvidenceRecord.organization_id == organization_id,
        Incident.organization_id == organization_id,
        Incident.project_id == project_id,
        EvidenceRecord.incident_id.is_not(None),
        or_(EvidenceRecord.component_id.is_(None),
            EvidenceRecord.component_id.in_(project_components)),
    ).group_by(EvidenceRecord.incident_id).having(
        func.count(func.distinct(EvidenceRecord.authority)) == 1,
        func.min(EvidenceRecord.authority) == authority,
    )
    if service_id is not None or environment is not None or region is not None:
        scoped_components = select(Component.id).where(
            Component.organization_id == organization_id,
            Component.project_id == project_id,
        )
        if service_id is not None:
            scoped_components = scoped_components.where(Component.id == service_id)
        if environment is not None:
            scoped_components = scoped_components.where(Component.environment == environment)
        if region is not None:
            scoped_components = scoped_components.where(Component.region == region)
        evidence_incident_scope = evidence_incident_scope.where(
            EvidenceRecord.component_id.in_(scoped_components),
        )
    homogeneous_incident_ids = homogeneous_incident_authority.subquery()
    eligible_incident_ids = select(homogeneous_incident_ids.c.incident_id).where(
        homogeneous_incident_ids.c.incident_id.in_(evidence_incident_scope),
    )
    incident_query = select(Incident).where(
        Incident.organization_id == organization_id, Incident.project_id == project_id,
        Incident.occurred_at >= start, Incident.occurred_at <= end,
        Incident.id.in_(eligible_incident_ids),
    )
    incidents = list(db.scalars(
        incident_query.order_by(Incident.occurred_at.desc()).limit(MAX_INCIDENTS + 1)
    ))
    incidents_truncated = len(incidents) > MAX_INCIDENTS
    incidents = incidents[:MAX_INCIDENTS]
    incident_count_query = select(Incident.status, func.count(Incident.id)).where(
        Incident.organization_id == organization_id, Incident.project_id == project_id,
        Incident.occurred_at >= start, Incident.occurred_at <= end,
        Incident.id.in_(eligible_incident_ids),
    )
    all_project_incidents = db.execute(incident_count_query.group_by(Incident.status)).all()
    resolved_count = sum(count for status, count in all_project_incidents if status == "resolved")
    active_count = sum(count for status, count in all_project_incidents if status != "resolved")
    error_rate = error_total / sampled_trace_total if sampled_trace_total else None
    sorted_durations = sorted(durations)
    def percentile(p: float) -> float | None:
        if not sorted_durations:
            return None
        return sorted_durations[min(len(sorted_durations) - 1, ceil(len(sorted_durations) * p) - 1)]

    time_buckets: dict[datetime, dict[str, Any]] = defaultdict(
        lambda: {"traces": 0, "errors": 0, "duration_ms": [], "logs": 0, "incidents": 0})
    for bucket, samples in traces_by_bucket.items():
        time_buckets[bucket]["traces"] = len(samples)
        time_buckets[bucket]["errors"] = sum(1 for is_error, _ in samples if is_error)
        time_buckets[bucket]["duration_ms"] = [d for _, d in samples if d is not None]
    for bucket, count in logs_by_bucket.items():
        time_buckets[bucket]["logs"] = count
    for bucket, metrics in metrics_by_bucket.items():
        time_buckets[bucket]["metrics"] = {name: values[-1] for name, values in metrics.items()}
    for incident in incidents:
        bucket = _bucket_start(incident.occurred_at, interval)
        time_buckets[bucket]["incidents"] += 1
    series = []
    cursor = _bucket_start(start, interval)
    last_bucket = _bucket_start(end, interval)
    while cursor <= last_bucket and len(series) < 250:
        values = time_buckets[cursor]
        durations_here = sorted(values["duration_ms"])
        series.append({"at": cursor.isoformat(), "trace_spans": values["traces"],
                       "trace_errors": values["errors"],
            "error_rate": values["errors"] / values["traces"] if values["traces"] else None,
                       "span_p50_ms": durations_here[max(0, ceil(len(durations_here) * .50) - 1)] if durations_here else None,
                       "span_p95_ms": durations_here[max(0, ceil(len(durations_here) * .95) - 1)] if durations_here else None,
                       "span_p99_ms": durations_here[max(0, ceil(len(durations_here) * .99) - 1)] if durations_here else None,
                       "logs": values["logs"], "incidents": values["incidents"],
            "metrics": values.get("metrics", {}), "trace_counts_sampled": truncated,
                       "error_rate_sampled": truncated,
                       "latency_percentiles_sampled": truncated,
                       "metrics_sampled": truncated, "incidents_sampled": incidents_truncated})
        cursor = datetime.fromtimestamp(cursor.timestamp() + interval, timezone.utc)

    environments = list(db.scalars(select(Component.environment).where(
        Component.organization_id == organization_id, Component.project_id == project_id,
    ).distinct().order_by(Component.environment)))
    regions = list(db.scalars(select(Component.region).where(
        Component.organization_id == organization_id, Component.project_id == project_id,
        Component.region.is_not(None),
    ).distinct().order_by(Component.region)))
    return {"scope": scope, "classification": classification, "authority": authority,
            "completeness": "bounded" if truncated or components_truncated or incidents_truncated else "complete",
            "bounded_reasons": [reason for reason, limited in (
                ("detailed evidence sample capped at 5,000 rows", truncated),
                ("service inventory capped at 500 components", components_truncated),
                ("incident list capped at 200 records", incidents_truncated),
            ) if limited],
            "derived_metrics_sampled": truncated, "logs_by_severity_sampled": truncated,
            "aggregate_counts_scope_limited": components_truncated,
            "incidents_sampled": incidents_truncated,
            "freshness": latest.isoformat() if latest else None,
            "summary": {"services": len(components), "traces": trace_total,
                        "metric_points": metric_total, "logs": log_total,
                        "error_rate": error_rate, "error_rate_sampled": truncated,
                        "latency_percentiles_sampled": truncated, "span_p50_ms": percentile(.50),
                        "span_p95_ms": percentile(.95),
                        "span_p99_ms": percentile(.99), "active_incidents": active_count,
                        "derived_metrics_sampled": truncated,
                        "resolved_incidents": resolved_count},
            "series": series, "services": list(per_service.values()),
            "incidents": [{"id": str(item.id), "title": item.title, "status": item.status,
                           "occurred_at": item.occurred_at.isoformat(),
                           "description": item.description, "project_id": str(item.project_id)}
                          for item in incidents],
            "logs_by_severity": dict(logs_by_severity),
            "available_environments": environments, "available_regions": regions}
