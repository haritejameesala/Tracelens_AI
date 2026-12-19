# TraceLens

<p align="center">
  <strong>Memory-augmented incident response that checks whether yesterday's fix is still safe today.</strong>
</p>

<p align="center">
  <a href="https://tracelens-frontend-production.up.railway.app">Live application</a> ·
  <a href="https://tracelensai-production.up.railway.app/docs">API reference</a> ·
  <a href="docs/DEMO_WALKTHROUGH.md">Demo walkthrough</a> ·
  <a href="docs/ARCHITECTURE.md">Architecture</a>
</p>

<p align="center">
  <a href="https://github.com/haritejameesala/Tracelens_AI/actions/workflows/ci.yml"><img src="https://github.com/haritejameesala/Tracelens_AI/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/Python-3.12%2B-blue" alt="Python">
  <img src="https://img.shields.io/badge/API-FastAPI-009688" alt="FastAPI">
  <img src="https://img.shields.io/badge/UI-React%20%2B%20TypeScript-3178C6" alt="React and TypeScript">
  <img src="https://img.shields.io/badge/Database-PostgreSQL-4169E1" alt="PostgreSQL">
  <img src="https://img.shields.io/badge/Workflow-LangGraph-1C3C3C" alt="LangGraph">
  <a href="https://hindsight.vectorize.io/"><img src="https://img.shields.io/badge/Memory-Hindsight-7C3AED" alt="Hindsight"></a>
</p>

TraceLens is an evidence-first SRE incident response and operational learning platform. It combines OpenTelemetry ingestion, project-scoped incident context, persistent operational memory, multi-perspective investigation and deterministic remediation verification.

**The core idea:** when an engineer confirms how an incident was resolved, TraceLens preserves that experience. When a similar incident happens later, it can recall the earlier experience through [Hindsight](https://hindsight.vectorize.io/) and check the old remediation's assumptions against the system's current architecture and evidence. The agent helps an engineer reason; it does not automatically change production.

> **Demo environment:** the hosted application is a demonstration deployment. Do not submit real customer data, production secrets or live production telemetry.

---

## Why TraceLens?

Incident response often starts from scratch. The last root cause may be buried in a ticket, and a fix that worked months ago may no longer be safe after a topology or configuration change. A language model can make this worse if it repeats a plausible historical fix without checking whether its assumptions still hold.

TraceLens connects three things that are usually separated:

1. **Operational evidence** — traces, metrics, logs, alerts and service architecture.
2. **Confirmed experience** — what an engineer established about a previous incident, including its remediation and observed outcome.
3. **Current-state verification** — whether the assumptions behind that historical remediation are supported by today's scoped architecture and evidence.

## The learning loop

1. **Observe:** ingest telemetry and incident context.
2. **Investigate:** gather persisted evidence and the relevant service/architecture history.
3. **Recall:** retrieve related confirmed experiences from the project's Hindsight memory bank.
4. **Challenge:** examine hypotheses from independent investigation perspectives.
5. **Verify:** evaluate remediation preconditions against current architecture and eligible evidence.
6. **Learn:** after an engineer confirms the outcome, persist it and queue it for Hindsight retention.

`PostgreSQL outcome → Hindsight retention → later scoped recall → current-state verification → engineer review`

### What makes the memory useful?

TraceLens stores structured, engineer-confirmed operational outcomes—not arbitrary chat transcripts. The record can include the confirmed cause, remediation, observed outcome, lessons, evidence references, project/component/environment scope, architecture snapshot and accepted assumptions.

| Memory operation | Implementation |
|---|---|
| Durable record | Confirmed outcome and provenance are stored in PostgreSQL |
| Provider retention | A worker retains the structured experience in a project-scoped Hindsight bank |
| Retry safety | The outcome UUID is the stable Hindsight document ID; retention state and retries are persisted |
| Later recall | A subsequent investigation searches the relevant Hindsight bank |
| Scope protection | Returned memory metadata is checked against organization, project, component and environment |
| Safe use | Recalled experience is historical context for the Lead investigator—not current evidence or an authorization |
| Resilience | PostgreSQL full-text recall is available as a fallback when Hindsight is not configured or unavailable |

**Be precise about provider status:** a PostgreSQL fallback result is not a Hindsight recall. The application exposes provider state rather than presenting fallback data as a successful provider response.

See [Operational memory](docs/OPERATIONAL_MEMORY.md) for the retention lifecycle, data model, API surface, retry behavior and benchmark limitations.

---

## How an investigation works

TraceLens uses a stateful [LangGraph](https://github.com/langchain-ai/langgraph) workflow. It does not ask one model to produce an answer and then grade itself.

| Stage | In plain English |
|---|---|
| Scoped collection | Loads incident, telemetry, evidence and architecture records the authenticated project is allowed to access |
| Hindsight recall | Finds relevant confirmed experiences from the matching project context |
| Lead investigator | Builds a structured explanation, hypotheses and diagnostic checks |
| Blind Challenger | Independently reviews the incident facts without seeing the Lead's conclusions, reducing anchoring |
| Falsification Challenger | Looks for unsupported claims, conflicting evidence and missing critical facts |
| Deterministic Arbiter | Checks evidence identity, scope, provenance and accepted assumptions; it can abstain |
| Remediation verifier | Tests whether the historical fix's preconditions hold in the evaluated architecture/time scope |
| Human engineer | Reviews the result, confirms outcomes and owns operational decisions |

The LLM stages support investigation; they do not vote a fix into production. Hindsight supplies historical context, not authority about the current system.

### Investigation flow

```mermaid
flowchart TD
  A[Incident request] --> B[Collect scoped evidence and architecture]
  B --> C[Recall confirmed experience from Hindsight]
  C --> D[Lead investigator]
  D --> E[Blind Challenger]
  E --> F[Falsification Challenger]
  F --> G[Deterministic Arbiter]
  G --> H[Temporal remediation verification]
  H --> I[Persist report for engineer review]
```

## The important safety check: does the old fix still apply?

TraceLens models architecture as a timeline. It distinguishes:

- **Valid time:** when an architecture fact was true in the real system.
- **Recorded time:** when TraceLens learned or recorded that fact.

A remembered remediation is checked against the relevant architecture and evidence rather than replayed blindly.

| Verdict | Meaning |
|---|---|
| `APPLICABLE` | Required accepted preconditions are established for the evaluated scope and time |
| `CONTRADICTED` | Evidence establishes that a required precondition is false |
| `REQUIRES_REVALIDATION` | A precondition cannot be established safely because evidence is missing, stale, unknown or untrusted |

A model-generated recommendation cannot manufacture a verifier verdict. Missing evidence should lead to revalidation or human triage—not an invented pass.

---

## Product preview

The following screenshots come from the authenticated E2E Lab workspace and use synthetic demo records. They show product workflows and visualizations; they are not production customer data or proof of a live Hindsight-provider recall.

| Incident workspace | Evidence relationships |
|---|---|
| ![Incident resolution workspace](screenshots/05-incident-resolution.webp) | ![Evidence relationship graph](screenshots/07-evidence-relationship-graph.webp) |
| **Incident resolution and outcome capture** | **Evidence relationship exploration** |

| Architecture history | Remediation verification |
|---|---|
| ![Architecture history](screenshots/03-architecture-history.webp) | ![Deterministic verification](screenshots/02-deterministic-verification.webp) |
| **Temporal service architecture** | **Evidence-backed verification result** |

| Alerts | Memory explorer |
|---|---|
| ![Alerts workspace](screenshots/04-alerts.webp) | ![Memory relationships](screenshots/08-memory-relationship-graph.webp) |
| **Alert ingestion and triage** | **Memory relationship exploration** |

The memory retrieval screenshot is intentionally not used as proof of provider recall: it shows a local PostgreSQL fallback while Hindsight reports `connected_empty`. See the [demo walkthrough](docs/DEMO_WALKTHROUGH.md) for the full screenshot guide and evidence boundaries.

---

## Architecture

```mermaid
flowchart TB
  subgraph Sources[Operational inputs]
    OTel[OpenTelemetry traces, metrics, logs]
    Alerts[Alerts and incident reports]
    Changes[Service and architecture changes]
  end

  subgraph Platform[TraceLens]
    UI[React + TypeScript workspace]
    API[FastAPI + tenant authorization]
    PG[(PostgreSQL system of record)]
    Worker[Durable worker]
    Graph[LangGraph investigation]
    Verify[Deterministic verifier]
  end

  subgraph Memory[Experience memory]
    H[Hindsight project-scoped bank]
  end

  OTel --> API
  Alerts --> API
  Changes --> API
  UI <--> API
  API <--> PG
  API --> Worker --> Graph
  Graph <--> PG
  Graph <--> H
  Graph --> Verify --> PG
  Graph --> API
```

PostgreSQL stores incidents, evidence, architecture events, confirmed outcomes, reports and durable work state. Hindsight is the semantic experience-retrieval layer. The worker handles durable investigation and memory-retention work.

### Technology

| Layer | Technologies |
|---|---|
| Frontend | React, TypeScript, Vite, Tailwind CSS, Base UI |
| Backend | Python, FastAPI, SQLAlchemy, Pydantic |
| Agent orchestration | LangGraph; Lead and Challenger investigation stages |
| Memory | Hindsight Cloud integration with PostgreSQL fallback |
| Database | PostgreSQL, Alembic |
| Telemetry | OpenTelemetry OTLP traces, metrics and logs |
| Deployment | Docker, Railway |
| Quality | Pytest, Ruff, Vitest, TypeScript/Vite build, GitHub Actions |

---

## Try it

### Hosted demo

- [Open the TraceLens application](https://tracelens-frontend-production.up.railway.app)
- [Open the backend API documentation](https://tracelensai-production.up.railway.app/docs)

The hosted workspace currently uses its configured authentication flow; this repository does not publish shared guest credentials. Use an authorized demo account if one has been provided to you. The hosted environment is for demonstration only.

### Run the backend locally

**Prerequisites:** Python 3.12+, Node.js, npm and Docker.

1. Clone the repository and start PostgreSQL:

   ```bash
   git clone https://github.com/haritejameesala/Tracelens_AI.git
   cd Tracelens_AI
   docker compose up -d postgres
   ```

2. Create and configure the Python environment:

   ```bash
   python -m venv .venv
   # Linux / macOS
   source .venv/bin/activate
   # Windows PowerShell: .venv\Scripts\Activate.ps1

   pip install -e ".[dev]"
   cp .env.example .env
   ```

3. Edit `.env`. Set a unique `AUTH_SECRET` (at least 32 characters). The example database URL targets the Compose PostgreSQL service on `127.0.0.1:55432`. Groq and Hindsight credentials are optional; without them, provider-backed AI/memory features are not available and the application can use its configured evidence-only/local fallback paths.

4. Apply migrations and start the API:

   ```bash
   python -m alembic upgrade head
   uvicorn backend.api:app --reload
   ```

   API documentation is available at [http://localhost:8000/docs](http://localhost:8000/docs).

### Run the frontend locally

In a second terminal:

```bash
cd frontend
npm ci
npm run dev
```

Vite prints the local development URL (typically [http://localhost:5173](http://localhost:5173)). The backend CORS configuration in `.env.example` includes that origin.

### Optional provider configuration

- `GROQ_API_KEY` enables the configured Groq-backed investigation model.
- `HINDSIGHT_API_KEY` and `HINDSIGHT_BASE_URL` configure Hindsight Cloud memory operations.
- PostgreSQL remains required for the application’s durable records and worker state.

Do not commit `.env` or provider credentials. For the full configuration and operational details, start with [Testing](docs/TESTING.md), [Security](docs/SECURITY.md) and [Operational memory](docs/OPERATIONAL_MEMORY.md).

---

## Testing and evidence boundaries

Run backend checks from the repository root:

```bash
python -m pytest backend/tests -q
ruff check backend
python -m compileall -q backend
```

Run frontend checks:

```bash
cd frontend
npm test -- --run
npm run build
```

CI tests and live provider checks are different. Ordinary automated tests mock optional external providers; a green CI run does not prove that Hindsight Cloud is reachable or that a real retain-and-recall cycle succeeded. Follow [Testing and validation](docs/TESTING.md) for the provider smoke-test requirements.

### What is real, and what is synthetic?

- The application includes authenticated project-scoped APIs, PostgreSQL persistence, the investigation workflow, memory-retention/retry handling, temporal verification and the React workspace.
- The screenshots and E2E Lab examples use synthetic records and must be interpreted as such.
- External Prometheus, Tempo and Loki samples are currently withheld when authenticated provider ownership cannot be established. Connectivity alone is not treated as proof of project-scoped data ownership; see [Telemetry provider trust](docs/TELEMETRY_PROVIDER_TRUST.md).
- Hindsight provider recall must be distinguished from PostgreSQL fallback. The screenshot currently in this repository demonstrates the fallback/status UI, not a successful non-empty Hindsight recall.
- TraceLens does not execute production remediation automatically. Engineers remain responsible for operational decisions.

---

## Documentation

| Document | What it covers |
|---|---|
| [Demo walkthrough](docs/DEMO_WALKTHROUGH.md) | Product walkthrough, screenshot guide and demo narrative |
| [Architecture](docs/ARCHITECTURE.md) | Components, data flow and trust boundaries |
| [Operational memory](docs/OPERATIONAL_MEMORY.md) | Structured memory, Hindsight retention/recall, retries, APIs and limitations |
| [Testing](docs/TESTING.md) | Backend/frontend checks, CI interpretation and provider validation |
| [Security](docs/SECURITY.md) | Secrets, demo boundaries and safety model |
| [Telemetry provider trust](docs/TELEMETRY_PROVIDER_TRUST.md) | OTLP credential trust and external provider limitations |
| [Observability analytics](docs/OBSERVABILITY_ANALYTICS.md) | Analytics APIs, classifications, sampling and metric interpretation |
| [E2E Lab](examples/tracelens-e2e-lab/README.md) | Synthetic telemetry and controlled incident scenarios |

## Project status

TraceLens is an actively developed hackathon project and demonstration platform. The repository documents implemented workflows and their current limitations; it should not be interpreted as a certification of production readiness. The hosted demo is useful for product exploration, while provider-specific claims should be supported by a captured run showing provider status and returned results.

---

<p align="center">
  Built for engineers who want incident response to learn from the past without blindly trusting it.
</p>
