# TraceLens — an SRE agent that remembers how incidents were fixed

<p align="center">
  <strong>Learn from the last incident. Verify the old fix before trusting it again.</strong>
</p>

<p align="center">
  <a href="https://tracelens-frontend-production.up.railway.app"><strong>Live demo</strong></a> ·
  <a href="https://tracelensai-production.up.railway.app/docs">API docs</a> ·
  <a href="docs/HINDSIGHT_DEMO.md">Hindsight demo guide</a> ·
  <a href="docs/DEMO_WALKTHROUGH.md">Screenshots</a>
</p>

<p align="center">
  <a href="https://github.com/haritejameesala/Tracelens_AI/actions/workflows/ci.yml"><img src="https://github.com/haritejameesala/Tracelens_AI/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/FastAPI-Python-blue" alt="FastAPI">
  <img src="https://img.shields.io/badge/React-TypeScript-3178C6" alt="React">
  <img src="https://img.shields.io/badge/LangGraph-agents-1C3C3C" alt="LangGraph">
  <img src="https://img.shields.io/badge/Hindsight-memory-7C3AED" alt="Hindsight">
  <img src="https://img.shields.io/badge/PostgreSQL-durable%20state-4169E1" alt="PostgreSQL">
</p>

## The problem

Incident tools explain what is happening now. Teams still lose the operational knowledge earned during the last outage.

A fix that worked last month may be unsafe today because dependencies, connection pools or infrastructure have changed. TraceLens carries confirmed incident experience into the next investigation—and checks whether the old fix's assumptions still hold.

## See TraceLens

<p align="center">
  <img src="screenshots/05-incident-resolution.webp" alt="Engineer confirms an incident root cause, remediation, outcome and lessons" width="49%">
  <img src="screenshots/02-deterministic-verification.webp" alt="TraceLens evaluates remediation assumptions against current evidence" width="49%">
</p>
<p align="center"><sub>Engineer-confirmed learning on the left. Evidence-backed remediation verification on the right. Screenshots use synthetic E2E Lab data.</sub></p>

<p align="center">
  <img src="screenshots/tracelens-hindsight-architecture.webp" alt="TraceLens architecture showing operational inputs, API, PostgreSQL, LangGraph investigation, engineer workspace and Hindsight retain and recall" width="820">
</p>

> **Demo note:** the repository does not yet contain a verified before/after recording of a non-empty Hindsight provider recall. The memory-retrieval screenshot currently available shows PostgreSQL fallback with Hindsight `connected_empty`; it is deliberately not presented as provider-recall proof. Follow the [Hindsight demo guide](docs/HINDSIGHT_DEMO.md) to capture the real Incident A → Incident B proof.

## How it works

1. **Investigate:** ingest scoped telemetry and alerts; collect incident evidence and architecture context.
2. **Challenge:** a LangGraph Lead investigator forms hypotheses; Blind and Falsification Challengers test alternatives and unsupported claims.
3. **Confirm:** an engineer records the root cause, remediation, observed outcome and lessons.
4. **Remember:** PostgreSQL durably stores the confirmed outcome; a worker retains it in the project's Hindsight bank.
5. **Recall:** a later related investigation retrieves the historical experience as advisory context.
6. **Verify:** a deterministic verifier checks the old remediation's accepted assumptions against current architecture and eligible evidence.

The verdicts are `APPLICABLE`, `CONTRADICTED` and `REQUIRES_REVALIDATION`. Model output cannot choose the verifier's verdict or authorize production changes.

## How Hindsight is used

TraceLens uses Hindsight **retain** and **recall**. It does not currently call `reflect()`.

- A bank is derived server-side from the authenticated organization and project: `org-{organization_id}-project-{project_id}`.
- Only engineer-confirmed outcomes are retained—not raw alerts or unverified model hypotheses.
- The outcome UUID is the stable `document_id`; writes use `update_mode: "replace"` so retries update the same logical memory.
- Structured metadata carries tenant, project, component, environment, incident, evidence, architecture and confirmation provenance.
- Recall results are checked against the expected scope before they reach the investigation.
- PostgreSQL remains the durable source of truth and provides a clearly labelled local fallback.

The provider adapter's core requests are equivalent to:

```python
# Retain a confirmed outcome in the derived organization/project bank
PUT  /v1/default/banks/{bank_id}

POST /v1/default/banks/{bank_id}/memories
{
  "async": false,
  "items": [{
    "content": confirmed_experience,
    "document_id": str(outcome_id),
    "update_mode": "replace",
    "metadata": structured_provenance
  }]
}

# Recall historical experience for a later investigation
POST /v1/default/banks/{bank_id}/memories/recall
{"query": investigation_context, "max_tokens": 1800}
```

The adapter validates the synchronous retain response before marking an outcome `retained`. If Hindsight is unavailable or returns no matching experience, PostgreSQL fallback remains distinguishable from provider recall. See [Operational memory](docs/OPERATIONAL_MEMORY.md) for the schema, provenance and retry lifecycle.

## Try the demo

**Live app:** [tracelens-frontend-production.up.railway.app](https://tracelens-frontend-production.up.railway.app)

There are no shared demo credentials published in this repository. Register an account and create a synthetic project; do not use production data or secrets.

### 60-second walkthrough

1. Open a synthetic incident in the E2E Lab project and inspect its evidence.
2. Run the investigation and review the Lead and Challenger findings.
3. Resolve it with an engineer-confirmed cause, remediation, observed outcome and lesson.
4. Open Memory Explorer and confirm the Hindsight retention state is `retained`.
5. Open a later related incident and run a fresh investigation.
6. Show a non-empty result with source `hindsight_cloud`, then inspect the verifier's verdict against current architecture.

A successful demo must show the provider status and the recalled outcome's provenance. If the provider is empty or unavailable, say so and show the local fallback as a fallback—not as Hindsight recall.

**Reproducible scenario:** [Hindsight demo guide](docs/HINDSIGHT_DEMO.md) · [E2E Lab setup](examples/tracelens-e2e-lab/README.md)

## Under the hood

| Layer | Technologies |
|---|---|
| Frontend | React, TypeScript, Vite |
| API | Python 3.12, FastAPI, Pydantic |
| Agent workflow | LangGraph |
| Durable state and jobs | PostgreSQL, SQLAlchemy, Alembic |
| Operational memory | Hindsight Cloud adapter + PostgreSQL full-text fallback |
| Telemetry | OpenTelemetry SDK, OTLP/HTTP |
| Tests and CI | Pytest, Ruff, Vitest, TypeScript/Vite build, GitHub Actions |
| Deployment | Docker, Railway |

**Key implementation:** `backend/services/investigation.py`, `experience_memory.py`, `memory_retention.py`, `architecture.py` and `verifier.py`.

## Run locally

<details>
<summary><strong>Backend, PostgreSQL and worker</strong></summary>

Requirements: Python 3.10+, Docker Compose and PostgreSQL.

```bash
git clone https://github.com/haritejameesala/Tracelens_AI.git
cd Tracelens_AI
docker compose up -d postgres

python -m venv .venv
source .venv/bin/activate       # Windows: .venv\Scripts\Activate.ps1
pip install -e ".[dev]"
cp .env.example .env
```

Set a unique `AUTH_SECRET` in `.env`, then:

```bash
python -m alembic upgrade head
uvicorn backend.main:app --reload
```

In a second terminal, activate the same environment and start the worker:

```bash
python -m backend.worker
```

API: [localhost:8000](http://localhost:8000) · Swagger: [localhost:8000/docs](http://localhost:8000/docs)

</details>

<details>
<summary><strong>Frontend</strong></summary>

```bash
cd frontend
npm ci
npm run dev
```

Open [localhost:5173](http://localhost:5173). The frontend API client defaults to `http://localhost:8000`.

</details>

<details>
<summary><strong>Optional integrations</strong></summary>

Add to the backend `.env` and restart the API and worker:

```env
HINDSIGHT_API_KEY=your_hindsight_api_key
HINDSIGHT_BASE_URL=https://api.hindsight.ai
GROQ_API_KEY=your_groq_api_key
```

Hindsight enables provider-backed retain/recall. Without it, local PostgreSQL experience retrieval remains available. Groq enables model-assisted investigation; evidence-only behavior is available without a model key. See [.env.example](.env.example).

</details>

## Tests

```bash
# Backend
python -m pytest
ruff check backend

# Frontend
cd frontend
npm ci
npm test -- --run
npm run build
```

CI runs PostgreSQL-backed migrations and backend tests, Ruff, frontend tests and the TypeScript/Vite production build. Mocked provider tests do not prove live Hindsight connectivity.

## Project docs

- [Hindsight demo: prove the learning loop](docs/HINDSIGHT_DEMO.md)
- [Architecture and design](docs/ARCHITECTURE.md)
- [Operational memory, provenance and retries](docs/OPERATIONAL_MEMORY.md)
- [Security and credentials](docs/SECURITY.md)
- [Telemetry provider trust](docs/TELEMETRY_PROVIDER_TRUST.md)
- [Observability analytics](docs/OBSERVABILITY_ANALYTICS.md)
- [Testing strategy](docs/TESTING.md)
- [Synthetic E2E Lab](examples/tracelens-e2e-lab/README.md)

## Team

Built by the TraceLens project team. Contributions and technical feedback are welcome: [open an issue](https://github.com/haritejameesala/Tracelens_AI/issues).

---

<p align="center"><strong>TraceLens — remember what worked. Verify it still works.</strong></p>
