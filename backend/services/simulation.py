"""Server-defined synthetic investigation scenarios, isolated from production evidence."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models import Component, Incident

SCENARIO_KEY = "tl0037-controlled-adversarial"
SCENARIO_TITLE = "Pool reduction versus DNS delay"


def run_controlled_adversarial(
    db: Session, *, organization_id: UUID, project_id: UUID, incident_id: UUID,
    component_id: UUID, environment: str, region: str | None,
) -> dict[str, Any]:
    """Generate fixed synthetic evidence for a project-owned incident/service pair.

    No client-supplied evidence is accepted. Evidence remains report-local and is never
    persisted as provider evidence, sent to Hindsight, or passed to remediation verify.
    """
    incident = db.scalar(select(Incident).where(
        Incident.id == incident_id, Incident.organization_id == organization_id,
        Incident.project_id == project_id,
    ))
    component = db.scalar(select(Component).where(
        Component.id == component_id, Component.organization_id == organization_id,
        Component.project_id == project_id, Component.environment == environment,
    ))
    if incident is None or component is None:
        raise ValueError("Simulation incident and component must belong to the selected project and environment")
    if region is not None and region != component.region:
        raise ValueError("Simulation region does not match the selected component")
    resolved_region = region if region is not None else component.region
    now = datetime.now(timezone.utc)
    specifications = [
        ("deploy-audit", "synthetic-deploy-audit", "configuration_change", -3,
         {"pool_max_before": 20, "pool_max_after": 2}),
        ("pool-metrics", "synthetic-pool-metrics", "pool_metrics", 1,
         {"max_size": 2, "active": 2, "idle": 0, "waiters": 3, "checkout_p95_ms": 210}),
        ("resolver-probe", "synthetic-resolver-monitor", "dns_latency", 2,
         {"p99_ms": 1400, "baseline_p99_ms": 20}),
        ("trace-spans", "synthetic-tracing", "trace_timing", 3,
         {"delay_before_pool_checkout_percent": 68, "checkout_p95_ms": 210}),
    ]
    evidence = [{
        "id": f"sim:{SCENARIO_KEY}:{key}", "provider": provider, "type": kind,
        "observed_at": (now + timedelta(minutes=offset)).isoformat(),
        "authority": "synthetic", "source_kind": "synthetic", "verified_at": None,
        "component_id": str(component.id), "incident_id": str(incident.id),
        "organization_id": str(organization_id), "project_id": str(project_id),
        "environment": environment, "region": resolved_region, "simulation_only": True,
        "provider_connected": False, "payload": payload,
    } for key, provider, kind, offset, payload in specifications]
    evidence_ids = [row["id"] for row in evidence]
    return {
        "summary": "Synthetic scenario assembled for controlled adversarial review; it is not a production finding.",
        "ai_status": "not_run",
        "mode": "simulation", "data_classification": "synthetic",
        "scenario_key": SCENARIO_KEY, "scenario_title": SCENARIO_TITLE,
        "verification_status": "skipped_simulation",
        "notice": "Synthetic scenario evidence; not production telemetry or a verified remediation.",
        "incident": {"id": str(incident.id), "title": incident.title},
        "component": {"id": str(component.id), "service_name": component.external_id,
                      "environment": environment, "region": resolved_region},
        "architecture_snapshot": {"status": "simulation_snapshot",
                                  "attributes": {"database.pool.max_size": 2}},
        "evidence": evidence,
        "hypotheses": [], "recommended_checks": [],
        "remediations": [], "verification": [], "timeline": [
            {"type": "simulation_evidence", "at": item["observed_at"],
             "description": f"Synthetic {item['type']} signal from {item['provider']}"}
            for item in evidence
        ],
        "provenance": {"evidence_ids": evidence_ids, "telemetry_refs": [],
                       "architecture_event_ids": [], "component_id": str(component.id),
                       "environment": environment, "region": resolved_region},
        "memory_status": "simulation_isolated",
        "memory": [],
        "lead_investigation": {"status": "not_run"},
        "blind_challenger": {"status": "not_run"},
        "falsification_challenger": {"status": "not_run"},
        "arbitration": {"outcome": "abstain_human_triage", "human_triage_required": True,
                        "reason_codes": ["synthetic_simulation_not_eligible_for_production_arbitration"],
                        "validated_evidence_ids": [], "rejected_evidence_ids": [],
                        "method": "simulation_isolated_no_production_authority"},
    }
