# TraceLens 2.0

Architecture-aware, evidence-backed SRE investigation. PostgreSQL is the only application database. TraceLens combines a tenant-scoped FastAPI service, append-only bi-temporal architecture ledger, provenance-aware evidence, deterministic remediation Arbiter, and a LangGraph incident workflow with a React/Vite workspace.

TraceLens remembers confirmed incident outcomes, recalls relevant historical experience, and checks whether its assumptions still hold against current architecture and evidence before recommending reuse. Historical memory is advisory; the deterministic Arbiter is authoritative.

```mermaid
flowchart LR
  UI[React workspace] --> API[FastAPI + LangGraph]
  API --> PG[(PostgreSQL: outcomes, evidence, architecture, reports)]
  API --> HS[Hindsight Cloud: optional experience recall]
  API --> AR[Deterministic Arbiter]
  AR --> PG
  OT[OTel / Prometheus / Tempo / Loki] --> API
```

**Fast judge path:** [TraceLens E2E Lab](examples/tracelens-e2e-lab/README.md) · [Observability analytics](docs/OBSERVABILITY_ANALYTICS.md) · [Architecture](docs/ARCHITECTURE.md) · [Testing](docs/TESTING.md) · [Security](docs/SECURITY.md) · [CI](.github/workflows/ci.yml)

For an independent sample application that integrates with the existing product API, see [TraceLens E2E Lab](examples/tracelens-e2e-lab/README.md). It uses an isolated PostgreSQL/PgBouncer stack and never copies the TraceLens backend or frontend.

## Local setup

1. Copy `.env.example` to `.env`. Keep the local secret for development; set a unique random `AUTH_SECRET` of at least 32 characters and `APP_ENV=production` outside local development.
2. Start PostgreSQL: `docker compose up -d postgres`.
3. Create a Python environment and install `pip install -e ".[dev]"`.
4. Apply schema: `python -m alembic upgrade head`.
5. Start API: `python -m uvicorn backend.main:app --reload` (health: `/api/v1/health`, readiness: `/api/v1/ready`, OpenAPI: `/docs`).
6. In `frontend/`, copy `.env.example` to `.env`, then run `npm install` and `npm run dev`. Set `VITE_API_BASE_URL` to the FastAPI origin when it is not `http://localhost:8000`.

The authenticated **Projects** workspace lists only projects visible to the current organization and user, supports searching/switching, and shows project ID, slug, role, registered-service count and incident count. Organization/project administrators can update a project's name and slug through `PUT /api/v1/projects/{project_id}`; project creation remains organization-admin-only. Project deletion/archive is intentionally unavailable until a lifecycle policy can preserve and govern the associated incidents, evidence, outcomes and credentials.

## Incident investigation

The authenticated API supports `POST /api/v1/incidents/{incident_id}/investigations` with a component, environment, region, and optional search query. The graph validates tenant/project scope, reconstructs current architecture, collects scoped incident evidence and architecture provenance, retrieves component-scoped historical remediations using PostgreSQL full-text search, optionally recalls Hindsight Cloud memories, and writes a persisted report and ordered investigation timeline. Each historical candidate is independently submitted to the deterministic Arbiter; model output cannot override its verdict. Reports can be listed at `/api/v1/incidents/{incident_id}/investigations` or fetched through `/api/v1/investigations/{id}`.

Set `GROQ_API_KEY` to enable the configured `openai/gpt-oss-120b` medium-reasoning primary and `openai/gpt-oss-20b` low-reasoning fallback. Set `HINDSIGHT_API_KEY` to enable organization-scoped experience recall and retention. Hindsight banks are provisioned by TraceLens per organization. Without credentials, confirmed outcomes remain in PostgreSQL and are searchable with PostgreSQL full-text search; reports label memory as `local_only` or `not_configured`. Provider failures and retention failures are visible and retryable. Hindsight remains separate from the application database; local PostgreSQL storage is the durable resolution record/outbox.

`GET /api/v1/telemetry/components/{component_id}` returns component-scoped metrics, traces, and logs, while `GET /api/v1/projects/{project_id}/telemetry/services` discovers services with persisted OTLP data in the requested time range. OTLP/HTTP JSON is accepted at `/api/v1/otlp/v1/{traces,metrics,logs}` only with a project-scoped bearer credential created by a project administrator through `POST /api/v1/otlp-ingest-credentials`. Credentials are stored as SHA-256 hashes, can expire or be revoked, and determine organization/project ownership server-side; optional `tracelens.organization.id` and `tracelens.project.id` resource attributes are checked for consistency but never authorize a request. The raw credential is returned only at creation; there is no shared `OTLP_INGEST_TOKEN` setting or fallback. Services must already be registered in that project. Records are persisted as scoped evidence and returned by the same telemetry query with time filtering. Local development defaults to deterministic `synthetic_fixture` signals. Production mode refuses synthetic telemetry.

Prometheus, Tempo, and Loki URLs are independently optional read-only connectivity integrations. Their organization/project labels and resource attributes are **selectors, not authenticated ownership claims**; the current product has no trusted, per-project ingestion boundary for those external backends. In `TELEMETRY_MODE=providers`, TraceLens reports each configured provider's connectivity separately but returns `insufficiently_scoped` with empty external samples. A shared provider URL/token, `X-Scope-OrgID`, matching labels, or a TraceQL filter does not establish project provenance. Grafana links are likewise withheld. Authenticated project-scoped OTLP records remain available. Exposing external provider samples requires a separately implemented and verified project-bound ingestion/tenant boundary; arbitrary shared-provider configurations are unsupported for sample retrieval.

See [Telemetry provider scope and trust](docs/TELEMETRY_PROVIDER_TRUST.md) for the precise supported path, source-status semantics, and unsupported external-provider configurations.

The API can export its own FastAPI request spans to an OTLP/HTTP collector by setting `OTEL_EXPORTER_OTLP_ENDPOINT` (a collector base endpoint or a full `/v1/traces` URL). Health and readiness probes are excluded. Customer applications may send OTLP directly using their own project credential or send to a collector configured with an equivalent project-scoped credential; Prometheus, Tempo, and Loki remain independent query providers.

## Core API scope

Register an organization through `POST /api/v1/auth/register`, then obtain a bearer token through `POST /api/v1/auth/login` using its slug, email, and password. Authenticated endpoints support project, incident, component, evidence, architecture-event, remediation, and precondition operations. Architecture history can be read at `valid_time` and `known_at`; event corrections supersede prior events. Verification results can be created and retrieved through `/api/v1/verification`.

Historical strategies can be retrieved with `GET /api/v1/remediations/search?project_id=…&component_id=…&environment=production&region=…&q=connection%20pool`. Search uses PostgreSQL full-text search and requires a precondition recorded for the target component and scope. Results are candidates only; submit each candidate to `/api/v1/verification` before presenting its applicability.

Client-submitted evidence is marked `unverified` or `synthetic`; clients cannot self-assert authoritative evidence. OTLP records retain provider provenance and are not promoted to architecture-verification evidence. The internal trusted-provider ingestion service produces verified records with content hashes and provider provenance. LLM output is excluded from that path. The Arbiter evaluates accepted, scoped preconditions against architecture events and fresh authoritative evidence, and persists one of `APPLICABLE`, `CONTRADICTED`, or `REQUIRES_REVALIDATION` with evidence and event references. Implicit assumptions require corroboration from two distinct source incidents before acceptance.

The React application is backed by the authenticated API: overview counts, incidents, services and architecture history, evidence, telemetry source results, investigation reports, experience memory, post-mortems, and workspace settings are loaded from PostgreSQL/API responses. Incident resolution persists the engineer-confirmed cause, remediation, outcome and lessons before attempting Hindsight retention. The UI never executes infrastructure changes. Project membership and invitations, bearer-key alert ingestion, Alertmanager webhook normalization, alert grouping and lifecycle, and PostgreSQL-backed investigation workers are implemented. Alertmanager sends webhook JSON to `/api/v1/alerts/alertmanager` with a project alert-ingest key as a bearer token; labels must identify a registered service through `service.name`, `service_name`, `service`, or `app`. Provider notification channels and native Sentry, PagerDuty, Slack, GitHub, and Datadog connectors are not yet implemented.

## Railway deployment

The repository includes a PostgreSQL-compatible FastAPI image (`Dockerfile`, `railway.json`) and a static React/Nginx image (`frontend/Dockerfile`, `frontend/railway.json`). Create a Railway PostgreSQL service, then deploy the repository twice: one service using the repository root and backend config, and a second service with its root directory set to `/frontend`. The frontend image proxies same-origin `/api/` requests to the backend private origin.

Set backend variables through Railway's encrypted service variables: `APP_ENV=production`, `DATABASE_URL` referencing the PostgreSQL service's `DATABASE_URL`, a generated `AUTH_SECRET` of at least 32 characters, `TELEMETRY_MODE=providers`, and `CORS_ORIGINS` to the frontend public origin. Add any real `GROQ_API_KEY`, `HINDSIGHT_API_KEY`, provider URLs, or `TELEMETRY_AUTH_TOKEN` only when those integrations are provisioned. Provider URLs are optional; unset providers report `not_configured`. In the current implementation, configured Prometheus/Tempo/Loki endpoints report connectivity only; their samples are suppressed because labels and resource attributes do not authenticate project ownership. `TELEMETRY_AUTH_TOKEN`, when supplied, authenticates TraceLens requests to configured query providers but does not establish telemetry-source provenance. OTLP ingestion does not use a shared environment token: a project administrator creates project-scoped credentials at `POST /api/v1/otlp-ingest-credentials`; configure those credentials only in the OTLP-exporting workload. `OTLP_INGEST_TOKEN` is not used. To export TraceLens API traces, optionally set `OTEL_EXPORTER_OTLP_ENDPOINT` to a trusted reachable OTLP/HTTP collector endpoint. Never put secrets in repository variables or image build arguments.

Set frontend runtime variable `BACKEND_ORIGIN` to `http://<backend-private-domain>:8000`; set the backend `PORT=8000` so that value matches its listener. The backend container applies Alembic migrations before starting and reports healthy only after PostgreSQL is reachable. The frontend service uses the Railway assigned `PORT`. Configure the frontend root directory and backend private service reference in Railway's service settings. These files configure deployment; this repository has not been deployed to a Railway project from this environment.

## Independent example


## Integration boundaries

The telemetry adapter queries configured Prometheus-compatible, Tempo, and Loki endpoints read-only; OTLP HTTP JSON ingestion persists normalized provider records. Synthetic telemetry is the development default and is identified as `synthetic_fixture`; no provider data is implied when those endpoints are absent. Alertmanager webhook ingestion is available through project-scoped bearer keys. Groq and Hindsight require real credentials for their external paths; evidence-only/local-memory operation is supported when they are unavailable. Human approval is required for operational changes, and TraceLens does not execute remediations.

PostgreSQL 16 is provided on host port `55432` for local development to avoid clashing with a local PostgreSQL installation. Tests run with `python -m pytest` and require the compose database. The health endpoint intentionally works without PostgreSQL, while readiness checks the live connection.
