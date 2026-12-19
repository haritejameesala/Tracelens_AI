# TraceLens — an SRE agent that remembers how incidents were fixed

<p align="center">
  <strong>Learn from the last incident. Challenge the old explanation. Verify the fix against the system that exists today.</strong>
</p>

<p align="center">
  <a href="https://tracelens-frontend-production.up.railway.app"><strong>Live demo</strong></a> ·
  <a href="https://drive.google.com/drive/folders/1JgUGUhlKWH_IPMMBmUkd9oloyrlZ7zwN?usp=sharing"><strong>Demo video</strong></a> ·
  <a href="docs/HINDSIGHT_DEMO.md">Hindsight demo guide</a> ·
  <a href="https://tracelensai-production.up.railway.app/docs">API docs</a>
</p>

<p align="center">
  <a href="https://github.com/haritejameesala/Tracelens_AI/actions/workflows/ci.yml"><img src="https://github.com/haritejameesala/Tracelens_AI/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/FastAPI-API-009688?logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/React-TypeScript-3178C6?logo=react&logoColor=white" alt="React">
  <img src="https://img.shields.io/badge/LangGraph-investigation-1C3C3C" alt="LangGraph">
  <img src="https://img.shields.io/badge/Hindsight-operational%20memory-7C3AED" alt="Hindsight">
  <img src="https://img.shields.io/badge/PostgreSQL-durable%20state-4169E1?logo=postgresql&logoColor=white" alt="PostgreSQL">
</p>

## Why TraceLens?

Incident teams repeatedly reconstruct context that was already discovered during previous outages. Root causes, working remediations and the conditions under which they worked often remain buried in post-mortems.

But yesterday's fix is not automatically today's fix. Services move, dependencies change and architecture assumptions become stale.

**TraceLens turns engineer-confirmed incident outcomes into scoped operational memory, recalls relevant experience during future investigations, and independently verifies whether the historical remediation still fits the current system.**

## See the product

<p align="center">
  <img src="screenshots/05-incident-resolution.webp" alt="Engineer confirms incident root cause, remediation, outcome and lessons" width="49%">
  <img src="screenshots/02-deterministic-verification.webp" alt="Deterministic remediation verification" width="49%">
</p>
<p align="center"><sub>Incident learning and evidence-backed remediation verification. Screenshots use synthetic E2E Lab records.</sub></p>

<p align="center">
  <img src="screenshots/03-architecture-history.webp" alt="Temporal service architecture history" width="49%">
  <img src="screenshots/08-memory-relationship-graph.webp" alt="Operational memory relationship graph" width="49%">
</p>

The current memory-retrieval capture shows a PostgreSQL fallback with Hindsight status `connected_empty`; it is not provider-recall proof. The [demo video folder](https://drive.google.com/drive/folders/1JgUGUhlKWH_IPMMBmUkd9oloyrlZ7zwN?usp=sharing) and [Hindsight demo guide](docs/HINDSIGHT_DEMO.md) provide the demonstration material and the exact provider-backed Incident A → Incident B validation path.

## The six-step learning loop

1. **Investigate:** collect authorized incident details, telemetry references, evidence and architecture context.
2. **Challenge:** a LangGraph Lead investigator forms hypotheses; Blind and Falsification Challengers test alternatives and unsupported claims.
3. **Confirm:** an engineer records the confirmed root cause, remediation, observed outcome and lessons.
4. **Retain:** PostgreSQL durably stores the outcome; a worker retains the confirmed experience in the project's Hindsight bank.
5. **Recall:** a later related investigation retrieves the historical experience as advisory context.
6. **Verify:** a deterministic verifier checks the old remediation's accepted assumptions against current architecture and eligible evidence.

The verifier returns `APPLICABLE`, `CONTRADICTED` or `REQUIRES_REVALIDATION`. Model-generated reasoning and recalled memories cannot select the verdict or authorize production changes.

## How Hindsight is used

TraceLens uses Hindsight **retain** and **recall** (not `reflect()`). A bank is derived server-side from the authenticated organization and project. Only engineer-confirmed outcomes are retained. The outcome UUID is the stable `document_id`; `update_mode: "replace"` makes retries update the same logical memory.

The adapter uses the Hindsight Cloud API:

```http
PUT  /v1/default/banks/{bank_id}
POST /v1/default/banks/{bank_id}/memories
POST /v1/default/banks/{bank_id}/memories/recall
Authorization: Bearer <HINDSIGHT_API_KEY>
```

The retain request includes `async: false`, the confirmed experience, stable `document_id`, `update_mode: "replace"` and structured provenance metadata. TraceLens validates the synchronous success response before marking an outcome `retained`. Recall results are checked against organization, project, component and environment scope before being passed to the investigator.

**PostgreSQL remains the durable source of truth.** It stores confirmed outcomes, structured snapshots, provenance, versions and retry state. If Hindsight is unavailable or returns no matching memory, local PostgreSQL full-text recall is clearly identified as a fallback—not provider recall.

See [Operational memory](docs/OPERATIONAL_MEMORY.md) for the full schema, state machine, correction/version history, Memory Critic, conflict handling and remediation-effectiveness review.

## Try it in 60 seconds

**Hosted app:** [TraceLens on Railway](https://tracelens-frontend-production.up.railway.app)

1. Register an account and create a dedicated synthetic organization/project.
2. Open an incident from the Orders API E2E Lab scenario and inspect its evidence.
3. Run the investigation; review the Lead, Blind Challenger and Falsification Challenger findings.
4. Resolve the incident with an engineer-confirmed cause, remediation, outcome and lesson.
5. In Memory Explorer, inspect the outcome's Hindsight retention state.
6. Open a later related incident in the same project. Run a new investigation and inspect the recalled experience and its source.
7. Review the deterministic verifier's verdict against the current architecture.

There are no shared judge credentials or pre-seeded public accounts in the repository. Use synthetic data only. A provider-backed memory demonstration requires a configured Hindsight account and a non-empty recall; the guide explains the checks to perform.

## Architecture and implementation

TraceLens is implemented as a multi-tenant platform, not a single prompt wrapper.

| Layer | Implementation |
|---|---|
| Frontend | React, TypeScript, Vite, Base UI and Tailwind CSS |
| API and authorization | Python, FastAPI, Pydantic, authenticated organization/project scope |
| Investigation | Stateful LangGraph workflow: Lead, Blind Challenger, Falsification Challenger and deterministic arbitration |
| Durable state | PostgreSQL, SQLAlchemy 2, psycopg 3 and Alembic migrations |
| Background work | PostgreSQL-backed investigation and retention jobs, leases and retry scheduling |
| Operational memory | Hindsight Cloud REST adapter plus scoped PostgreSQL full-text fallback |
| Temporal verification | Append-only bi-temporal architecture ledger, typed remediation assumptions and deterministic evidence verifier |
| Observability | OpenTelemetry OTLP/HTTP traces, metrics and logs; alerts and bounded analytics |
| Quality and deployment | Pytest, Ruff, Vitest, TypeScript/Vite build, GitHub Actions, Docker and Railway |

**Read the full technical design:** [Architecture](docs/ARCHITECTURE.md) · [Operational memory](docs/OPERATIONAL_MEMORY.md) · [Implementation/API reference](docs/REFERENCE.md).

## Run locally

<details>
<summary><strong>Backend, PostgreSQL and worker</strong></summary>

Requirements: Python 3.10+ (Python 3.12 recommended), Docker Compose and PostgreSQL.

```bash
git clone https://github.com/haritejameesala/Tracelens_AI.git
cd Tracelens_AI
docker compose up -d postgres

python -m venv .venv
source .venv/bin/activate       # Windows: .venv\Scripts\Activate.ps1
pip install -e ".[dev]"
cp .env.example .env
```

Set a unique `AUTH_SECRET` in `.env`, then run:

```bash
python -m alembic upgrade head
uvicorn backend.main:app --reload
```

In a second terminal, activate the same environment and run:

```bash
python -m backend.worker
```

API: [localhost:8000](http://localhost:8000) · Swagger: [localhost:8000/docs](http://localhost:8000/docs)

</details>

<details>
<summary><strong>Frontend and optional providers</strong></summary>

```bash
cd frontend
npm ci
npm run dev
```

Open [localhost:5173](http://localhost:5173). Configure optional integrations in the backend `.env` and restart the API and worker:

```env
HINDSIGHT_API_KEY=your_hindsight_api_key
HINDSIGHT_BASE_URL=https://api.hindsight.vectorize.io
GROQ_API_KEY=your_groq_api_key
```

Without Hindsight, PostgreSQL experience retrieval remains available. Without Groq, evidence-only investigation remains available. See [.env.example](.env.example).

</details>

## Team

| Member | Role |
|---|---|
| **Mithun Sai** | Team Lead |
| Giridhar | Team Member |
| Hariteja Meesala | Team Member |
| Vignesh | Team Member |

## Project documentation

- [Architecture and workflow](docs/ARCHITECTURE.md)
- [Operational memory, retention, Critic and effectiveness](docs/OPERATIONAL_MEMORY.md)
- [Hindsight provider demonstration](docs/HINDSIGHT_DEMO.md)
- [Screenshots and demo walkthrough](docs/DEMO_WALKTHROUGH.md)
- [API, source map, repository layout and evaluation](docs/REFERENCE.md)
- [Security](docs/SECURITY.md)
- [Telemetry provider trust](docs/TELEMETRY_PROVIDER_TRUST.md)
- [Observability analytics](docs/OBSERVABILITY_ANALYTICS.md)
- [Testing](docs/TESTING.md)
- [Synthetic E2E Lab](examples/tracelens-e2e-lab/README.md)

---

<p align="center"><strong>TraceLens — remember what worked. Challenge what changed. Verify before you trust the fix.</strong></p>
