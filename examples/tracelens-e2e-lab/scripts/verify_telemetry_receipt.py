"""Generate Lab workloads and verify their three signals from TraceLens storage."""
from __future__ import annotations

import os
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

LAB = Path(__file__).resolve().parents[1]
ENV_FILE = LAB / ".local" / "observability.env"


def read_env() -> dict[str, str]:
    if not ENV_FILE.is_file():
        raise SystemExit("Missing local credentials. Run scripts/observability_setup.py first.")
    return dict(line.split("=", 1) for line in ENV_FILE.read_text().splitlines() if "=" in line)


def main() -> int:
    values = read_env()
    api = os.environ.get("TRACE_LENS_API_URL", "http://127.0.0.1:8000").rstrip("/")
    start = datetime.now(timezone.utc) - timedelta(minutes=10)
    with httpx.Client(timeout=12) as client:
        auth = client.post(f"{api}/api/v1/auth/login", json={
            "organization_slug": values["LIVE_LAB_ORG_SLUG"],
            "email": values["TRACELENS_DEMO_EMAIL"],
            "password": values["TRACELENS_DEMO_PASSWORD"],
        })
        auth.raise_for_status()
        headers = {"Authorization": f"Bearer {auth.json()['access_token']}"}
        orders_url = os.environ.get("LAB_ORDERS_URL", "http://127.0.0.1:8091")
        for i in range(3):
            response = client.post(f"{orders_url}/orders", json={
                "description": f"synthetic-telemetry-check-{time.time_ns()}-{i}"})
            response.raise_for_status()
        flushed = client.post(f"{orders_url}/telemetry/flush")
        flushed.raise_for_status()

    subprocess.run([
        "docker", "compose", "--env-file", str(ENV_FILE), "-f", str(LAB / "docker-compose.yml"),
        "run", "--rm", "-e", "LAB_MAX_JOBS=1", "legacy-worker",
    ], check=True, cwd=LAB)

    end = datetime.now(timezone.utc)
    params = {"start": start.isoformat(), "end": end.isoformat()}
    with httpx.Client(timeout=12, headers=headers) as client:
        discovery = client.get(f"{api}/api/v1/projects/{values['TRACE_LENS_PROJECT_ID']}/telemetry/services",
                               params=params)
        discovery.raise_for_status()
        services = {s["service_name"]: s for s in discovery.json()["services"]}
        report: dict[str, dict[str, int | str]] = {}
        for name in ("orders-api", "legacy-worker"):
            service = services.get(name)
            if service is None:
                raise RuntimeError(f"No persisted OTLP records discovered for {name}")
            queried = client.get(f"{api}/api/v1/telemetry/components/{service['component_id']}",
                                 params=params)
            queried.raise_for_status()
            signal_data = queried.json()["sources"].get("otlp")
            if not signal_data or signal_data.get("status") not in {"connected", "connected_with_data"}:
                raise RuntimeError(f"TraceLens storage has no queryable OTLP result for {name}")
            counts = {signal: len(signal_data[signal]) for signal in ("traces", "metrics", "logs")}
            if not all(counts.values()):
                raise RuntimeError(f"Incomplete signal receipt for {name}: {counts}")
            report[name] = {"project_id": service["project_id"], "environment": service["environment"],
                            "persisted_counts": service["counts"], "query_result_counts": counts,
                            "region": service["region"]}
    print({"verification": "persisted_and_queryable", "project_id": values["TRACE_LENS_PROJECT_ID"],
           "window_start": start.isoformat(), "window_end": end.isoformat(), "services": report})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
