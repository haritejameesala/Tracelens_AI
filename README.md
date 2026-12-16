# TraceLens 2.0

Architecture-aware, evidence-backed SRE investigation. PostgreSQL is the only application database. TraceLens combines a tenant-scoped FastAPI service, append-only bi-temporal architecture ledger, provenance-aware evidence, deterministic remediation Arbiter, and a LangGraph incident workflow with a React/Vite workspace.

## Local setup

1. Copy `.env.example` to `.env`. Keep the local secret for development; set a unique random `AUTH_SECRET` of at least 32 characters and `APP_ENV=production` outside local development.
2. Start PostgreSQL: `docker compose up -d postgres`.
3. Create a Python environment and install `pip install -e ".[dev]"`.
4. Apply schema: `python -m alembic upgrade head`.
5. Start API: `python -m uvicorn backend.main:app --reload` (health: `/api/v1/health`, readiness: `/api/v1/ready`, OpenAPI: `/docs`).
6. In `frontend/`, copy `.env.example` to `.env`, then run `npm install` and `npm run dev`. Set `VITE_API_BASE_URL` to the FastAPI origin when it is not `http://localhost:8000`.

## Incident investigation

The authenticated API supports `POST /api/v1/incidents/{incident_id}/investigations` with a component, environment, region, and optional search query. The graph validates tenant/project scope, reconstructs current architecture, collects scoped incident evidence and architecture provenance, retrieves component-scoped historical remediations using PostgreSQL full-text search, optionally recalls Hindsight Cloud memories, and writes a persisted report and ordered investigation timeline. Each historical candidate is independently submitted to the deterministic Arbiter; model output cannot override its verdict. Reports can be listed at `/api/v1/incidents/{incident_id}/investigations` or fetched through `/api/v1/investigations/{id}`.

Set `GROQ_API_KEY` to enable the configured `openai/gpt-oss-120b` medium-reasoning primary and `openai/gpt-oss-20b` low-reasoning fallback. Set `HINDSIGHT_API_KEY` to enable organization-scoped experience recall. Both integrations are optional; without credentials, the investigation workflow is explicitly labeled evidence-only and does not claim a model-generated root cause. Provider failures degrade to evidence-only results.

`GET /api/v1/telemetry/components/{component_id}` returns component-scoped metrics, traces, and logs. Local development defaults to deterministic `synthetic_fixture` signals. To query configured read-only backends, set `TELEMETRY_MODE=providers` plus `PROMETHEUS_URL`, `TEMPO_URL`, and/or `LOKI_URL`; each request enforces organization, service, environment, region, and time selectors. Configure providers to attach `tracelens_organization_id`, `service_name`, `deployment_environment_name`, and `cloud_region` labels/resource attributes. Production mode refuses synthetic telemetry.

## Core API scope

Register an organization through `POST /api/v1/auth/register`, then obtain a bearer token through `POST /api/v1/auth/login` using its slug, email, and password. Authenticated endpoints support project, incident, component, evidence, architecture-event, remediation, and precondition operations. Architecture history can be read at `valid_time` and `known_at`; event corrections supersede prior events. Verification results can be created and retrieved through `/api/v1/verification`.

Historical strategies can be retrieved with `GET /api/v1/remediations/search?project_id=…&component_id=…&environment=production&region=…&q=connection%20pool`. Search uses PostgreSQL full-text search and requires a precondition recorded for the target component and scope. Results are candidates only; submit each candidate to `/api/v1/verification` before presenting its applicability.

Client-submitted evidence is marked `unverified` or `synthetic`; clients cannot self-assert authoritative evidence. The internal trusted-provider ingestion service produces verified records with content hashes and provider provenance. LLM output is excluded from that path. The Arbiter evaluates accepted, scoped preconditions against architecture events and fresh authoritative evidence, and persists one of `APPLICABLE`, `CONTRADICTED`, or `REQUIRES_REVALIDATION` with evidence and event references. Implicit assumptions require corroboration from two distinct source incidents before acceptance.

The live backend workspace supports organization login/registration, project and incident operations, historical retrieval, deterministic verification, and persisted incident investigations. The broader dashboard still contains preview-only panels and should not be mistaken for live telemetry. OpenTelemetry Collector, Prometheus, Tempo, and log-provider ingestion/query adapters, workspace and user administration, fine-grained RBAC, rate limiting, async investigation execution, and production deployment hardening remain follow-up work. Do not use this build for automated production changes; remediation is advisory and requires human approval.

PostgreSQL 16 is provided on host port `55432` for local development to avoid clashing with a local PostgreSQL installation. Tests run with `python -m pytest` and require the compose database. The health endpoint intentionally works without PostgreSQL, while readiness checks the live connection.
