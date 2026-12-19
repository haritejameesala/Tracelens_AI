# TraceLens E2E Lab

A synthetic Orders API and Legacy Worker for demonstrating adoption of the actual TraceLens product. Product authentication, project authorization, UI, investigations, memory integration and Arbiter remain in the repository root; this example contains no copied TraceLens backend or frontend.

## Quick start: connect to a TraceLens dashboard project

For the hosted-dashboard workflow, follow **[TraceLens dashboard setup and full walkthrough](TRACE_LENS_GUIDE.md)**. It explains project creation, registering the two services, creating separate synthetic-lab OTLP credentials, configuring `.env`, running the workloads, and finding telemetry, evidence, investigations and post-mortems in the UI.

## Deterministic isolated demo

From the repository root:

```bash
cp examples/tracelens-e2e-lab/.env.example examples/tracelens-e2e-lab/.env
cd examples/tracelens-e2e-lab
./scripts/prepare.sh
./scripts/test-app.sh
```

The workload uses its own PostgreSQL volume and ports 55433/6432/8091. For the product-backed deterministic scenario, from the repository root set a development-only password and run:

```bash
export TRACE_LENS_DEMO_PASSWORD='unique-development-password-at-least-16-chars'
examples/tracelens-e2e-lab/scripts/demo-prepare.sh
examples/tracelens-e2e-lab/scripts/demo-verify.sh
```

Those scripts apply product migrations to the Lab database at 55433, seed only organization `tracelens-e2e-lab`, and verify through the public FastAPI routes. They do not target the legacy `tracelens-demo` organization. Start a product API/UI configured to the same Lab database to inspect the Lab project.

## Scenarios and tests

From the Lab directory, `./scripts/scenario-exhaustion.sh` triggers the marked synthetic 503 and restores the workload; `./scripts/scenario-pgbouncer.sh` routes only Orders API through PgBouncer. Worker connections remain direct. Run deterministic contracts using the repository Python environment: `../../.venv/bin/python -m pytest -q`.

Optional browser tests are under `tests/frontend/` and use the existing frontend Playwright dependency. Run from the repository root with `cd frontend && npx playwright install chromium && npx playwright test --config ../examples/tracelens-e2e-lab/tests/frontend/playwright.config.mts` after preparing the Lab database and setting the demo password. Live checks are opt-in and are skipped unless `TRACE_LENS_LIVE_INTEGRATION=1`.

## Project-scoped OTLP receipt demo (local TraceLens only)

Run this only against a local development TraceLens API. Setup creates a new synthetic organization/project and two independent project-scoped ingestion credentials; it does not modify an existing organization. The setup script rejects non-local API hosts and requires `TRACE_LENS_DEMO_PASSWORD`, `TRACE_LENS_DATABASE_URL` (an isolated local PostgreSQL URL), and `GRAFANA_ADMIN_PASSWORD` to be provided by the environment. Use development-only values and a protected shell or ignored local environment file; never put them in source control. Set `TRACE_LENS_API_URL` to the local API address (for example, `http://127.0.0.1:8001`), then run:

```bash
TRACE_LENS_API_URL=http://127.0.0.1:8001 .venv/bin/python examples/tracelens-e2e-lab/scripts/observability_setup.py

docker compose -f examples/tracelens-e2e-lab/docker-compose.yml \
  --env-file examples/tracelens-e2e-lab/.local/observability.env up -d --build
.venv/bin/python examples/tracelens-e2e-lab/scripts/verify_telemetry_receipt.py
```

The receipt script generates Orders API requests, runs one Legacy Worker job, flushes each exporter and checks the product project-discovery and persisted telemetry query APIs. It fails unless traces, metrics and logs are all queryable for each registered service. Credentials are stored in ignored, mode-0600 `.local/observability.env` and never printed. Signal delivery to this OTLP path is independent of optional Prometheus/Tempo/Loki providers.

For the optional Prometheus, Tempo, Loki and Grafana stack, use `docker-compose.observability.yml` separately. The Collector exports only to those local providers; it has no shared-token TraceLens export. The workload apps above use distinct project credentials directly to TraceLens.

For architecture and threat boundaries see [ARCHITECTURE](ARCHITECTURE.md) and [SECURITY](SECURITY.md). The [scenario](scenarios/SCENARIO.md), [demo walkthrough](DEMO_GUIDE.md), [test guide](TESTING.md) and [migration map](MIGRATION_MAP.md) explain expected behavior and ownership.
