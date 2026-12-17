"""Read-only observability adapter with mandatory tenant and service selectors."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from typing import Any, Protocol
from uuid import UUID

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.models import Component, EvidenceRecord


class TelemetryAdapter(Protocol):
    def query(self, *, organization_id: UUID, component: Component,
              start: datetime, end: datetime) -> dict[str, Any]: ...


class ObservabilityAdapter:
    """Query configured Prometheus, Tempo and Loki endpoints without accepting client URLs."""

    def __init__(self, *, timeout_seconds: float = 2.0):
        self.settings = get_settings()
        self.timeout = timeout_seconds

    def _headers(self, organization_id: UUID) -> dict[str, str]:
        headers = {"X-Scope-OrgID": str(organization_id)}
        if self.settings.telemetry_auth_token:
            headers["Authorization"] = f"Bearer {self.settings.telemetry_auth_token.get_secret_value()}"
        return headers

    def _get(self, url: str, *, headers: dict[str, str], params: dict[str, Any]) -> dict[str, Any]:
        response = httpx.get(url, headers=headers, params=params, timeout=self.timeout)
        response.raise_for_status()
        payload = response.json()
        return payload if isinstance(payload, dict) else {"data": payload}

    @staticmethod
    def _failure_status(error: Exception) -> str:
        return "unreachable" if isinstance(error, (httpx.ConnectError, httpx.ConnectTimeout)) else "query_failed"

    def query(self, *, organization_id: UUID, component: Component,
              start: datetime, end: datetime) -> dict[str, Any]:
        settings = self.settings
        headers = self._headers(organization_id)
        org = json.dumps(str(organization_id))
        service = json.dumps(component.external_id)
        environment = json.dumps(component.environment)
        start_epoch, end_epoch = start.timestamp(), end.timestamp()
        results: dict[str, Any] = {
            "scope": {"organization_id": str(organization_id), "component_id": str(component.id),
                      "service_name": component.external_id, "environment": component.environment,
                      "region": component.region, "start": start.isoformat(), "end": end.isoformat()},
            "sources": {},
        }
        # Grafana is a visualization layer; the queried evidence below still comes
        # from Prometheus, Tempo, and Loki. Return a useful scoped link when configured.
        grafana_url = getattr(settings, "grafana_url", None)
        if grafana_url:
            from urllib.parse import urlencode
            dashboard_uid = getattr(settings, "grafana_dashboard_uid", None)
            dashboard = f"/d/{dashboard_uid}" if dashboard_uid else ""
            results["grafana"] = {
                "status": "link_available", "dashboard_url":
                    f"{grafana_url.rstrip('/')}{dashboard}?{urlencode({'var-service': component.external_id, 'var-environment': component.environment, 'var-region': component.region or '', 'var-organization_id': str(organization_id), 'from': int(start_epoch * 1000), 'to': int(end_epoch * 1000)})}",
                "data_source": "visualization_only",
            }
        else:
            results["grafana"] = {"status": "not_configured", "data_source": "visualization_only"}
        if settings.prometheus_url:
            selectors = (f"tracelens_organization_id={org},service_name={service},"
                         f"deployment_environment_name={environment}")
            if component.region:
                selectors += f",cloud_region={json.dumps(component.region)}"
            metrics, errors, returned_samples, completed_queries = [], [], 0, 0
            for metric in ("up", "http_server_request_total", "http_server_request_duration_seconds",
                           "process_cpu_usage", "process_resident_memory_bytes"):
                try:
                    payload = self._get(
                        f"{settings.prometheus_url.rstrip('/')}/api/v1/query_range", headers=headers,
                        params={"query": f"{metric}{{{selectors}}}", "start": start_epoch,
                                "end": end_epoch, "step": "30s"},
                    )
                    samples = payload.get("data", {}).get("result", [])
                    completed_queries += 1
                    returned_samples += len(samples)
                    metrics.append({"name": metric, "status": payload.get("status", "unknown"),
                                    "result": samples})
                except (httpx.HTTPError, ValueError) as exc:
                    errors.append(type(exc).__name__)
            status = ("connected_with_data" if returned_samples else
                      "query_failed" if errors and completed_queries == 0 else
                      "connected_empty" if not errors else "query_failed")
            results["sources"]["prometheus"] = {
                "status": status,
                "metrics": metrics, "errors": errors,
            }
        else:
            results["sources"]["prometheus"] = {"status": "not_configured", "metrics": []}

        if settings.tempo_url:
            traceql = (f"{{ resource.tracelens.organization.id = {org} && "
                       f"resource.service.name = {service} && "
                       f"resource.deployment.environment.name = {environment}"
                       + (f" && resource.cloud.region = {json.dumps(component.region)}"
                          if component.region else "") + " }")
            try:
                payload = self._get(f"{settings.tempo_url.rstrip('/')}/api/search", headers=headers,
                                    params={"q": traceql, "start": int(start_epoch),
                                            "end": int(end_epoch), "limit": 50})
                results["sources"]["tempo"] = {
                    "status": "connected_with_data" if payload.get("traces") else "connected_empty",
                    "traces": payload.get("traces", []),
                    "metrics": payload.get("metrics", {}),
                }
            except (httpx.HTTPError, ValueError) as exc:
                results["sources"]["tempo"] = {"status": self._failure_status(exc), "traces": [],
                                                "errors": [type(exc).__name__]}
        else:
            results["sources"]["tempo"] = {"status": "not_configured", "traces": []}

        if settings.loki_url:
            logql = (f"{{tracelens_organization_id={org},service_name={service},"
                    f"deployment_environment_name={environment}"
                    + (f",cloud_region={json.dumps(component.region)}" if component.region else "") + "}")
            try:
                payload = self._get(
                    f"{settings.loki_url.rstrip('/')}/loki/api/v1/query_range", headers=headers,
                    params={"query": logql, "start": int(start_epoch * 1_000_000_000),
                            "end": int(end_epoch * 1_000_000_000), "limit": 100,
                            "direction": "backward"},
                )
                results["sources"]["loki"] = {
                    "status": ("connected_with_data" if payload.get("data", {}).get("result") else
                               "connected_empty") if payload.get("status") == "success" else "query_failed",
                    "streams": payload.get("data", {}).get("result", []),
                }
            except (httpx.HTTPError, ValueError) as exc:
                results["sources"]["loki"] = {"status": self._failure_status(exc), "streams": [],
                                               "errors": [type(exc).__name__]}
        else:
            results["sources"]["loki"] = {"status": "not_configured", "streams": []}
        return results


class SyntheticTelemetryAdapter:
    """Stable demonstration signals, always labeled synthetic and never provider evidence."""

    def query(self, *, organization_id: UUID, component: Component,
              start: datetime, end: datetime) -> dict[str, Any]:
        seed = hashlib.sha256(f"{organization_id}:{component.id}".encode()).digest()
        request_rate = 20 + int.from_bytes(seed[:2], "big") % 180
        p95_ms = 80 + int.from_bytes(seed[2:4], "big") % 1400
        error_rate = round((int.from_bytes(seed[4:6], "big") % 80) / 1000, 3)
        timestamp = end.timestamp()
        trace_id = hashlib.sha256(f"trace:{component.id}:{int(timestamp // 60)}".encode()).hexdigest()[:32]
        return {
            "scope": {"organization_id": str(organization_id), "component_id": str(component.id),
                      "service_name": component.external_id, "environment": component.environment,
                      "region": component.region, "start": start.isoformat(), "end": end.isoformat()},
            "data_classification": "synthetic_fixture",
            "sources": {
                "prometheus": {"status": "synthetic", "metrics": [
                    {"name": "http_server_request_total", "value": request_rate,
                     "unit": "requests/minute", "at": end.isoformat()},
                    {"name": "http_server_request_duration_p95", "value": p95_ms,
                     "unit": "ms", "at": end.isoformat()},
                    {"name": "http_server_error_ratio", "value": error_rate,
                     "unit": "ratio", "at": end.isoformat()},
                ]},
                "tempo": {"status": "synthetic", "traces": [{
                    "traceID": trace_id, "service": component.external_id,
                    "duration_ms": p95_ms, "status": "ERROR" if error_rate > 0.05 else "OK",
                    "start": start.isoformat(), "end": end.isoformat(),
                }]},
                "loki": {"status": "synthetic", "streams": [{
                    "service": component.external_id, "timestamp": end.isoformat(),
                    "line": f"synthetic request sample: rate={request_rate}/min p95={p95_ms}ms error_ratio={error_rate}",
                }]},
            },
        }


def query_component_telemetry(*, organization_id: UUID, component: Component,
                              start: datetime | None = None, end: datetime | None = None,
                              adapter: TelemetryAdapter | None = None,
                              db: Session | None = None) -> dict[str, Any]:
    upper = end or datetime.now(timezone.utc)
    lower = start or upper - timedelta(hours=1)
    if lower.tzinfo is None or upper.tzinfo is None or lower >= upper:
        raise ValueError("Telemetry time range must be timezone-aware and start before end")
    if adapter is None:
        settings = get_settings()
        if settings.telemetry_mode == "synthetic":
            adapter = SyntheticTelemetryAdapter()
        else:
            adapter = ObservabilityAdapter()
    result = (adapter or ObservabilityAdapter()).query(
        organization_id=organization_id, component=component, start=lower, end=upper,
    )
    if db is not None:
        traces, metrics, logs = [], [], []
        for signal, bucket in (("traces", traces), ("metrics", metrics), ("logs", logs)):
            records = db.scalars(select(EvidenceRecord).where(
                EvidenceRecord.organization_id == organization_id,
                EvidenceRecord.component_id == component.id,
                EvidenceRecord.provider == "otlp",
                EvidenceRecord.evidence_type == f"telemetry.{signal}",
                EvidenceRecord.observed_at >= lower,
                EvidenceRecord.observed_at <= upper,
            ).order_by(EvidenceRecord.observed_at.desc()).limit(500))
            for evidence in records:
                item = {**evidence.payload, "evidence_id": str(evidence.id),
                        "observed_at": evidence.observed_at.isoformat()}
                if signal == "traces":
                    item["traceID"] = evidence.payload.get("data", {}).get("traceId")
                bucket.append(item)
        result["sources"]["otlp"] = {"status": "connected_with_data" if traces or metrics or logs else "connected_empty",
                                      "traces": traces, "metrics": metrics, "logs": logs}
    return result
