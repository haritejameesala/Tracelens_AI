"""Read-only observability adapter with mandatory tenant and service selectors."""

from __future__ import annotations

import hashlib
import json
import math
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


class ProviderResponseError(ValueError):
    """A bounded, non-sensitive indication that provider data was malformed."""


def _strict_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ProviderResponseError("duplicate_json_key")
        result[key] = value
    return result


def _finite_json_float(value: str) -> float:
    parsed = float(value)
    if not math.isfinite(parsed):
        raise ProviderResponseError("non_finite_number")
    return parsed


def _reject_json_constant(_value: str) -> None:
    raise ProviderResponseError("non_finite_number")


def parse_provider_json(raw: bytes | str) -> dict[str, Any]:
    """Parse a provider JSON document without duplicate keys or non-finite numbers."""
    try:
        payload = json.loads(raw, object_pairs_hook=_strict_json_object,
                             parse_float=_finite_json_float,
                             parse_constant=_reject_json_constant)
    except ProviderResponseError:
        raise
    except (json.JSONDecodeError, UnicodeDecodeError, TypeError, ValueError) as exc:
        raise ProviderResponseError("invalid_json") from exc
    if not isinstance(payload, dict):
        raise ProviderResponseError("invalid_top_level_type")
    return payload


def _is_finite_number(value: Any) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return True
    return isinstance(value, float) and math.isfinite(value)


def _validate_prometheus_response(payload: dict[str, Any]) -> None:
    if payload.get("status") != "success":
        raise ProviderResponseError("provider_query_failed")
    data = payload.get("data")
    if not isinstance(data, dict) or data.get("resultType") != "matrix":
        raise ProviderResponseError("invalid_provider_response")
    results = data.get("result")
    if not isinstance(results, list):
        raise ProviderResponseError("invalid_provider_response")
    for series in results:
        if not isinstance(series, dict) or set(series) - {"metric", "values", "exemplars"}:
            raise ProviderResponseError("invalid_provider_response")
        labels, values = series.get("metric"), series.get("values")
        if (not isinstance(labels, dict) or any(not isinstance(k, str) or not isinstance(v, str)
                                                for k, v in labels.items())
                or not isinstance(values, list)):
            raise ProviderResponseError("invalid_provider_response")
        for sample in values:
            if not isinstance(sample, list) or len(sample) != 2:
                raise ProviderResponseError("invalid_provider_response")
            timestamp, value = sample
            if not _is_finite_number(timestamp):
                raise ProviderResponseError("invalid_provider_response")
            if not isinstance(value, str):
                raise ProviderResponseError("invalid_provider_response")
            try:
                numeric_value = float(value)
            except ValueError as exc:
                raise ProviderResponseError("invalid_provider_response") from exc
            if not math.isfinite(numeric_value):
                raise ProviderResponseError("invalid_provider_response")
        if "exemplars" in series and (not isinstance(series["exemplars"], list)
                                      or any(not isinstance(item, dict) for item in series["exemplars"])):
            raise ProviderResponseError("invalid_provider_response")


def _validate_tempo_response(payload: dict[str, Any]) -> None:
    traces = payload.get("traces")
    if not isinstance(traces, list):
        raise ProviderResponseError("invalid_provider_response")
    string_fields = ("traceID", "rootServiceName", "rootTraceName", "startTimeUnixNano")
    for trace in traces:
        if not isinstance(trace, dict) or any(
                field in trace and not isinstance(trace[field], str) for field in string_fields):
            raise ProviderResponseError("invalid_provider_response")
        if not isinstance(trace.get("traceID"), str) or not trace["traceID"]:
            raise ProviderResponseError("invalid_provider_response")
        if "durationMs" in trace and not _is_finite_number(trace["durationMs"]):
            raise ProviderResponseError("invalid_provider_response")
        span_sets = trace.get("spanSets", trace.get("spanSet"))
        if span_sets is not None:
            if isinstance(span_sets, dict):
                span_sets = [span_sets]
            if not isinstance(span_sets, list):
                raise ProviderResponseError("invalid_provider_response")
            for span_set in span_sets:
                if not isinstance(span_set, dict):
                    raise ProviderResponseError("invalid_provider_response")
                if "matched" in span_set and (not isinstance(span_set["matched"], int)
                                                or isinstance(span_set["matched"], bool)):
                    raise ProviderResponseError("invalid_provider_response")
                spans = span_set.get("spans", [])
                if not isinstance(spans, list):
                    raise ProviderResponseError("invalid_provider_response")
                for span in spans:
                    if not isinstance(span, dict):
                        raise ProviderResponseError("invalid_provider_response")
                    if any(key in span and not isinstance(span[key], str)
                           for key in ("spanID", "startTimeUnixNano", "name")):
                        raise ProviderResponseError("invalid_provider_response")
                    if "durationMs" in span and not _is_finite_number(span["durationMs"]):
                        raise ProviderResponseError("invalid_provider_response")
                    attributes = span.get("attributes", [])
                    if not isinstance(attributes, list) or any(
                            not isinstance(attr, dict) or not isinstance(attr.get("key"), str)
                            or not isinstance(attr.get("value"), dict) for attr in attributes):
                        raise ProviderResponseError("invalid_provider_response")


def _validate_loki_response(payload: dict[str, Any]) -> None:
    if payload.get("status") != "success":
        raise ProviderResponseError("provider_query_failed")
    data = payload.get("data")
    if not isinstance(data, dict) or data.get("resultType") != "streams":
        raise ProviderResponseError("invalid_provider_response")
    streams = data.get("result")
    if not isinstance(streams, list):
        raise ProviderResponseError("invalid_provider_response")
    for entry in streams:
        if not isinstance(entry, dict) or set(entry) - {"stream", "values", "structuredMetadata"}:
            raise ProviderResponseError("invalid_provider_response")
        labels, values = entry.get("stream"), entry.get("values")
        if (not isinstance(labels, dict) or any(not isinstance(k, str) or not isinstance(v, str)
                                                for k, v in labels.items())
                or not isinstance(values, list)):
            raise ProviderResponseError("invalid_provider_response")
        for value in values:
            if not isinstance(value, list) or len(value) != 2:
                raise ProviderResponseError("invalid_provider_response")
            timestamp, line = value
            if not isinstance(timestamp, str) or not timestamp.isdigit() or not isinstance(line, str):
                raise ProviderResponseError("invalid_provider_response")
        if "structuredMetadata" in entry and (
                not isinstance(entry["structuredMetadata"], list)
                or any(not isinstance(item, dict) for item in entry["structuredMetadata"])):
            raise ProviderResponseError("invalid_provider_response")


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
        # HTTPX responses expose exact response bytes. The fallback exists only for
        # lightweight adapter test doubles that implement json() but not content.
        raw = response.content if hasattr(response, "content") else json.dumps(response.json())
        return parse_provider_json(raw)

    @staticmethod
    def _failure_status(error: Exception) -> str:
        return "unreachable" if isinstance(error, (httpx.ConnectError, httpx.TimeoutException)) else "query_failed"

    def query(self, *, organization_id: UUID, component: Component,
              start: datetime, end: datetime) -> dict[str, Any]:
        settings = self.settings
        headers = self._headers(organization_id)
        project_id = component.project_id
        # The component is loaded from the authenticated user's organization and
        # project by the API. Never issue an external query without that trusted
        # persisted scope, or when the component is inconsistent with the request.
        scope_is_valid = (project_id is not None and
                          component.organization_id == organization_id)
        org = json.dumps(str(organization_id))
        project = json.dumps(str(project_id)) if project_id is not None else None
        service = json.dumps(component.external_id)
        environment = json.dumps(component.environment)
        start_epoch, end_epoch = start.timestamp(), end.timestamp()
        results: dict[str, Any] = {
            "scope": {"organization_id": str(organization_id),
                      "project_id": str(project_id) if project_id is not None else None,
                      "component_id": str(component.id),
                      "service_name": component.external_id, "environment": component.environment,
                      "region": component.region, "start": start.isoformat(), "end": end.isoformat()},
            "sources": {},
        }
        # A dashboard variable is not proof of provider-side project isolation.
        # Until a project-bound dashboard credential/config exists, do not expose
        # a link that may show shared or cross-project data.
        grafana_url = getattr(settings, "grafana_url", None)
        if grafana_url and not scope_is_valid:
            results["grafana"] = {
                "status": "insufficiently_scoped", "scope_status": "unverified",
                "data_source": "visualization_only",
            }
        elif grafana_url:
            results["grafana"] = {
                "status": "insufficiently_scoped", "scope_status": "unverified",
                "data_source": "visualization_only",
                "detail": "Dashboard link suppressed: project-bound provider isolation is not configured.",
            }
        else:
            results["grafana"] = {"status": "not_configured", "data_source": "visualization_only"}
        if settings.prometheus_url and not scope_is_valid:
            results["sources"]["prometheus"] = {
                "status": "insufficiently_scoped", "connectivity_status": "not_checked",
                "scope_status": "unverified", "metrics": [],
                "errors": ["trusted organization/project scope is unavailable"],
            }
        elif settings.prometheus_url:
            selectors = (f"tracelens_organization_id={org},tracelens_project_id={project},"
                         f"service_name={service},"
                         f"deployment_environment_name={environment}")
            if component.region:
                selectors += f",cloud_region={json.dumps(component.region)}"
            errors: list[str] = []
            connection_errors: list[str] = []
            successful_queries = 0
            for metric in ("up", "http_server_request_total", "http_server_request_duration_seconds",
                           "process_cpu_usage", "process_resident_memory_bytes"):
                try:
                    payload = self._get(
                        f"{settings.prometheus_url.rstrip('/')}/api/v1/query_range", headers=headers,
                        params={"query": f"{metric}{{{selectors}}}", "start": start_epoch,
                                "end": end_epoch, "step": "30s"},
                    )
                    _validate_prometheus_response(payload)
                    # Label equality is not authentication: arbitrary emitters can
                    # spoof these labels. Discard every sample until provider-side
                    # project provenance is independently established.
                    successful_queries += 1
                except httpx.HTTPError as exc:
                    errors.append("provider_request_failed")
                    connection_errors.append(self._failure_status(exc))
                except (ProviderResponseError, ValueError, TypeError, AttributeError, OverflowError):
                    errors.append("invalid_provider_response")
                    connection_errors.append("query_failed")
            if successful_queries == 5:
                connectivity_status = "connected"
            elif successful_queries:
                connectivity_status = "partially_available"
            elif connection_errors and all(error == "unreachable" for error in connection_errors):
                connectivity_status = "unreachable"
            else:
                connectivity_status = "query_failed"
            results["sources"]["prometheus"] = {
                "status": "insufficiently_scoped", "connectivity_status": connectivity_status,
                "query_status": ("complete" if successful_queries == 5 else
                                 "partial" if successful_queries else "failed"),
                "successful_queries": successful_queries, "total_queries": 5,
                "scope_status": "unverified", "metrics": [], "errors": list(dict.fromkeys(errors)),
            }
        else:
            results["sources"]["prometheus"] = {
                "status": "not_configured", "connectivity_status": "not_configured",
                "scope_status": "not_configured", "metrics": [],
            }

        if settings.tempo_url and not scope_is_valid:
            results["sources"]["tempo"] = {
                "status": "insufficiently_scoped", "connectivity_status": "not_checked",
                "scope_status": "unverified", "traces": [],
                "errors": ["trusted organization/project scope is unavailable"],
            }
        elif settings.tempo_url:
            traceql = (f"{{ resource.tracelens.organization.id = {org} && "
                       f"resource.tracelens.project.id = {project} && "
                       f"resource.service.name = {service} && "
                       f"resource.deployment.environment.name = {environment}"
                       + (f" && resource.cloud.region = {json.dumps(component.region)}"
                          if component.region else "") + " }")
            try:
                payload = self._get(f"{settings.tempo_url.rstrip('/')}/api/search", headers=headers,
                                    params={"q": traceql, "start": int(start_epoch),
                                            "end": int(end_epoch), "limit": 50})
                _validate_tempo_response(payload)
                # Tempo search summaries do not contain independently verifiable
                # organization/project resource attributes. Never return them based
                # on TraceQL or a client-supplied resource attribute alone.
                results["sources"]["tempo"] = {
                    "status": "insufficiently_scoped", "connectivity_status": "connected",
                    "scope_status": "unverified", "traces": [],
                    "errors": ["Tempo response does not expose verifiable project scope"],
                }
            except httpx.HTTPError as exc:
                connectivity_status = (self._failure_status(exc) if isinstance(exc, httpx.HTTPError)
                                       else "query_failed")
                results["sources"]["tempo"] = {
                    "status": "insufficiently_scoped", "connectivity_status": connectivity_status,
                    "scope_status": "unverified", "traces": [], "errors": ["provider_request_failed"],
                }
            except (ProviderResponseError, ValueError, TypeError, AttributeError):
                results["sources"]["tempo"] = {
                    "status": "insufficiently_scoped", "connectivity_status": "query_failed",
                    "scope_status": "unverified", "traces": [], "errors": ["invalid_provider_response"],
                }
        else:
            results["sources"]["tempo"] = {
                "status": "not_configured", "connectivity_status": "not_configured",
                "scope_status": "not_configured", "traces": [],
            }

        if settings.loki_url and not scope_is_valid:
            results["sources"]["loki"] = {
                "status": "insufficiently_scoped", "connectivity_status": "not_checked",
                "scope_status": "unverified", "streams": [],
                "errors": ["trusted organization/project scope is unavailable"],
            }
        elif settings.loki_url:
            logql = (f"{{tracelens_organization_id={org},tracelens_project_id={project},"
                    f"service_name={service},"
                    f"deployment_environment_name={environment}"
                    + (f",cloud_region={json.dumps(component.region)}" if component.region else "") + "}")
            try:
                payload = self._get(
                    f"{settings.loki_url.rstrip('/')}/loki/api/v1/query_range", headers=headers,
                    params={"query": logql, "start": int(start_epoch * 1_000_000_000),
                            "end": int(end_epoch * 1_000_000_000), "limit": 100,
                            "direction": "backward"},
                )
                _validate_loki_response(payload)
                # Log labels remain emitter-controlled even when they match the
                # authenticated component's query selectors. Suppress all samples.
                results["sources"]["loki"] = {
                    "status": "insufficiently_scoped", "connectivity_status": "connected",
                    "scope_status": "unverified", "streams": [],
                    "errors": ["Loki response labels do not establish project provenance"],
                }
            except httpx.HTTPError as exc:
                connectivity_status = self._failure_status(exc)
                results["sources"]["loki"] = {
                    "status": "insufficiently_scoped", "connectivity_status": connectivity_status,
                    "scope_status": "unverified", "streams": [], "errors": ["provider_request_failed"],
                }
            except (ProviderResponseError, ValueError, TypeError, AttributeError):
                results["sources"]["loki"] = {
                    "status": "insufficiently_scoped", "connectivity_status": "query_failed",
                    "scope_status": "unverified", "streams": [], "errors": ["invalid_provider_response"],
                }
        else:
            results["sources"]["loki"] = {
                "status": "not_configured", "connectivity_status": "not_configured",
                "scope_status": "not_configured", "streams": [],
            }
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
        authority_counts = {"authoritative": 0, "unverified": 0, "synthetic": 0}
        credential_counts: dict[str, int] = {}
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
                metadata = evidence.source_metadata or {}
                authority = evidence.authority if evidence.authority in authority_counts else "unverified"
                classification = metadata.get("credential_classification", "unknown")
                if classification not in {"pending_review", "production", "synthetic_lab"}:
                    classification = "unknown"
                authority_counts[authority] += 1
                credential_counts[classification] = credential_counts.get(classification, 0) + 1
                item = {**evidence.payload, "evidence_id": str(evidence.id),
                        "observed_at": evidence.observed_at.isoformat(),
                        "evidence_authority": authority,
                        "evidence_source_kind": evidence.source_kind,
                        "credential_classification": classification}
                if signal == "traces":
                    item["traceID"] = evidence.payload.get("data", {}).get("traceId")
                bucket.append(item)
        result["sources"]["otlp"] = {
            "status": "connected_with_data" if traces or metrics or logs else "connected_empty",
            "scope_status": "verified", "scope_provenance": "authenticated_project_credential",
            "trust_summary": {"evidence_authority": authority_counts,
                              "credential_classification": credential_counts},
            "traces": traces, "metrics": metrics, "logs": logs,
        }
    return result
