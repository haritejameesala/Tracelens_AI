# TraceLens E2E Lab

A reproducible, synthetic SRE workload for demonstrating TraceLens end to end. The lab contains an **Orders API**, a **Legacy Worker**, a dedicated PostgreSQL database and an optional PgBouncer connection pooler. It emits OpenTelemetry traces, metrics and logs and exercises the product's incident, evidence, investigation, analytics and operational-memory workflows.

The lab is an example workload, not a second copy of TraceLens. Authentication, project management, incidents, evidence, investigations, analytics, architecture, memory and remediation verification are provided by the TraceLens application in the repository root.

> **Safety:** Use synthetic data and a dedicated non-production TraceLens project. Never send customer data, production secrets or real production telemetry through this lab. The controlled failure and TL0037 simulation are explicitly synthetic; neither establishes a production incident or a production remediation verdict.

## What the demo demonstrates

| Area | Demonstration |
|---|---|
| Services | `orders-api` and `legacy-worker`, both registered in the same TraceLens project and `development` environment |
| Telemetry | Project-scoped OTLP/HTTP traces, metrics and logs for both services |
| Failure evidence | A controlled Orders API HTTP 503 scenario caused by the lab's connection-exhaustion mode |
| Architecture change | Orders API can be switched to PgBouncer while Legacy Worker continues to connect directly to PostgreSQL |
| Incidents | A clearly labelled synthetic incident associated with the observed lab failure |
| Investigations | Evidence-scoped investigation reports with provenance, review status and recommendations |
| Controlled simulation | TL0037 generates four report-local synthetic signals for adversarial review |
| Analytics | Project analytics filtered to synthetic evidence and a time range covering the demo |
| Operational memory | Confirmed outcomes stored in PostgreSQL, with optional Hindsight retention and recall |

## Architecture

```mermaid
flowchart LR
  subgraph LAB["Local synthetic lab (Docker Compose)"]
    ORD["Orders API :8091"]
    WORKER["Legacy Worker"]
    POOL["PgBouncer :6432"]
    DB[("Lab PostgreSQL")]
    ORD -->|baseline direct connection| DB
    ORD -.->|optional pooler path| POOL
    POOL --> DB
    WORKER -->|direct connection| DB
  end

  ORD -->|OTLP traces / metrics / logs| OTLP["TraceLens project-scoped OTLP receiver"]
  WORKER -->|OTLP traces / metrics / logs| OTLP
  OTLP --> PRODUCT["TraceLens API + PostgreSQL"]
  PRODUCT --> UI["TraceLens web workspace"]
  UI --> INC["Incidents / Evidence / Investigations"]
  UI --> ANA["Synthetic analytics / Memory"]
```

The lab database is separate from the TraceLens application database. The sample services do not connect to the Railway application database. The optional PgBouncer configuration is for local demonstration only and is not production-hardened.

## Prerequisites

- Docker Engine and Docker Compose v2.
- A TraceLens deployment reachable from your machine and from Docker containers.
- A user account with permission to manage a project and its services/credentials.
- `curl` for the local HTTP checks. `jq` is useful for inspecting JSON responses.

The hosted URLs currently used by this repository are:

- Web: https://tracelens-frontend-production.up.railway.app
- API: https://tracelensai-production.up.railway.app
- API docs: https://tracelensai-production.up.railway.app/docs

Use the URLs configured for your own deployment if they differ.

## Quick start: hosted TraceLens project

This is the recommended path when you want local workloads to appear in a shared hosted TraceLens dashboard.

### 1. Prepare a dedicated project

In the TraceLens web application:

1. Sign in and open **Manage projects**.
2. Create or select a dedicated project, for example `E2E Observability Lab` with slug `e2e-observability-lab`.
3. Register these service components in that project:

   | External/service ID | Display name | Environment |
   |---|---|---|
   | `orders-api` | Orders API | `development` |
   | `legacy-worker` | Legacy Worker | `development` |

4. Confirm both components belong to the selected project.

The service IDs must match the OpenTelemetry `service.name` values emitted by the sample applications.

### 2. Create two synthetic OTLP credentials

Open **Team & settings → Organization & access → OTLP credentials** and create two separate project-scoped credentials:

| Field | Orders API | Legacy Worker |
|---|---|---|
| Name | `e2e-lab-orders-api` | `e2e-lab-legacy-worker` |
| Service | `orders-api` | `legacy-worker` |
| Classification | Synthetic lab | Synthetic lab |
| Expiry | 90 days | 90 days |

Copy each token when it is created. The plaintext token is only displayed once. Do not use Production classification for this lab, reuse a production token, or put tokens in source control.

### 3. Configure the local environment

From the repository root:

```bash
cp examples/tracelens-e2e-lab/.env.example \
  examples/tracelens-e2e-lab/.env
```

Edit `examples/tracelens-e2e-lab/.env` and set:

```env
TRACE_LENS_API_URL=https://tracelensai-production.up.railway.app
TRACE_LENS_OTLP_ENDPOINT=https://tracelensai-production.up.railway.app/api/v1/otlp
TRACE_LENS_ORDERS_OTLP_CREDENTIAL=<orders-api-synthetic-token>
TRACE_LENS_WORKER_OTLP_CREDENTIAL=<legacy-worker-synthetic-token>
```

Keep the local database variables in the template unchanged. The two OTLP tokens must be distinct and belong to the selected project. Protect the file:

```bash
chmod 600 examples/tracelens-e2e-lab/.env
git check-ignore examples/tracelens-e2e-lab/.env
```

The `.env` file is ignored by Git. Never print it in a terminal transcript, commit it, or paste its contents into an issue or chat. If a token is exposed, revoke it and create a replacement.

### 4. Build and start the workload

From the repository root:

```bash
docker compose \
  -f examples/tracelens-e2e-lab/docker-compose.yml \
  --env-file examples/tracelens-e2e-lab/.env \
  up -d --build
```

Check container state and application health:

```bash
docker compose \
  -f examples/tracelens-e2e-lab/docker-compose.yml \
  --env-file examples/tracelens-e2e-lab/.env ps

curl -i http://127.0.0.1:8091/health
curl -i http://127.0.0.1:8091/ready
```

Both health endpoints should return a successful response. Inspect logs if a container is unhealthy:

```bash
docker compose \
  -f examples/tracelens-e2e-lab/docker-compose.yml \
  --env-file examples/tracelens-e2e-lab/.env \
  logs --tail=100 orders-api legacy-worker
```

### 5. Generate normal traffic

Create an order:

```bash
curl -i -X POST http://127.0.0.1:8091/orders \
  -H 'Content-Type: application/json' \
  -d '{"description":"synthetic E2E lab order"}'
```

Each successful order emits telemetry. To run one bounded Worker job:

```bash
docker compose \
  -f examples/tracelens-e2e-lab/docker-compose.yml \
  --env-file examples/tracelens-e2e-lab/.env \
  run --rm -e LAB_MAX_JOBS=1 legacy-worker
```

### 6. Verify telemetry in TraceLens

In the TraceLens web application:

1. Select the E2E lab project.
2. Open **Telemetry** and select `orders-api`.
3. Set the time range to **Last 15 minutes**.
4. Inspect traces, metrics and logs. Example signal names include `orders.create`, `orders_api_requests` and `order_created`.
5. Repeat for `legacy-worker`.

If records are missing, verify the project scope of both credentials, service external IDs, environment, token expiry/revocation, container logs and outbound HTTPS connectivity. A successful OTLP receipt means telemetry was accepted; it does not automatically create an incident or establish production authority.

## Run the controlled failure scenario

The connection-exhaustion scenario produces a deterministic synthetic HTTP 503 and restores the normal workload mode. It does not intentionally damage or delete the lab database.

From the lab directory:

```bash
cd examples/tracelens-e2e-lab
./scripts/scenario-exhaustion.sh
```

Inspect the Orders API logs:

```bash
docker compose --env-file .env logs --tail=100 orders-api
```

Then return to TraceLens and inspect **Telemetry** and **Evidence** for the Orders API error span/log. Widen the time range if necessary.

### Create an incident and investigate

OTLP ingestion alone does not guarantee incident creation. In the dedicated lab project:

1. Create or select an incident clearly labelled as synthetic, for example **Synthetic lab: Orders API connection exhaustion**.
2. Associate it with the Orders API component and `development` environment.
3. Open the incident workspace and review linked alerts/evidence and the timeline.
4. Start an investigation with a focused question, such as:  
   `Why did orders.create return a synthetic 503, and what evidence supports the suspected database connection exhaustion?`
5. Review the investigation report, cited evidence IDs, provenance, Lead hypothesis, Challenger findings, arbitration status and recommended checks.
6. Keep the synthetic classification visible in any report or presentation. Do not describe synthetic evidence as proof of a production outage.

If your workspace has no automatic alert-to-incident integration configured, create the incident through the normal UI/API workflow. The controlled 503 is an evidence-generation exercise, not an automatic incident trigger.

## Demonstrate the PgBouncer architecture change

The second workload scenario routes only Orders API through the local PgBouncer instance. Legacy Worker continues to connect directly to PostgreSQL.

From the lab directory:

```bash
./scripts/scenario-pgbouncer.sh
```

Check service readiness and logs. In TraceLens, compare the Orders API and Legacy Worker service records and the architecture context available in the project. Do not infer that both services use PgBouncer: only the Orders API is switched by this scenario.

## Run the TL0037 controlled adversarial simulation

TL0037 is a server-defined, isolated simulation named **Pool reduction versus DNS delay**. It requires an authenticated TraceLens session and existing incident/component IDs in the same project and environment.

The endpoint is:

```http
POST /api/v1/projects/{project_id}/simulations/tl0037-controlled-adversarial/investigations
Authorization: Bearer <TraceLens access token>
Content-Type: application/json
```

Request body:

```json
{
  "incident_id": "<existing incident UUID>",
  "component_id": "<existing component UUID>",
  "environment": "development"
}
```

The server creates four report-local synthetic signals:

- Deployment audit showing a pool-size reduction.
- Pool saturation metrics.
- DNS resolver latency.
- Trace timing around pool checkout.

The request does not accept caller-supplied evidence or scenario definitions. Retrieve the persisted report using:

```http
GET /api/v1/investigations/{investigation_id}
Authorization: Bearer <TraceLens access token>
```

Expected simulation metadata:

- `mode=simulation`
- `data_classification=synthetic`
- `verification_status=skipped_simulation`
- `memory_status=simulation_isolated`

**Important interpretation:** TL0037's signals are report-local. They are not persisted as provider evidence, are not sent to Hindsight, and are not passed to the remediation verifier. The simulation skips the Lead and Challenger model calls and returns a human-triage abstention. It demonstrates safe adversarial scenario packaging and report persistence, not live provider verification or a production root-cause verdict.

See [TL0037 scenario notes](scenarios/tl0037-controlled-adversarial.md) for the scenario contract.

## Deterministic product-backed local demo (separate mode)

Use this path when you want an isolated local TraceLens product database seeded with a deterministic scenario. It is separate from the hosted OTLP workflow above.

From the repository root:

```bash
export TRACE_LENS_DEMO_PASSWORD='use-a-unique-development-password-16-chars-or-more'
examples/tracelens-e2e-lab/scripts/demo-prepare.sh
examples/tracelens-e2e-lab/scripts/demo-verify.sh
```

The scripts start the Lab PostgreSQL service, apply product migrations to the isolated Lab database and seed/verify the dedicated `tracelens-e2e-lab` organization. They do not seed the legacy `tracelens-demo` organization. The seeded architecture/evidence is synthetic.

Start the product API against that Lab database in one terminal:

```bash
DATABASE_URL='postgresql+psycopg://lab:local-lab-only@127.0.0.1:55433/lab' \
CORS_ORIGINS='http://localhost:5173' \
.venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

In another terminal:

```bash
npm --prefix frontend run dev -- --host 127.0.0.1
```

Open http://localhost:5173 and sign in with the Lab seed identity documented in [DEMO_GUIDE.md](DEMO_GUIDE.md), using the password exported above. This mode uses the local Lab database, not the hosted Railway database.

## Optional local observability stack

The optional Prometheus, Tempo, Loki and Grafana stack is defined separately in `docker-compose.observability.yml`. It is not required for direct OTLP delivery to TraceLens. Follow the setup and security notes in [SECURITY.md](SECURITY.md) and the repository's [observability setup guide](README.md) before enabling it. Do not assume that data visible in a local provider has been ingested into the hosted TraceLens project.

## Tests and verification

Run deterministic lab contract tests from the repository root using the project's Python environment:

```bash
.venv/bin/python -m pytest -q examples/tracelens-e2e-lab/tests
```

The lab includes:
- Sample workload contract tests.
- Telemetry payload and receipt contract tests.
- Setup security checks.
- Optional Playwright workflows.
- Opt-in live integration checks.

Optional browser tests require the product-backed Lab database and Playwright Chromium. Live integration tests are skipped unless explicitly enabled. See [TESTING.md](TESTING.md) for the supported test commands and prerequisites.

For a live run, capture the actual command output, TraceLens report ID and UI evidence in your demo notes. Do not claim a test passed based only on a successful Docker build or a healthy container.

## Troubleshooting

| Symptom | Checks |
|---|---|
| Orders API is unhealthy | Inspect `docker compose logs orders-api postgres`; confirm the local PostgreSQL container is healthy. |
| OTLP returns 401/403 | Confirm the token is unexpired, not revoked, belongs to the selected project and is the correct service credential. |
| Service is missing in Telemetry | Register the matching service external ID in the same project and use environment `development`. |
| No recent telemetry | Generate a new order/worker job and set the UI range to include the run. |
| Hosted API cannot be reached from a container | Use the publicly reachable HTTPS API host, not `localhost` or `127.0.0.1` inside the container. |
| Investigation has no model output | Check configured model-provider credentials and inspect the report's AI/challenger status. Evidence-only or abstention behavior is preferable to claiming unavailable model execution. |
| TL0037 request is rejected | Confirm the incident and component belong to the selected project and that the component environment matches the request. |

## Stop the workload

From the repository root:

```bash
docker compose \
  -f examples/tracelens-e2e-lab/docker-compose.yml \
  --env-file examples/tracelens-e2e-lab/.env \
  down
```

This stops and removes the containers but preserves the named Lab database volume. Add `-v` only if you intentionally want to delete the local Lab database and its data.

## Related documentation

- [Dashboard setup guide](TRACE_LENS_GUIDE.md) — hosted project, service registration, credentials and OTLP flow.
- [Demo guide](DEMO_GUIDE.md) — product-backed walkthrough and seeded incident flow.
- [Architecture](ARCHITECTURE.md) — Lab component diagram and boundaries.
- [Security](SECURITY.md) — local infrastructure and trust considerations.
- [Testing](TESTING.md) — deterministic and optional live/browser tests.
- [Scenario overview](scenarios/SCENARIO.md) — connection exhaustion and pooler walkthrough.
- [TL0037 simulation](scenarios/tl0037-controlled-adversarial.md) — controlled adversarial simulation contract.
