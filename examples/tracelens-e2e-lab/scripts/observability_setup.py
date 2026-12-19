"""Create an isolated local TraceLens tenant and secrets for the live OTel stack."""

from __future__ import annotations

import os
import secrets
import string
import sys
from pathlib import Path
from urllib.parse import urlsplit

import httpx

LAB_ROOT = Path(__file__).resolve().parents[1]
LOCAL = LAB_ROOT / ".local"
API_URL = os.environ.get("TRACE_LENS_API_URL", "http://127.0.0.1:8000").rstrip("/")
EMAIL = "observability-admin@example.com"
PASSWORD = os.environ.get("TRACE_LENS_DEMO_PASSWORD", "")
DATABASE_URL = os.environ.get("TRACE_LENS_DATABASE_URL", "")
GRAFANA_PASSWORD = os.environ.get("GRAFANA_ADMIN_PASSWORD", "")
SLUG_SUFFIX = "".join(secrets.choice(string.ascii_lowercase + string.digits) for _ in range(8))
ORG_SLUG = f"observability-lab-{SLUG_SUFFIX}"
PROJECT_SLUG = "live-observability"
SERVICE_ID = "orders-api"
WORKER_ID = "legacy-worker"
ENVIRONMENT = "development"


def _request(client: httpx.Client, method: str, path: str, **kwargs) -> httpx.Response:
    response = client.request(method, f"{API_URL}{path}", **kwargs)
    response.raise_for_status()
    return response


def update_optional_provider_credentials() -> None:
    env_file = LOCAL / "observability.env"
    existing = dict(line.split("=", 1) for line in env_file.read_text().splitlines()
                    if line and "=" in line)
    existing.update({
        "GROQ_API_KEY": os.environ.get("GROQ_API_KEY", ""),
        "GROQ_BASE_URL": os.environ.get("GROQ_BASE_URL", "https://api.groq.com/openai/v1"),
        "HINDSIGHT_API_KEY": os.environ.get("HINDSIGHT_API_KEY", ""),
        "HINDSIGHT_BASE_URL": os.environ.get("HINDSIGHT_BASE_URL", "https://api.hindsight.vectorize.io"),
    })
    env_file.write_text("".join(f"{key}={value}\n" for key, value in existing.items()), encoding="utf-8")
    env_file.chmod(0o600)
    print(f"Groq configured={bool(os.environ.get('GROQ_API_KEY'))}; "
          f"Hindsight configured={bool(os.environ.get('HINDSIGHT_API_KEY'))} (values not displayed).")


def setup() -> None:
    if urlsplit(API_URL).hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise SystemExit("Observability setup only supports a local TraceLens API; refusing remote target")
    if len(PASSWORD) < 16:
        raise SystemExit("Set TRACE_LENS_DEMO_PASSWORD to a development-only password of at least 16 characters")
    if not DATABASE_URL:
        raise SystemExit("Set TRACE_LENS_DATABASE_URL to the isolated local TraceLens PostgreSQL URL")
    if len(GRAFANA_PASSWORD) < 16:
        raise SystemExit("Set GRAFANA_ADMIN_PASSWORD to a local Grafana password of at least 16 characters")
    LOCAL.mkdir(mode=0o700, parents=True, exist_ok=True)
    with httpx.Client(timeout=10) as client:
        _request(client, "POST", "/api/v1/auth/register", json={
            "organization_name": "TraceLens Live Observability Lab",
            "organization_slug": ORG_SLUG,
            "email": EMAIL,
            "password": PASSWORD,
        })
        token = _request(client, "POST", "/api/v1/auth/login", json={
            "organization_slug": ORG_SLUG, "email": EMAIL, "password": PASSWORD,
        }).json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        organization = _request(client, "GET", "/api/v1/organizations/me", headers=headers).json()
        project = _request(client, "POST", "/api/v1/projects", headers=headers, json={
            "name": "Live Observability", "slug": PROJECT_SLUG,
        }).json()
        component = _request(client, "POST", "/api/v1/components", headers=headers, json={
            "project_id": project["id"], "external_id": SERVICE_ID, "name": "orders-api",
            "kind": "service", "environment": ENVIRONMENT,
        }).json()
        worker_component = _request(client, "POST", "/api/v1/components", headers=headers, json={
            "project_id": project["id"], "external_id": WORKER_ID, "name": "legacy-worker",
            "kind": "service", "environment": ENVIRONMENT,
        }).json()
        orders_credential = _request(client, "POST", "/api/v1/otlp-ingest-credentials",
            headers=headers, json={"project_id": project["id"], "name": "lab-orders-api",
                                  "trust_classification": "synthetic_lab"}).json()
        worker_credential = _request(client, "POST", "/api/v1/otlp-ingest-credentials",
            headers=headers, json={"project_id": project["id"], "name": "lab-legacy-worker",
                                  "trust_classification": "synthetic_lab"}).json()
        ingest = _request(client, "POST", "/api/v1/alert-ingest-keys", headers=headers, json={
            "project_id": project["id"], "name": "alertmanager-live-lab",
        }).json()
    values = {
        "APP_ENV": "development",
        "APP_NAME": "TraceLens 2.0 Observability Lab",
        "DATABASE_URL": DATABASE_URL,
        "AUTH_SECRET": secrets.token_urlsafe(48),
        "CORS_ORIGINS": "http://localhost:5174",
        "TELEMETRY_MODE": "providers",
        "PROMETHEUS_URL": "http://127.0.0.1:9090",
        "TEMPO_URL": "http://127.0.0.1:3200",
        "LOKI_URL": "http://127.0.0.1:3100",
        "GRAFANA_URL": "http://127.0.0.1:3000",
        "GRAFANA_DASHBOARD_UID": "tracelens-live",
        "OTEL_EXPORTER_OTLP_ENDPOINT": "",
        "GROQ_API_KEY": os.environ.get("GROQ_API_KEY", ""),
        "GROQ_BASE_URL": os.environ.get("GROQ_BASE_URL", "https://api.groq.com/openai/v1"),
        "HINDSIGHT_API_KEY": os.environ.get("HINDSIGHT_API_KEY", ""),
        "HINDSIGHT_BASE_URL": os.environ.get("HINDSIGHT_BASE_URL", "https://api.hindsight.vectorize.io"),
        "TRACE_LENS_ORGANIZATION_ID": organization["id"],
        "TRACE_LENS_PROJECT_ID": project["id"],
        "TRACE_LENS_COMPONENT_ID": component["id"],
        "TRACE_LENS_WORKER_COMPONENT_ID": worker_component["id"],
        "TRACE_LENS_SERVICE_NAME": SERVICE_ID,
        "TRACE_LENS_ENVIRONMENT": ENVIRONMENT,
        "TRACE_LENS_API_URL": API_URL,
        "TRACE_LENS_OTLP_ENDPOINT": API_URL.replace("127.0.0.1", "host.docker.internal")
            .replace("localhost", "host.docker.internal") + "/api/v1/otlp",
        "TRACE_LENS_ORDERS_OTLP_CREDENTIAL": orders_credential["credential"],
        "TRACE_LENS_WORKER_OTLP_CREDENTIAL": worker_credential["credential"],
        "TRACELENS_ALERTMANAGER_KEY": ingest["ingest_key"],
        "TRACELENS_DEMO_EMAIL": EMAIL,
        "TRACELENS_DEMO_PASSWORD": PASSWORD,
        "GF_SECURITY_ADMIN_PASSWORD": GRAFANA_PASSWORD,
        "GRAFANA_ADMIN_PASSWORD": GRAFANA_PASSWORD,
        "LIVE_LAB_ORG_SLUG": ORG_SLUG,
        "LIVE_LAB_API_URL": API_URL,
        "LIVE_LAB_FRONTEND_URL": "http://localhost:5174",
        "LIVE_LAB_GRAFANA_URL": "http://localhost:3000",
        "LIVE_LAB_PROMETHEUS_URL": "http://localhost:9090",
        "LIVE_LAB_ALERTMANAGER_URL": "http://localhost:9093",
        "LIVE_LAB_DEMO_APP_URL": "http://localhost:8090",
        "LIVE_LAB_GRAFANA_USER": "admin",
        "LIVE_LAB_GRAFANA_PASSWORD": GRAFANA_PASSWORD,
    }
    env_file = LOCAL / "observability.env"
    env_file.write_text("".join(f"{key}={value}\n" for key, value in values.items()), encoding="utf-8")
    env_file.chmod(0o600)

    alertmanager_api_url = API_URL.replace("127.0.0.1", "host.docker.internal") \
        .replace("localhost", "host.docker.internal")
    alertmanager = f'''global:
  resolve_timeout: 1m
route:
  receiver: tracelens
  group_by: [alertname, service]
  group_wait: 1s
  group_interval: 2s
  repeat_interval: 1h
receivers:
  - name: tracelens
    webhook_configs:
      - url: {alertmanager_api_url}/api/v1/alerts/alertmanager
        send_resolved: true
        http_config:
          authorization:
            type: Bearer
            credentials: {ingest['ingest_key']}
'''
    config_file = LOCAL / "alertmanager.yml"
    config_file.write_text(alertmanager, encoding="utf-8")
    config_file.chmod(0o644)

    print(f"Live observability tenant: {ORG_SLUG}")
    print("Generated login credentials are stored in the ignored .local/observability.env file.")
    print(f"Project: {project['id']} · Component: {component['id']} ({SERVICE_ID})")
    print(f"Separate project-scoped Orders API and Worker OTLP credentials saved in {env_file}.")
    print("Keep the generated credentials private; both files are excluded by .gitignore.")


if __name__ == "__main__":
    update_optional_provider_credentials() if len(sys.argv) > 1 \
        and sys.argv[1] == "--update-credentials" else setup()
