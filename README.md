# TraceLens

<p align="center">
  <strong>Every incident teaches something. TraceLens makes sure the next incident can use it — without blindly repeating the last fix.</strong>
</p>

<p align="center">
  <a href="https://tracelens-frontend-production.up.railway.app"><strong>Live demo</strong></a> ·
  <a href="https://tracelensai-production.up.railway.app/docs">API</a> ·
  <a href="docs/HINDSIGHT_DEMO.md">Hindsight demo guide</a> ·
  <a href="docs/DEMO_WALKTHROUGH.md">Screenshots</a>
</p>

<p align="center">
  <a href="https://github.com/haritejameesala/Tracelens_AI/actions/workflows/ci.yml"><img src="https://github.com/haritejameesala/Tracelens_AI/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/Python-3.10%2B-blue" alt="Python">
  <img src="https://img.shields.io/badge/FastAPI-API-009688" alt="FastAPI">
  <img src="https://img.shields.io/badge/React-TypeScript-3178C6" alt="React and TypeScript">
  <img src="https://img.shields.io/badge/PostgreSQL-durable%20memory-4169E1" alt="PostgreSQL">
  <img src="https://img.shields.io/badge/LangGraph-agent%20workflow-1C3C3C" alt="LangGraph">
  <img src="https://img.shields.io/badge/Hindsight-semantic%20memory-7C3AED" alt="Hindsight">
</p>

<p align="center">
  <img src="screenshots/tracelens-hindsight-architecture.webp" alt="TraceLens architecture: operational signals enter the API, confirmed outcomes are stored in PostgreSQL and retained in Hindsight, and later incidents recall that experience into a LangGraph investigation" width="760">
</p>

<p align="center"><sub>Observe → investigate → confirm → remember → recall → verify again.</sub></p>

TraceLens is a memory-augmented SRE incident response platform. It combines **Hindsight-backed operational experience** with evidence-scoped investigation and a deterministic check of whether a historical remediation still fits the system that exists today.

An incident response agent should do more than explain the alert in front of it. It should carry forward what engineers learned from previous incidents, retrieve that experience when a related failure happens, and challenge whether the old answer is still safe.

That is the TraceLens loop.

> **Live environment:** the hosted deployment is a demonstration environment. Use synthetic data only; do not submit customer data, production secrets or real production telemetry.

---

## The learning loop

<p align="center">
  <img src="screenshots/08-memory-relationship-graph.webp" alt="TraceLens operational memory relationship graph" width="650">
</p>

### 1. An engineer teaches TraceLens

An investigation is not automatically treated as truth. Once the incident is understood, an engineer confirms the root cause, the remediation actually applied, the observed result and the lessons worth preserving.

TraceLens builds a structured experience from that confirmed outcome: incident and service scope, evidence references, architecture snapshot, accepted assumptions, remediation, result, timestamp and provenance.

### 2. Hindsight makes that experience retrievable

When Hindsight is configured, TraceLens retains the confirmed experience in an organization- and project-scoped bank. The outcome UUID is used as a stable document ID, so retrying a write updates the same logical experience instead of creating duplicates.

The next investigation can recall semantically related operational experiences—even when the new incident is described differently from the original one.

### 3. The next investigation uses history, not hearsay

Recalled experiences are supplied to the Lead investigator as historical context. The Lead develops hypotheses and diagnostic checks from the current incident, evidence, telemetry and architecture. A Blind Challenger looks for an alternative explanation; a Falsification Challenger challenges unsupported claims and missing or contradictory evidence.

### 4. The old fix must still earn its place

TraceLens does not assume that a successful historical remediation remains correct forever. Its deterministic verifier checks the remediation's accepted preconditions against time-scoped architecture and eligible evidence.

<blockquote>
  **The key distinction:** Hindsight answers, “What did we learn last time?” The verifier asks, “Do the assumptions behind that fix still hold now?”
</blockquote>

---

## See it in a real workflow

Use the synthetic Orders API connection-exhaustion scenario in the [TraceLens E2E Lab](examples/tracelens-e2e-lab/README.md).

| Step | What to show |
|---|---|
| **Incident A** | Investigate the first synthetic connection-exhaustion incident. Inspect the evidence and investigation report. |
| **Engineer confirmation** | Resolve the incident with the confirmed cause, action taken, observed outcome and lesson. |
| **Hindsight retention** | Open Memory Explorer / outcome details and confirm the provider-backed retention state. |
| **Incident B** | Create a later, related incident in the same project/service/environment, phrased differently from Incident A. |
| **Hindsight recall** | Run a new investigation and show the earlier confirmed experience returned by Hindsight, including its scope and provenance. |
| **Temporal verification** | Evaluate the historical remediation against the current architecture. Show `APPLICABLE`, `CONTRADICTED` or `REQUIRES_REVALIDATION` and inspect the evidence behind the verdict. |

**What proves the memory loop:** a successful retention state for Incident A, followed by a later investigation whose provider-backed recalled result is tied to that earlier outcome. A memory card, a PostgreSQL fallback result or a connected-but-empty provider response is not proof of Hindsight recall.

The full sequence, setup requirements and screenshots to capture are in the [Hindsight demo guide](docs/HINDSIGHT_DEMO.md).

---

## What is technically different

### Hindsight is operational memory, not a document search box

TraceLens retains engineer-confirmed incident experiences rather than promoting every alert, model response or unverified hypothesis into memory.

A retained experience can carry:

- **Incident identity:** organization, project, component, environment and source incident/outcome IDs.
- **What happened:** title, confirmed root cause, symptoms and relevant evidence references.
- **What changed:** remediation, observed outcome and lessons.
- **System context:** architecture fingerprint/snapshot and accepted preconditions with source references.
- **Trust and time:** confirmation timestamp, memory version and provenance.

Hindsight is the semantic retrieval layer. PostgreSQL is the durable record for the confirmed outcome, structured snapshot, versions and retention lifecycle.

### The Hindsight integration

The current adapter in `backend/services/experience_memory.py` uses Hindsight bank setup, synchronous memory retention and semantic recall:

| Operation | TraceLens behavior |
|---|---|
| Bank | Derives a bank identifier from the authenticated organization and project |
| Retain | Sends a confirmed experience with a stable outcome UUID as `document_id`; uses replace/upsert semantics |
| Metadata | Preserves structured scope and provenance in provider metadata |
| Recall | Searches the project bank and validates returned organization/project/component/environment metadata |
| Fallback | Uses PostgreSQL full-text retrieval when Hindsight is absent, empty or unavailable; the source/status remains distinguishable |

**No inflated provider claims:** this implementation uses Hindsight retain and recall. It does not currently call Hindsight `reflect()`. The Hindsight key is optional for local development, but a live Hindsight-backed demo requires a configured, working provider and a non-empty recall.

### Durable learning, even when a provider is unavailable

Confirmed outcomes are saved before network retention. A PostgreSQL-backed worker processes due retention work and records states such as:

- `pending` — waiting for a worker.
- `processing` — a worker owns the retention attempt.
- `retained` — the Hindsight adapter confirmed the write.
- `failed` — the provider/write failed and the outcome is scheduled for retry.
- `not_configured` — no Hindsight credential is configured.

Retries use the same stable document ID, bounded error categories and exponential backoff capped at six hours. PostgreSQL row locks and `SKIP LOCKED` support safe job claiming across worker replicas.

### A multi-stage investigator with a deterministic boundary

The investigation is implemented as a LangGraph state graph:

```mermaid
flowchart TD
  A[Collect scoped incident, evidence, telemetry and architecture] --> B[Recall Hindsight and local experiences]
  B --> C[Lead investigator]
  C --> D[Blind Challenger]
  D --> E[Falsification Challenger]
  E --> F[Deterministic arbitration]
  F --> G[Remediation applicability verifier]
  G --> H[Persist report and provenance]
  H --> I[Engineer reviews and confirms outcome]
  I --> J[Durable retention work → Hindsight]
```

The Lead and Challenger stages assist reasoning. The verifier is a separate deterministic code path; model output cannot directly select its verdict or authorize a production change.

### Temporal remediation verification

TraceLens records architecture changes as events and distinguishes:

- **Valid time:** when an architecture fact was true in the system.
- **Known time:** when TraceLens had recorded or learned that fact.

A remediation's structured preconditions are evaluated against the relevant architecture state and supporting evidence. Evidence scope, authority, verification time, freshness, conflicts and payload consistency matter.

| Verdict | Interpretation |
|---|---|
| `APPLICABLE` | Every required accepted precondition is supported by eligible evidence in the evaluated scope and time. |
| `CONTRADICTED` | At least one required precondition is authoritatively established as violated. |
| `REQUIRES_REVALIDATION` | The evidence is missing, stale, conflicting, out of scope or otherwise insufficient—or there are no accepted required preconditions to evaluate. |

An `APPLICABLE` result is not a guarantee of incident resolution. TraceLens evaluates recorded assumptions; it does not execute remediation.

---

## Product

<p align="center">
  <img src="screenshots/05-incident-resolution.webp" alt="Engineer-confirmed incident resolution workspace" width="48%">
  <img src="screenshots/02-deterministic-verification.webp" alt="Deterministic remediation verification workspace" width="48%">
</p>

<p align="center">
  <img src="screenshots/03-architecture-history.webp" alt="Temporal service architecture history" width="48%">
  <img src="screenshots/04-alerts.webp" alt="Alert management workspace" width="48%">
</p>

The evidence and memory graphs are exploration views over the demo dataset. The screenshots are from the authenticated E2E Lab workspace and contain synthetic records.

---

## Platform capabilities

| Area | Implemented capabilities |
|---|---|
| **Multi-tenancy** | Organizations, projects, roles, memberships, invitations and project-scoped authorization |
| **Incidents** | Incident lifecycle, workspace, evidence, timeline and engineer-confirmed outcome |
| **Observability** | Project-scoped OTLP/HTTP ingestion for traces, metrics and logs; service telemetry and bounded analytics |
| **Alerting** | Alert ingestion, Alertmanager-compatible endpoint, acknowledge/resolve/reopen and follow-ups |
| **Architecture** | Time-versioned component attributes, dependencies, identity and historical state reconstruction |
| **Investigation** | LangGraph Lead, Blind Challenger, Falsification Challenger, arbitration and persisted reports |
| **Memory** | Hindsight retain/recall, PostgreSQL fallback, durable retry lifecycle, memory versions and conflict review |
| **Remediation** | Structured assumptions, lifecycle, deterministic verification, effectiveness review and recurrence observations |
| **Workspace** | Overview, incidents, alerts, services, architecture, evidence, telemetry, investigations, verification, Memory Explorer and analytics |

---

## Architecture

The diagram below is the current system architecture. It shows the two memory directions explicitly: confirmed outcomes flow into Hindsight, and relevant past incidents flow back into later investigations.

<p align="center">
  <img src="screenshots/tracelens-hindsight-architecture.webp" alt="TraceLens system architecture showing production inputs, FastAPI, PostgreSQL, LangGraph investigation, engineer workspace and Hindsight retain/recall" width="820">
</p>

### Stack

| Layer | Implementation |
|---|---|
| Web | React, TypeScript, Vite |
| API | Python, FastAPI, Pydantic |
| Agent orchestration | LangGraph |
| Durable storage and jobs | PostgreSQL, SQLAlchemy, Alembic |
| Semantic operational memory | Hindsight Cloud adapter |
| Telemetry | OpenTelemetry SDK and OTLP/HTTP |
| Model provider | Optional Groq-compatible chat completions |
| Runtime | Docker and Railway |
| Quality | Pytest, Ruff, Vitest, TypeScript build, GitHub Actions |

---

## Run locally

### Requirements

Python 3.10+, Node.js, npm, Docker Compose and PostgreSQL. The root Compose file provides PostgreSQL 16 on host port `55432`.

### 1. Start the database and install the backend

```bash
git clone https://github.com/haritejameesala/Tracelens_AI.git
cd Tracelens_AI

docker compose up -d postgres

python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\Activate.ps1
pip install -e ".[dev]"
cp .env.example .env
```

Set a unique `AUTH_SECRET` (at least 32 characters in production). The example `DATABASE_URL` targets the included local PostgreSQL service.

### 2. Migrate and run the API

```bash
python -m alembic upgrade head
uvicorn backend.main:app --reload
```

API: [http://localhost:8000](http://localhost:8000) · Swagger: [http://localhost:8000/docs](http://localhost:8000/docs)

### 3. Run the worker

In a second terminal with the same virtual environment:

```bash
python -m backend.worker
```

The worker handles queued investigations and due memory-retention retries.

### 4. Run the frontend

```bash
cd frontend
npm ci
npm run dev
```

Open [http://localhost:5173](http://localhost:5173). The frontend API client defaults to `http://localhost:8000`.

Register an organization through the UI, create a project and register a service/component to begin. There are no shared demo credentials in the repository.

### Enable Hindsight

Set these backend variables in `.env`:

```env
HINDSIGHT_API_KEY=your_hindsight_api_key
HINDSIGHT_BASE_URL=https://api.hindsight.ai
```

Restart the API and worker after changing configuration. Without a Hindsight key, the application can still use local PostgreSQL experience retrieval; that fallback is not Hindsight provider recall.

For the optional model-assisted Lead and Challenger stages, configure `GROQ_API_KEY`. Investigation can still operate in evidence-only mode when the model key is absent.

See [.env.example](.env.example) for all supported settings and [Security](docs/SECURITY.md) before exposing a deployment.

---

## Synthetic E2E Lab

The [E2E Lab](examples/tracelens-e2e-lab/README.md) supplies an Orders API, Legacy Worker, dedicated lab database, OpenTelemetry traces/metrics/logs and controlled failure/architecture-change scenarios.

It is a separate synthetic workload, not a production environment. It can exercise:

- OTLP delivery through project-scoped synthetic credentials.
- A controlled connection-exhaustion HTTP 503.
- An Orders API switch to PgBouncer while the Legacy Worker remains direct-to-PostgreSQL.
- Incident creation, evidence review and investigation.
- The TL0037 controlled adversarial simulation.

The TL0037 signals are report-local synthetic data. They are not provider evidence, are not retained in Hindsight and do not establish a production verification verdict.

---

## Tests

Backend:

```bash
python -m pytest
ruff check backend
```

Frontend:

```bash
cd frontend
npm ci
npm test -- --run
npm run build
```

The CI workflow runs PostgreSQL-backed migrations and backend tests, Ruff, frontend tests and a production TypeScript/Vite build. Mocked provider tests validate adapter behavior; they do not prove that an external Hindsight account is reachable or that a live retain-and-recall cycle has succeeded.

---

## Trust boundaries

- Engineer confirmation—not an AI hypothesis—is the boundary for promoting an incident outcome into confirmed operational memory.
- Hindsight recall is historical context, not current evidence or an instruction to apply a fix.
- PostgreSQL is the durable system of record; provider failure does not erase a confirmed outcome.
- OTLP credentials are project-scoped. Evidence authority depends on credential classification and review.
- Configured Prometheus, Tempo and Loki endpoints currently report connectivity separately from data trust. Samples are withheld where provider-side project ownership cannot be established.
- Synthetic lab and simulation data must remain labelled synthetic.
- The hosted demo is not a production environment or a security certification.

---

## Documentation

- [Hindsight learning demo](docs/HINDSIGHT_DEMO.md) — end-to-end retention and later-recall proof.
- [Visual demo walkthrough](docs/DEMO_WALKTHROUGH.md) — screenshots and demonstration sequence.
- [Architecture](docs/ARCHITECTURE.md) — components, workflow and trust boundaries.
- [Operational memory](docs/OPERATIONAL_MEMORY.md) — memory schema, provenance, retries, corrections, conflicts and evaluation.
- [Observability analytics](docs/OBSERVABILITY_ANALYTICS.md) — classifications, aggregation and sampling.
- [Security](docs/SECURITY.md) — credentials and operational safety.
- [Telemetry provider trust](docs/TELEMETRY_PROVIDER_TRUST.md) — OTLP and external provider trust model.
- [Testing](docs/TESTING.md) — test layers and provider validation.
- [E2E Lab](examples/tracelens-e2e-lab/README.md) — synthetic services and scenarios.

---

<p align="center">
  <strong>TraceLens — remember the fix, question the assumptions, improve the next response.</strong>
</p>
