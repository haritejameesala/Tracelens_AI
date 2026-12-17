"""Verify live Hindsight retention/recall and saved Arbiter report in the isolated Lab."""
from __future__ import annotations

import json
import os
from pathlib import Path

import httpx


def main() -> int:
    password_file = Path(__file__).resolve().parents[1] / ".local" / "canonical-demo-password"
    password = os.environ.get("TRACE_LENS_DEMO_PASSWORD") or password_file.read_text().strip()
    api = os.environ.get("TRACE_LENS_API_URL", "http://127.0.0.1:8000").rstrip("/")
    with httpx.Client(base_url=api, timeout=60) as client:
        login = client.post("/api/v1/auth/login", json={
            "organization_slug": "tracelens-e2e-lab", "email": "sre+lab@example.com",
            "password": password,
        })
        login.raise_for_status()
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        projects = client.get("/api/v1/projects", headers=headers).json()
        project = next(row for row in projects if row["slug"] == "architecture-demo")
        outcomes = client.get("/api/v1/outcomes", headers=headers).json()
        outcome = next(row for row in outcomes if row["project_id"] == project["id"])
        if outcome["memory_status"] != "retained":
            response = client.post(f"/api/v1/outcomes/{outcome['id']}/retain", headers=headers)
            response.raise_for_status()
            outcome = response.json()
        if outcome["memory_status"] != "retained":
            raise RuntimeError(f"Confirmed outcome retention did not succeed: {outcome['memory_status']}")

        recalled = client.post("/api/v1/memory/recall", headers=headers, json={
            "project_id": project["id"], "query": "PostgreSQL connection pool exhaustion remediation",
        })
        recalled.raise_for_status()
        memories = recalled.json()["memories"]
        cloud = [item for item in memories if item["source"] == "hindsight_cloud"]
        local = [item for item in memories if item["source"] == "postgresql_fallback"]
        if not cloud:
            raise RuntimeError("Hindsight Cloud recall returned no matching memory")
        cloud_text = " ".join(item.get("text", "").lower() for item in cloud)
        if "connection" not in cloud_text or not any(term in cloud_text for term in ("postgres", "pool")):
            raise RuntimeError("Hindsight Cloud returned memories unrelated to the retained connection outcome")
        local_refs = [item for item in local if item.get("provenance", {}).get("outcome_id") == outcome["id"]]
        if not local_refs:
            raise RuntimeError("Recall did not preserve the durable incident/outcome provenance")

        components = client.get("/api/v1/components", headers=headers).json()
        orders = next(item for item in components if item["external_id"] == "svc:orders-api")
        incidents = client.get("/api/v1/incidents", headers=headers).json()
        current = next(item for item in incidents if item["status"] == "open"
                       and item["project_id"] == project["id"])
        investigated = client.post(f"/api/v1/incidents/{current['id']}/investigations", headers=headers,
            json={"component_id": orders["id"], "environment": "production",
                  "region": "ap-south-1", "query": "connection pool"})
        investigated.raise_for_status()
        run = investigated.json()
        report = run["report"]
        saved = client.get(f"/api/v1/investigations/{run['id']}", headers=headers)
        saved.raise_for_status()
        if saved.json()["report"] != report:
            raise RuntimeError("Retrieved investigation report differs from the persisted response")
        verdicts = [item["verdict"] for item in report["verification"]]
        if "CONTRADICTED" not in verdicts:
            raise RuntimeError(f"Orders API historical assumption was not contradicted: {verdicts}")
        report_local = [item for item in report["memory"] if item["source"] == "postgresql_fallback"]
        if not any(item.get("provenance", {}).get("outcome_id") == outcome["id"] for item in report_local):
            raise RuntimeError("Persisted report did not retain original confirmed outcome provenance")
        legacy = next(item for item in components if item["external_id"] == "svc:legacy-worker")
        candidates = client.get("/api/v1/remediations/search", headers=headers, params={
            "project_id": project["id"], "component_id": legacy["id"],
            "environment": "production", "region": "ap-south-1", "q": "connection pool",
        })
        candidates.raise_for_status()
        if not candidates.json():
            raise RuntimeError("No persisted historical remediation candidate for Legacy Worker")
        legacy_result = client.post("/api/v1/verification", headers=headers, json={
            "remediation_id": candidates.json()[0]["id"], "component_id": legacy["id"],
            "environment": "production", "region": "ap-south-1",
        })
        legacy_result.raise_for_status()
        if legacy_result.json()["verdict"] != "APPLICABLE":
            raise RuntimeError(f"Legacy Worker assumptions require review: {legacy_result.json()['verdict']}")

    print(json.dumps({
        "retention_status": outcome["memory_status"],
        "retention_memory_id_returned": bool(outcome.get("memory_id")),
        "hindsight_cloud_recall_count": len(cloud),
        "hindsight_matches_connection_outcome": True,
        "postgresql_provenance_recall_count": len(local),
        "matched_outcome_id": outcome["id"],
        "investigation_id": run["id"],
        "saved_report_equal": True,
        "report_memory_sources": sorted({item["source"] for item in report["memory"]}),
        "arbiter_verdicts": {"orders-api": verdicts, "legacy-worker": legacy_result.json()["verdict"]},
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
