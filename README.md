# TraceLens

<p align="center">
  <strong>SRE incident response that remembers what worked — and verifies whether it still applies today.</strong>
</p>

<p align="center">
  <a href="https://tracelens-frontend-production.up.railway.app">Live application</a> ·
  <a href="https://tracelensai-production.up.railway.app/docs">API documentation</a> ·
  <a href="docs/DEMO_WALKTHROUGH.md">Demo walkthrough</a> ·
  <a href="docs/ARCHITECTURE.md">Architecture</a>
</p>

<p align="center">
  <a href="https://github.com/haritejameesala/Tracelens_AI/actions/workflows/ci.yml"><img src="https://github.com/haritejameesala/Tracelens_AI/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/Python-3.10%2B-blue" alt="Python">
  <img src="https://img.shields.io/badge/FastAPI-API-009688" alt="FastAPI">
  <img src="https://img.shields.io/badge/React-TypeScript-3178C6" alt="React and TypeScript">
  <img src="https://img.shields.io/badge/PostgreSQL-database-4169E1" alt="PostgreSQL">
  <img src="https://img.shields.io/badge/LangGraph-orchestration-1C3C3C" alt="LangGraph">
  <a href="https://hindsight.vectorize.io/"><img src="https://img.shields.io/badge/Memory-Hindsight-7C3AED" alt="Hindsight"></a>
</p>

<p align="center">
  <img src="screenshots/tracelens-hindsight-architecture.webp" alt="TraceLens architecture: operational signals flow through the API and PostgreSQL into LangGraph investigation, with Hindsight retaining confirmed experience and recalling it for future incidents" width="680">
</p>

<p align="center"><sub>Operational signals → scoped API and durable records → LangGraph investigation → Hindsight retention and recall → engineer review.</sub></p>

TraceLens is a multi-tenant incident response and operational learning platform for SRE and platform engineering teams. It brings together telemetry ingestion, incident and evidence management, service architecture history, AI-assisted investigation, persistent incident outcomes, and deterministic remediation verification.

The platform addresses a recurring operational problem: engineers repeatedly investigate similar failures, while historical remediations can become unsafe as services, dependencies and infrastructure change. TraceLens preserves engineer-confirmed incident experience and makes it available to later investigations. It then evaluates remediation assumptions against the architecture and evidence available for the current investigation.

> **Deployment notice:** the hosted application is a demonstration environment. Do not submit real customer data, production secrets or live production telemetry.

---

## Contents

- [Product overview](#product-overview)
- [Core capabilities](#core-capabilities)
- [Investigation workflow](#investigation-workflow)
- [Operational memory and Hindsight](#operational-memory-and-hindsight)
- [Temporal architecture and verification](#temporal-architecture-and-verification)
- [System architecture](#system-architecture)
- [Product screenshots](#product-screenshots)
- [Technology stack](#technology-stack)
- [Repository layout](#repository-layout)
- [Run locally](#run-locally)
- [Configuration](#configuration)
- [API surface](#api-surface)
- [Synthetic E2E Lab](#synthetic-e2e-lab)
- [Tests](#tests)
- [Trust boundaries and limitations](#trust-boundaries-and-limitations)
- [Documentation](#documentation)

## Product overview

TraceLens is built around three connected information sources:

| Information | What it contributes |
|---|---|
| **Operational signals** | OpenTelemetry traces, metrics and logs, alerts, persisted evidence and service context |
| **Historical experience** | Engineer-confirmed root causes, remediations, outcomes, lessons and their provenance |
| **Current system state** | Time-aware service attributes, dependencies, accepted assumptions and evidence used to evaluate remediation applicability |

A typical workflow is:

1. An organization creates a project and registers its services/components.
2. Telemetry and alerts are ingested with project scope and source metadata.
3. An engineer creates or selects an incident and reviews its evidence.
4. TraceLens runs an investigation using scoped evidence, architecture and relevant historical experience.
5. Candidate remediations are evaluated against accepted preconditions and current architecture.
6. An engineer records the confirmed root cause, remediation, observed outcome and lessons.
7. The confirmed outcome is persisted in PostgreSQL and queued for Hindsight retention when the provider is configured.
8. A later investigation can recall that experience as advisory historical context.

## Core capabilities

### Organization and project management

- Organization registration, login and authenticated user profiles.
- Organization-level and project-level roles.
- Project creation and updates.
- Project membership management, invitations, acceptance, removal and role updates.
- Organization member and project member views.
- Project-scoped authorization for operational resources.

### Incident and operational workflows

- Incident creation, listing, workspace details and resolution.
- Incident-linked evidence, alerts, follow-ups and timeline context.
- Alert ingestion endpoints, including Alertmanager-compatible ingestion.
- Alert acknowledgement, resolution and reopening.
- Follow-up creation and status updates.
- Engineer-confirmed incident outcomes with root cause, remediation, outcome and lessons.

### Telemetry and evidence

- Project-scoped OTLP/HTTP ingestion for traces, metrics and logs.
- Project-specific ingest credentials; raw credentials are returned only at creation and hashes are stored.
- Credential expiry and revocation.
- Explicit credential trust classifications and audited production-trust review.
- Persisted evidence with source, authority, classification, timestamps and scope.
- Service telemetry views and project service discovery.
- Bounded analytics over persisted OTLP evidence.

### Service architecture and remediation

- Registered components/services with environment and region context.
- Time-versioned architecture events for attribute changes, dependencies and identity changes.
- Architecture state reconstruction using valid time and recorded/known time.
- Remediation records and structured preconditions.
- Assumption lifecycle transitions, including evidence-linked, corroborated, accepted and rejected states.
- Deterministic verification with `APPLICABLE`, `CONTRADICTED` and `REQUIRES_REVALIDATION` outcomes.

### Investigation and operational memory

- Stateful LangGraph investigation workflow.
- Lead investigation, blind alternative-hypothesis review and falsification review.
- Evidence and telemetry references in structured investigation reports.
- Deterministic arbitration and remediation verification kept separate from model-generated reasoning.
- Confirmed outcome memory, Hindsight retention/retry lifecycle, memory library and version history.
- Memory conflict detection and human resolution workflows.
- Remediation execution records with evidence-backed effectiveness review and recurrence observation.

### Analytics and workspaces

- Project Overview and bounded SRE analytics.
- Service observability workspace.
- Incident workspace and investigation history.
- Memory Explorer for outcomes, retention state, conflicts, architecture comparisons and remediation review.
- Evidence and memory relationship visualizations.

## Investigation workflow

The investigation graph is implemented in `backend/services/investigation.py`. Its current graph is a sequential LangGraph state machine:

```mermaid
flowchart TD
  A[Investigation requested] --> B[Collect scoped incident facts]
  B --> C[Recall operational experience and build hypotheses]
  C --> D[Blind and falsification challenger review]
  D --> E[Deterministic remediation verification]
  E --> F[Persist investigation report]
```

| Stage | Responsibility |
|---|---|
| **Collection** | Validates that the incident and component belong to the selected organization/project; loads evidence, architecture state, architecture events, remediation candidates and telemetry |
| **Historical recall** | Retrieves scoped Hindsight memories when configured and supplements them with locally stored confirmed outcomes |
| **Lead investigation** | Produces a structured summary, hypotheses and recommended checks using the configured model; evidence-only mode remains available without a model key |
| **Blind Challenger** | Independently assesses the incident context and may propose an alternative hypothesis without relying on the Lead's conclusion |
| **Falsification Challenger** | Reviews claims for unsupported evidence, contradictions and missing critical evidence |
| **Arbitration** | Records whether the Lead's conclusion is supported or whether human triage is required; challenger output does not replace deterministic verification |
| **Verification** | Evaluates persisted remediation assumptions against time-scoped architecture and eligible evidence |
| **Persistence** | Saves the report and provenance for the incident workspace |

The Lead and Challenger stages assist analysis. Their output is not permission to execute a production change. If required model/challenger configuration or evidence is unavailable, the report can expose evidence-only or human-triage behavior instead of manufacturing certainty.

## Operational memory and Hindsight

TraceLens uses [Hindsight](https://hindsight.vectorize.io/) as an optional semantic memory provider for confirmed operational experiences. PostgreSQL remains the durable source of truth for incident outcomes, structured snapshots, provenance, versions and retry state.

### What is retained

A confirmed experience is assembled from persisted records. Depending on what is available, the structured snapshot includes:

- Organization, project, component, environment, incident and outcome identifiers.
- Incident title and description.
- Engineer-confirmed root cause, remediation, observed outcome and lessons.
- Relevant evidence identifiers and provenance.
- Architecture snapshot and fingerprint at confirmation time.
- Accepted operational assumptions and their source references.
- Available verification result and provenance.
- Confirmation timestamp and memory version.

The memory builder does not infer accepted assumptions from narrative text. It includes assumptions only when their persisted lifecycle and source records satisfy the implementation's requirements.

### Retention lifecycle

The confirmed outcome is committed to PostgreSQL first. A database-backed worker processes due retention work and calls Hindsight when configured.

```text
pending -> processing -> retained
                     -> failed -> processing -> retained
                     -> not_configured -> retry when due/configuration changes
```

- The outcome UUID is used as the stable Hindsight document ID.
- Retention uses replace/upsert semantics so retries do not create a new logical memory for the same outcome.
- Attempt count, timestamps, retry schedule and bounded error category are persisted.
- Retry backoff starts at 30 seconds and is capped at six hours.
- Missing provider configuration is represented as `not_configured`; it is not reported as successful retention.
- PostgreSQL row locking and `SKIP LOCKED` are used to claim due work safely across worker replicas.

### Recall behavior

During investigation, TraceLens searches the project-scoped Hindsight bank and checks returned metadata against the expected organization, project, component and environment. Locally stored confirmed outcomes can also be searched through PostgreSQL full-text retrieval.

The report distinguishes provider state and memory source. In particular:

- A Hindsight result is provider-backed historical recall.
- A PostgreSQL result is a local fallback.
- `connected_empty` means the provider request completed but did not return a matching memory.
- A local fallback result must never be described as a successful Hindsight recall.

Recalled memories are advisory context for the Lead investigator. They do not become current evidence, accepted assumptions or Arbiter verdicts merely because they were retrieved.

For the complete memory schema, API, correction/version behavior, Memory Critic, effectiveness review and benchmark caveats, see [Operational memory](docs/OPERATIONAL_MEMORY.md).

## Temporal architecture and verification

TraceLens stores architecture as a sequence of events rather than treating a service diagram as timeless truth.

- **Valid time** describes when an architecture fact was true in the system.
- **Recorded/known time** describes when TraceLens learned or recorded that fact.

The architecture service can reconstruct state for a requested valid-time and known-time view. A remediation contains structured preconditions (assumptions) tied to a component, environment and optional region. Assumptions have a lifecycle and source references.

The verifier checks each required accepted precondition against the reconstructed architecture and evidence. Evidence must satisfy scope, provenance, authority, verification and freshness checks. It also checks that the evidence payload agrees with the architecture event it supports.

| Verdict | Meaning |
|---|---|
| `APPLICABLE` | All required accepted preconditions are established by eligible evidence in the evaluated scope and time |
| `CONTRADICTED` | At least one required precondition is authoritatively established as violated |
| `REQUIRES_REVALIDATION` | The remediation is not known at the cutoff, no required accepted preconditions exist, or required evidence is missing, stale, conflicting or otherwise insufficient |

An applicability verdict is not a guarantee that a remediation will resolve an incident. Verification is a bounded assessment of recorded assumptions and eligible evidence; it does not execute the remediation.

## System architecture

The diagram above is the repository architecture view. It highlights the Hindsight lifecycle as a first-class part of the product: engineer-confirmed outcomes are durably recorded in PostgreSQL, retained in an organization/project-scoped Hindsight bank, and recalled as historical context for later investigations. The LangGraph workflow then evaluates the current incident independently, while the deterministic verifier checks remediation assumptions against current evidence and temporal architecture. Hindsight does not replace PostgreSQL, and recalled memories do not authorize production changes.

PostgreSQL stores application records and durable job/outbox state. Hindsight is an external memory provider, not a replacement for the relational database. The API and worker are separate processes and use the same database configuration.

## Product screenshots

Screenshots below are captured from the authenticated E2E Lab workspace and contain synthetic demo records. They illustrate the UI; they are not production customer data.

| Incident resolution | Alerts |
|---|---|
| ![Incident resolution workspace](screenshots/05-incident-resolution.webp) | ![Alerts workspace](screenshots/04-alerts.webp) |

| Architecture history | Deterministic verification |
|---|---|
| ![Architecture history workspace](screenshots/03-architecture-history.webp) | ![Deterministic verification workspace](screenshots/02-deterministic-verification.webp) |

| Evidence relationships | Memory relationships |
|---|---|
| ![Evidence relationship graph](screenshots/07-evidence-relationship-graph.webp) | ![Memory relationship graph](screenshots/08-memory-relationship-graph.webp) |

The memory retrieval screenshot in the repository shows a PostgreSQL fallback result while Hindsight reports `connected_empty`. It demonstrates fallback/status transparency, not successful Hindsight provider recall. See the [visual demo walkthrough](docs/DEMO_WALKTHROUGH.md) for the full screenshot interpretation and demonstration sequence.

## Technology stack

| Layer | Technologies |
|---|---|
| Frontend | React, TypeScript, Vite, Tailwind CSS, Base UI, Lucide |
| Backend API | Python, FastAPI, Pydantic, SQLAlchemy |
| Agent workflow | LangGraph |
| Persistent database | PostgreSQL, SQLAlchemy ORM, Alembic migrations |
| Experience memory | Hindsight Cloud adapter with PostgreSQL full-text fallback |
| Telemetry | OpenTelemetry OTLP/HTTP ingestion |
| Optional model provider | Groq-compatible chat completions API |
| Deployment | Docker, Railway |
| Testing | Pytest, Ruff, Vitest, TypeScript/Vite build, GitHub Actions |

## Repository layout

```text
.
├── backend/
│   ├── api.py                 # FastAPI routes and request orchestration
│   ├── main.py                # ASGI application entry point
│   ├── worker.py              # Durable investigation and memory-retention worker
│   ├── models.py              # SQLAlchemy persistence models
│   ├── schemas.py             # Pydantic request/response contracts
│   ├── config.py              # Environment-backed settings
│   ├── evaluation/            # Operational-memory benchmark
│   ├── services/
│   │   ├── investigation.py   # LangGraph investigation workflow
│   │   ├── experience_memory.py
│   │   ├── memory_retention.py
│   │   ├── operational_memory.py
│   │   ├── architecture.py
│   │   ├── verifier.py
│   │   ├── telemetry.py
│   │   ├── otlp.py
│   │   ├── analytics.py
│   │   └── memory_critic.py
│   └── tests/
├── frontend/
│   └── src/
│       ├── components/         # Workspace, incident, service and memory views
│       └── lib/api.ts          # Typed API client
├── migrations/                 # Alembic schema migrations
├── docs/                       # Architecture, operations, demo and security docs
├── examples/tracelens-e2e-lab/ # Synthetic services and telemetry lab
├── screenshots/
├── docker-compose.yml          # Local PostgreSQL for the application
├── Dockerfile
├── railway.json
└── pyproject.toml
```

## Run locally

### Prerequisites

- Python 3.10 or newer (Python 3.12 is recommended).
- Node.js and npm for the frontend.
- Docker Engine and Docker Compose.
- PostgreSQL (the included Compose file starts PostgreSQL 16).

### 1. Clone and start PostgreSQL

```bash
git clone https://github.com/haritejameesala/Tracelens_AI.git
cd Tracelens_AI

docker compose up -d postgres
docker compose ps
```

The Compose service exposes PostgreSQL on `127.0.0.1:55432` and creates the local `tracelens` database.

### 2. Configure and install the backend

```bash
python -m venv .venv

# Linux / macOS
source .venv/bin/activate

# Windows PowerShell
# .venv\Scripts\Activate.ps1

pip install -e ".[dev]"
cp .env.example .env
```

On Windows, copy `.env.example` to `.env` manually if `cp` is unavailable.

Edit `.env` and set a unique `AUTH_SECRET` of at least 32 characters. The example `DATABASE_URL` is configured for the included Compose database.

### 3. Apply migrations and start the API

```bash
python -m alembic upgrade head
uvicorn backend.main:app --reload
```

The API is available at [http://localhost:8000](http://localhost:8000), with interactive OpenAPI documentation at [http://localhost:8000/docs](http://localhost:8000/docs).

### 4. Start the background worker

Open another terminal, activate the same virtual environment and run:

```bash
python -m backend.worker
```

The worker processes queued investigation jobs and due confirmed-outcome retention retries. It uses PostgreSQL for durable job claiming and retry state.

### 5. Start the frontend

Open a third terminal:

```bash
cd frontend
npm ci
npm run dev
```

The Vite development server normally runs at [http://localhost:5173](http://localhost:5173). The frontend API client defaults to `http://localhost:8000`; set `VITE_API_BASE_URL` in the frontend environment when using a different API origin.

### 6. Create an organization and sign in

Open the frontend. Use the registration flow to create an organization, organization slug, administrator email and password. Then sign in with that organization slug and account. Create a project and register a component before trying project-scoped incident and telemetry workflows.

There are no shared demo credentials published in this repository.

## Configuration

Backend settings are loaded from `.env` using Pydantic Settings. The complete template is [.env.example](.env.example).

| Variable | Purpose | Required |
|---|---|---|
| `APP_ENV` | Application environment; production validates security configuration | No |
| `APP_NAME` | Application display name | No |
| `DATABASE_URL` | PostgreSQL connection string using psycopg 3 | Yes |
| `CORS_ORIGINS` | Comma-separated allowed frontend origins | For cross-origin frontend |
| `AUTH_SECRET` | JWT signing secret; unique and at least 32 characters in production | Yes |
| `ACCESS_TOKEN_MINUTES` | Access-token lifetime | No |
| `GROQ_API_KEY` | Optional model provider credential for AI investigation/challenger calls | Optional |
| `GROQ_BASE_URL` | OpenAI-compatible Groq API base URL | Optional |
| `HINDSIGHT_API_KEY` | Optional Hindsight Cloud credential for retention and recall | Optional |
| `HINDSIGHT_BASE_URL` | Hindsight API base URL | Optional |
| `TELEMETRY_MODE` | `synthetic` or `providers`; production rejects synthetic mode | No |
| `PROMETHEUS_URL`, `TEMPO_URL`, `LOKI_URL` | Optional external observability query endpoints | Optional |
| `TELEMETRY_AUTH_TOKEN` | Optional shared token for configured read-only provider queries | Optional |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | Optional OTLP/HTTP trace export endpoint for application instrumentation | Optional |

Project-scoped OTLP ingestion credentials are created through the authenticated API. Do not configure a shared OTLP ingest token in `.env`. The raw project credential is returned once at creation; only its hash is stored.

The external Prometheus, Tempo and Loki adapters currently report connectivity separately from data trust. Their returned samples are withheld when provider-side project ownership cannot be independently established. See [Telemetry provider trust](docs/TELEMETRY_PROVIDER_TRUST.md).

Never commit `.env`, API keys, passwords, database URLs containing credentials or generated local secrets.

## API surface

The API is versioned under `/api/v1`. Interactive documentation at `/docs` is the authoritative request/response reference. The main route groups are:

| Area | Representative endpoints |
|---|---|
| Authentication | `POST /auth/register`, `POST /auth/login`, `GET /auth/me` |
| Organizations and projects | `/organizations/*`, `/projects/*` |
| Membership and invitations | `/organizations/members`, `/projects/{id}/members`, `/projects/{id}/invitations` |
| Components and evidence | `/components`, `/evidence` |
| Incidents and workspaces | `/incidents`, `/incidents/{id}/workspace`, `/incidents/{id}/resolve` |
| Alerts and follow-ups | `/alerts/*`, `/follow-ups` |
| Telemetry | `/telemetry/components/{id}`, `/projects/{id}/telemetry/services` |
| OTLP credentials | `/otlp-ingest-credentials` |
| Architecture | `/architecture/events`, `/architecture/components/{id}/state`, `/architecture/components/{id}/events` |
| Remediations and assumptions | `/remediations`, `/remediations/{id}/preconditions`, `/assumptions/{id}/lifecycle` |
| Verification | `POST /verification`, `GET /verification/{id}` |
| Investigations | `/incidents/{id}/investigations`, `/incidents/{id}/investigation-jobs`, `/investigations/{id}` |
| Operational memory | `/memory/overview`, `/memory/library`, `/memory/recall`, `/memory/outcomes/*`, `/memory/conflicts/*`, `/memory/remediation/*` |
| Analytics | `/projects/{id}/analytics` |

## Synthetic E2E Lab

The [TraceLens E2E Lab](examples/tracelens-e2e-lab/README.md) is a separate synthetic workload used to exercise TraceLens with realistic service telemetry. It contains an Orders API, a Legacy Worker, a dedicated lab PostgreSQL database and an optional PgBouncer path. The sample services emit OTLP traces, metrics and logs to a project-scoped TraceLens receiver.

The lab includes:
- Normal synthetic traffic generation.
- A controlled connection-exhaustion scenario that produces a synthetic HTTP 503.
- An optional architecture change that routes Orders API through PgBouncer while Legacy Worker remains direct-to-PostgreSQL.
- Incident creation and evidence-scoped investigation guidance.
- A server-defined TL0037 adversarial simulation with report-local synthetic signals.
- Optional product-backed local demo setup and optional local Prometheus/Tempo/Loki/Grafana stack.

Start with the [E2E Lab guide](examples/tracelens-e2e-lab/README.md). The lab database is separate from the TraceLens application database. The simulation's report-local synthetic signals are not provider evidence, are not retained in Hindsight and do not establish a production remediation verdict.

## Tests

Backend tests:

```bash
python -m pytest backend/tests -q
ruff check backend
python -m compileall -q backend
```

Frontend tests and production build:

```bash
cd frontend
npm ci
npm test -- --run
npm run build
```

E2E Lab contract tests:

```bash
python -m pytest -q examples/tracelens-e2e-lab/tests
```

Optional browser/live tests have additional prerequisites and are not equivalent to the standard backend/frontend suite. See [Testing and validation](docs/TESTING.md) for provider smoke-test requirements and how to interpret CI.

A green CI run validates only the checks configured in that workflow. Mocked provider tests do not prove Hindsight Cloud availability or a successful external retain-and-recall cycle.

## Trust boundaries and limitations

- Only engineer-confirmed outcomes are promoted into confirmed operational memory.
- PostgreSQL is the durable record for outcomes, provenance, versions and retry state.
- Hindsight recall is advisory historical context, not current-state evidence or a remediation authorization.
- PostgreSQL fallback is not Hindsight provider recall.
- OTLP credentials are project-scoped; telemetry authority depends on credential trust classification and review.
- External Prometheus, Tempo and Loki samples are currently withheld when authenticated project ownership cannot be established, even if a query endpoint is reachable.
- Analytics are bounded and disclose sampling/caps; some derived measures are estimates over sampled evidence, not complete raw telemetry.
- Synthetic E2E Lab data and controlled simulation output must remain labelled synthetic.
- Verification is limited by persisted assumptions, architecture history and eligible evidence. Missing or stale evidence leads to revalidation rather than an inferred pass.
- TraceLens does not automatically execute production remediation.
- The hosted demo is not a production environment or a security certification.

## Documentation

| Document | Description |
|---|---|
| [Architecture](docs/ARCHITECTURE.md) | Existing system components, investigation flow, memory lifecycle and trust boundaries |
| [Demo walkthrough](docs/DEMO_WALKTHROUGH.md) | Screenshot guide, demo sequence and evidence-integrity notes |
| [Hindsight demo](docs/HINDSIGHT_DEMO.md) | Hindsight setup and provider demonstration workflow |
| [Operational memory](docs/OPERATIONAL_MEMORY.md) | Structured memory, retention/retry, recall, Memory Critic, APIs and benchmark |
| [Observability analytics](docs/OBSERVABILITY_ANALYTICS.md) | Analytics query scope, classifications, sampling and metric interpretation |
| [Security](docs/SECURITY.md) | Secrets, operational boundaries and security notes |
| [Telemetry provider trust](docs/TELEMETRY_PROVIDER_TRUST.md) | OTLP credential trust and external provider sample limitations |
| [Testing](docs/TESTING.md) | Test layers, local checks, E2E Lab and provider validation |
| [E2E Lab](examples/tracelens-e2e-lab/README.md) | Synthetic workload setup, scenarios, telemetry and troubleshooting |

---

<p align="center">
  <strong>TraceLens — learn from operational history, verify against the system that exists now.</strong>
</p>
