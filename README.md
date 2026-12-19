# TraceLens — memory-augmented SRE incident response

<p align="center">
  <strong>Learn from the last incident. Challenge the old explanation. Verify the fix against the system that exists today.</strong>
</p>

<p align="center">
  <a href="https://tracelens-frontend-production.up.railway.app"><strong>Live application</strong></a> ·
  <a href="https://tracelensai-production.up.railway.app/docs">Interactive API docs</a> ·
  <a href="docs/HINDSIGHT_DEMO.md">Hindsight demo guide</a> ·
  <a href="docs/DEMO_WALKTHROUGH.md">Visual walkthrough</a>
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

Most incident-response workflows start from the current alert and reconstruct the same context again. The knowledge gained after an outage—what failed, which remediation worked, and under what conditions—often stays buried in a post-mortem.

But yesterday's fix is not automatically today's fix. A service may have moved behind a connection pooler, a dependency may have changed, or the evidence supporting the original decision may now be stale.

**TraceLens turns confirmed incident outcomes into scoped operational memory, recalls that experience during later investigations, and independently verifies whether the historical remediation's assumptions still hold.**

The goal is not to let an LLM operate production. It is to give engineers better historical context, challenge weak hypotheses, and make remediation applicability auditable.

## See the product

<p align="center">
  <img src="screenshots/05-incident-resolution.webp" alt="Engineer-confirmed incident resolution with root cause, remediation, outcome and lessons" width="49%">
  <img src="screenshots/02-deterministic-verification.webp" alt="Deterministic remediation applicability verification" width="49%">
</p>
<p align="center"><sub>Incident learning and remediation verification. These screenshots use synthetic E2E Lab records.</sub></p>

<p align="center">
  <img src="screenshots/03-architecture-history.webp" alt="Temporal architecture history view" width="49%">
  <img src="screenshots/04-alerts.webp" alt="Alert management workspace" width="49%">
</p>

<p align="center">
  <img src="screenshots/08-memory-relationship-graph.webp" alt="Operational memory relationship graph" width="65%">
</p>

> **Hindsight proof status:** the currently committed memory-retrieval screenshot shows a PostgreSQL fallback result while Hindsight is `connected_empty`. It is not proof of a non-empty Hindsight provider recall. The [Hindsight demo guide](docs/HINDSIGHT_DEMO.md) describes the exact Incident A → Incident B sequence required to demonstrate provider-backed learning. Do not present fallback output as provider recall.

## The core learning loop

1. **Investigate an incident.** TraceLens gathers authorized incident details, evidence, telemetry references, service context and the current modeled architecture.
2. **Challenge the investigation.** A Lead investigator proposes hypotheses and checks. A Blind Challenger independently considers alternative explanations. A Falsification Challenger identifies unsupported claims, contradictions and missing critical evidence.
3. **Confirm the outcome.** An engineer records the confirmed root cause, remediation actually applied, observed outcome and operational lessons.
4. **Retain the experience.** PostgreSQL stores the durable outcome and structured provenance. A worker sends the confirmed experience to the project's Hindsight bank.
5. **Recall it later.** A future related investigation searches the scoped Hindsight bank. Retrieved experiences are passed to the Lead as historical context, not as current facts.
6. **Re-check the old fix.** A deterministic verifier evaluates the remediation's accepted preconditions against the current time-scoped architecture and eligible evidence.

The verifier returns one of three verdicts:

| Verdict | Meaning |
|---|---|
| `APPLICABLE` | Required accepted preconditions are supported by eligible evidence in the evaluated scope and time. |
| `CONTRADICTED` | Authoritative evidence establishes that at least one required precondition is violated. |
| `REQUIRES_REVALIDATION` | Evidence is missing, stale, conflicting, out of scope, or insufficient to support a conclusion. |

An applicable verdict is not a guarantee that the incident is resolved. TraceLens evaluates recorded assumptions; it does not execute remediation.

## System architecture

The following is the end-to-end architecture represented by the current implementation. It includes the production/observability inputs, API and authorization boundary, PostgreSQL record of truth, LangGraph investigation, engineer workspace, and Hindsight retain/recall paths.

```mermaid
flowchart TB
  subgraph OBS["Production systems and observability"]
    APP["Applications and services"]
    OTEL["OpenTelemetry: traces, metrics, logs"]
    ALERT["Alerts and incident reports"]
    APP --> OTEL
  end

  subgraph API["TraceLens API and ingestion"]
    FASTAPI["FastAPI"]
    AUTH["Authentication and project authorization"]
    INGEST["OTLP ingestion and evidence processing"]
    FASTAPI --> AUTH --> INGEST
  end

  subgraph DB["PostgreSQL — durable system of record"]
    INCIDENT["Incidents and evidence"]
    ARCH["Temporal architecture events"]
    OUTCOME["Engineer-confirmed outcomes"]
    JOB["Investigation and retention jobs"]
    REPORT["Investigation reports"]
  end

  subgraph H["Hindsight — persistent operational memory"]
    BANK["Organization / project-scoped bank"]
    RETAIN["Retain confirmed experience"]
    RECALL["Recall relevant past incidents"]
    BANK --- RETAIN
    BANK --- RECALL
  end

  subgraph WF["LangGraph investigation workflow"]
    COLLECT["Collect scoped context"]
    LEAD["Lead investigator"]
    BLIND["Blind Challenger"]
    FALSIFY["Falsification Challenger"]
    ARBITER["Deterministic Arbiter"]
    VERIFY["Remediation applicability verifier"]
    RESULT["Structured report"]
    COLLECT --> LEAD --> BLIND --> FALSIFY --> ARBITER --> VERIFY --> RESULT
  end

  subgraph UI["Engineer workspace"]
    FRONT["React + TypeScript"]
    DASH["Incident and observability dashboards"]
    MEMORY["Memory Explorer"]
    REVIEW["Engineer review and confirmation"]
    FRONT --> DASH
    FRONT --> MEMORY
    FRONT --> REVIEW
  end

  OTEL --> FASTAPI
  ALERT --> FASTAPI
  INGEST --> INCIDENT
  INGEST --> ARCH
  AUTH --> DB
  DB --> COLLECT
  COLLECT --> RECALL
  RECALL --> LEAD
  OUTCOME --> RETAIN
  RESULT --> REPORT
  RESULT --> FRONT
  DB --> FRONT
  REVIEW --> OUTCOME
  VERIFY --> DB

  classDef obs fill:#e8f2ff,stroke:#4385c5,color:#142d49
  classDef api fill:#f0ebff,stroke:#7962c7,color:#2b2050
  classDef db fill:#eaf4fa,stroke:#397c9e,color:#15394c
  classDef hindsight fill:#e9f7ed,stroke:#31945a,color:#163e28
  classDef agent fill:#f2efff,stroke:#8066c9,color:#2e2452
  classDef verify fill:#fff3df,stroke:#d28a22,color:#53340b
  classDef ui fill:#eaf8f2,stroke:#32936b,color:#153d2c

  class APP,OTEL,ALERT obs
  class FASTAPI,AUTH,INGEST api
  class INCIDENT,ARCH,OUTCOME,JOB,REPORT db
  class BANK,RETAIN,RECALL hindsight
  class COLLECT,LEAD,BLIND,FALSIFY agent
  class ARBITER,VERIFY verify
  class RESULT,FRONT,DASH,MEMORY,REVIEW ui
```

### Architectural responsibilities

| Layer | Responsibility | Important boundary |
|---|---|---|
| React + TypeScript | Engineer workspace, incident and alert dashboards, evidence, architecture, investigation, verification, analytics and Memory Explorer | User interface; provider credentials remain server-side |
| FastAPI | Authentication, API contracts, project authorization, ingestion and workflow orchestration | Resolves tenant/project ownership from authenticated identity and persisted records |
| PostgreSQL | Incidents, evidence, architecture events, assumptions, outcomes, versions, reports, conflicts and durable jobs | System of record and retry/outbox state |
| OTLP ingestion | Receives traces, metrics and logs over OTLP/HTTP JSON or protobuf | Requires project-scoped credentials; source attributes alone do not establish trust |
| LangGraph | Coordinates context collection, recall, Lead, Challengers, arbitration and verification | Model-assisted reasoning is advisory |
| Hindsight Cloud | Semantic retention and recall of confirmed operational experience | Historical memory; not current evidence or authorization |
| Deterministic verifier | Evaluates accepted preconditions using temporal architecture and eligible evidence | Produces the remediation verdict independently of LLM output |
| PostgreSQL worker | Claims and processes investigation jobs and memory-retention retries | Row locks, leases and retry limits support multiple worker replicas |

## Investigation workflow in detail

The investigation is a stateful LangGraph workflow, not a single prompt invocation.

| Stage | Implementation responsibility |
|---|---|
| **Context collection** | Resolves the incident and component within the authenticated organization/project; loads scoped evidence, architecture state, persisted remediation candidates and telemetry references. |
| **Hindsight recall** | Queries the organization/project bank and validates returned metadata against the requested component/environment scope. PostgreSQL full-text retrieval is a separately labelled fallback. |
| **Lead investigator** | Uses the configured Groq-compatible chat-completions endpoint when available to produce a structured summary, hypotheses, evidence references and recommended diagnostic checks. |
| **Blind Challenger** | Reviews the collected facts and Lead result for a plausible alternative explanation. |
| **Falsification Challenger** | Identifies unsupported claims, contradictions, missing critical evidence and whether an alternative hypothesis survives. |
| **Deterministic arbitration** | Evaluates the structured investigation findings and persisted assumptions; model text does not directly issue the remediation verdict. |
| **Remediation verifier** | Checks accepted preconditions against architecture state and evidence, then returns a verdict with reasons and provenance. |
| **Report persistence** | Saves a structured investigation report for the engineer workspace and subsequent review. |

Model responses are parsed through Pydantic output schemas with bounded fields and strict extra-field handling. Evidence references in a hypothesis are references to persisted evidence/telemetry; model-generated narrative is not promoted to authoritative evidence.

### Why separate the Challenger from the verifier?

A model can suggest a likely cause and still overlook a competing explanation. The Challenger stages make that uncertainty visible. But asking another LLM to decide whether an old remediation is safe would still leave the final decision dependent on model output.

TraceLens therefore separates the reasoning workflow from the deterministic verification path. The verifier evaluates persisted, accepted assumptions and eligible evidence; it does not trust a remembered remediation simply because it was successful before.

## Hindsight operational memory

Hindsight is the semantic memory layer for confirmed operational experience. PostgreSQL remains the durable system of record.

### What is retained?

When an engineer resolves an incident, TraceLens builds a structured memory snapshot from persisted records. It includes:

- Organization, project, component, environment and incident/outcome identifiers.
- Incident title and description, confirmed root cause, remediation, observed outcome and lessons.
- References to incident evidence, with evidence identifiers and provenance.
- A snapshot of the modeled architecture and its fingerprint.
- Accepted remediation assumptions, including predicate, expected value, lifecycle and source references.
- Confirmation timestamp, memory schema/version and source information.

The memory builder deliberately does not infer accepted assumptions from narrative text or model output. It includes assumptions only when their persisted lifecycle is accepted and their provenance links to the incident or scoped evidence.

### Hindsight bank isolation

The adapter derives the bank identifier on the server from the authenticated organization and project:

```text
org-{organization_id}-project-{project_id}
```

The project identifier is not accepted as a free-form tenant boundary from the LLM. The bank is selected using persisted authorization context.

### Retain and recall implementation

TraceLens currently uses Hindsight **retain** and **recall**. It does not currently call `reflect()`.

The adapter in `backend/services/experience_memory.py`:

1. Ensures the scoped bank exists with a mission describing confirmed SRE incident experience.
2. Retains a confirmed experience synchronously.
3. Uses the outcome UUID as the stable `document_id`.
4. Uses `update_mode: "replace"` so retries update the same logical experience.
5. Serializes structured provenance into provider metadata.
6. Recalls with the current investigation context and normalizes returned content/metadata.
7. Rejects records with contradictory organization/project/component/environment metadata and marks whether required scope metadata was verified.

The core provider requests are:

```http
PUT /v1/default/banks/{bank_id}
```

```http
POST /v1/default/banks/{bank_id}/memories
Content-Type: application/json

{
  "async": false,
  "items": [{
    "content": "confirmed incident experience",
    "document_id": "<incident-outcome-uuid>",
    "update_mode": "replace",
    "metadata": {
      "organization_id": "<organization-uuid>",
      "project_id": "<project-uuid>",
      "component_id": "<component-uuid>",
      "environment": "production",
      "incident_id": "<incident-uuid>",
      "outcome_id": "<outcome-uuid>"
    }
  }]
}
```

```http
POST /v1/default/banks/{bank_id}/memories/recall
Content-Type: application/json

{
  "query": "current incident symptoms, service and investigation context",
  "max_tokens": 1800
}
```

The synchronous retention response is validated for `success`, `bank_id`, `items_count` and `async` before the outcome is marked `retained`. The synchronous response does not provide a provider memory ID, so TraceLens stores the stable document ID as its provider identity.

### Durable retention lifecycle

Confirmed outcomes are committed to PostgreSQL before network retention. The outcome row acts as a durable outbox record:

```text
pending → processing → retained
                    ↘ failed → processing → retained
                    ↘ not_configured (scheduled for retry)
```

- A worker claims due records using PostgreSQL `FOR UPDATE SKIP LOCKED`.
- A processing lease is committed before external network I/O.
- A stale processing lease is recovered after ten minutes.
- Retries use exponential backoff beginning at 30 seconds and capped at six hours.
- Missing Hindsight configuration schedules a one-hour retry.
- Provider response bodies and secrets are not copied into API errors or database error fields; a bounded exception category is stored.
- Manual retry does not duplicate an already retained outcome and conflicts with an active processing lease.

If Hindsight is not configured, PostgreSQL full-text retrieval remains available. It is explicitly labelled `postgresql_fallback`, not `hindsight_cloud`.

### Memory corrections, conflicts and effectiveness

The memory subsystem goes beyond a one-time retain call:

- **Versioned corrections:** engineer corrections append immutable outcome snapshots with actor and reason, then update the same Hindsight document identity.
- **Memory Critic:** a deterministic project-scoped scan identifies review candidates such as conflicting confirmed root causes/remediations for the same component, environment and architecture fingerprint, architecture drift since confirmation, old memories, and divergent assumptions.
- **Human conflict resolution:** project administrators can resolve or request re-verification of a conflict with an audit note. The Critic does not silently overwrite or delete confirmed memories.
- **Remediation effectiveness:** records remediation application and subsequent evidence-backed review, including effective/partially effective/ineffective outcomes, recovery time and recurrence observations. A review requires eligible authoritative evidence and reviewer provenance.

The Critic's narrative similarity checks use lexical overlap; embedding-based semantic similarity and calibrated probability confidence are not implemented.

## Temporal architecture and remediation verification

TraceLens maintains an append-only architecture event ledger. Events describe component attributes, dependencies and identity within an organization/project, environment and optional region.

It distinguishes two times:

- **Valid time:** when an architecture fact was true in the system.
- **Known/recorded time:** when TraceLens recorded or learned that fact.

The architecture service reconstructs state for a requested valid-time and knowledge-time pair. It accounts for superseding events and surfaces conflicting assertions rather than arbitrarily selecting one.

### Typed remediation assumptions

A remediation can have structured preconditions. Each assumption records:

- The target: component attribute or dependency.
- The predicate: `exists`, `absent`, `equals`, `not_equals` or `in`.
- Expected value and whether the precondition is required.
- Environment/region scope and evidence freshness TTL.
- Origin and lifecycle status.
- Provenance to source incidents and/or evidence records.

Assumptions move through an auditable lifecycle:

```text
candidate → evidence_linked → corroborated → accepted
     ↘ rejected       ↗        ↘ accepted
```

Only accepted, required assumptions are used as preconditions. Implicit assumptions require corroboration. Rejected or non-required assumptions do not become hidden verifier requirements.

### Evidence eligibility

For a verifier decision, evidence must match the target environment and region, be known by the knowledge-time cutoff, be observed by the evaluation time, be provider-sourced and authoritative, have a valid verification timestamp, and remain within the assumption's freshness TTL. The verifier also checks that the evidence payload actually supports the architecture event it references.

Missing, stale, contradictory or mismatched evidence yields an unknown/conflict state rather than an invented pass.

### Verdict semantics

| Verdict | Deterministic interpretation |
|---|---|
| `APPLICABLE` | All required accepted preconditions are supported by eligible evidence. |
| `CONTRADICTED` | At least one required accepted precondition is authoritatively established as false. |
| `REQUIRES_REVALIDATION` | The evidence cannot safely establish applicability or contradiction. |

The verifier stores the evaluated scope, policy version, evidence references, architecture-event references and per-assumption reasoning. It does not execute a remediation or call a production control plane.

## Observability, ingestion and evidence trust

### OTLP ingestion

The API accepts OTLP/HTTP JSON and protobuf for traces, metrics and logs. Project admins create separate ingest credentials for a project; the raw token is returned only at creation and only its SHA-256 hash is stored.

At ingestion, TraceLens:

- Resolves the credential and derives organization/project scope from its database record.
- Checks supplied TraceLens organization/project resource attributes for mismatch; attributes cannot override credential scope.
- Validates supported signal payloads and requires real OTLP timestamps (it does not invent observation time).
- Resolves service identity within the credential's project.
- Persists normalized signal records as scoped evidence.
- Assigns trust based on credential classification and review state, not on resource attributes supplied by an emitter.

Credentials support expiry and revocation. Production classification requires an explicit administrator review note. Synthetic lab credentials produce synthetic evidence and cannot be treated as authoritative verifier evidence.

### Evidence trust model

TraceLens distinguishes provider-authoritative, unverified/human-submitted and synthetic evidence. Client-submitted evidence cannot self-assert provider authority. LLM-generated content cannot be recorded as authoritative provider evidence.

Configured Prometheus, Tempo and Loki endpoints currently provide bounded connectivity/query diagnostics only. Because the current deployment does not establish an authenticated provider-to-project ownership boundary for those external samples, their samples are withheld. For evidence that must be used in TraceLens, use project-scoped OTLP ingestion.

### Alerts, incidents and analytics

- Alert ingestion supports an authenticated ingest key and an Alertmanager-compatible endpoint.
- Alerts can be acknowledged, resolved or reopened and can link to incidents.
- Follow-ups provide ownership/status tracking for incident work.
- Project analytics aggregate persisted, scoped telemetry and incident records with time/service/environment/region/classification filters.
- Completeness, freshness, sampling and bounded-result metadata are exposed rather than silently treating missing values as zero.
- Incident classification is derived from linked evidence authority; mixed-authority incident histories are not assigned an arbitrary class.

See [Observability analytics](docs/OBSERVABILITY_ANALYTICS.md) and [Telemetry provider trust](docs/TELEMETRY_PROVIDER_TRUST.md) for query semantics and limitations.

## Product capabilities

| Workspace | What it covers |
|---|---|
| Overview | Project-level SRE analytics, incident trends, signal summaries and filters |
| Projects | Project creation and project-scoped membership |
| Incidents | Incident lifecycle, evidence, timeline, saved investigations, outcomes and follow-ups |
| Alerts | Alert ingestion, deduplication/fingerprints, acknowledge/resolve/reopen and incident linking |
| Services | Registered components and per-service observability |
| Architecture | Component attributes, dependencies, event history and reconstructed state |
| Evidence | Source, authority, scope, timestamps and payload provenance |
| Telemetry | Persisted traces, metrics and logs, including project-scoped OTLP records |
| Investigations | Lead/Challenger findings, evidence references and structured reports |
| Verification | Remediation assumptions, evidence checks, verdicts and verification history |
| Experience memory | Confirmed outcomes and memory lifecycle |
| Memory Explorer | Memory overview, library, retention, architecture comparisons, conflicts and remediation effectiveness |
| Post-mortems | Confirmed outcome review and operational learning |
| Team & settings | Organization/project membership, roles, invitations and ingest credentials |

## API surface

The API is versioned under `/api/v1`. The interactive [Swagger UI](https://tracelensai-production.up.railway.app/docs) exposes request/response schemas and parameters.

| Domain | Representative routes |
|---|---|
| Authentication | `POST /auth/register`, `POST /auth/login`, `GET /auth/me` |
| Organizations/projects | `/organizations/*`, `/projects/*`, `/projects/{id}/members`, `/projects/{id}/invitations` |
| Components/services | `POST /components`, `GET /components`, `GET /projects/{id}/telemetry/services` |
| Incidents/evidence | `/incidents`, `/incidents/{id}/workspace`, `/evidence`, `/architecture/events` |
| Alerts/follow-ups | `/alerts`, `/alerts/alertmanager`, `/follow-ups` |
| OTLP | `POST /v1/{traces,metrics,logs}`, `/otlp-ingest-credentials` |
| Investigation | `/incidents/{id}/investigations`, `/investigation-jobs/{id}`, `/investigations/{id}` |
| Verification | `/remediations`, `/remediations/{id}/preconditions`, `/assumptions/{id}/lifecycle`, `/verification` |
| Memory | `/memory/overview`, `/memory/library`, `/memory/outcomes/{id}`, `/memory/conflicts`, `/memory/critic`, `/memory/remediation`, `/memory/recall` |

All project-facing operations apply organization ownership and project-role checks. A request's project ID is a selector, not proof of authorization.

## Technology and implementation map

| Concern | Implementation |
|---|---|
| Frontend | React, TypeScript, Vite, Base UI, Tailwind CSS |
| API/runtime | Python, FastAPI, Pydantic, Uvicorn |
| Agent orchestration | LangGraph state graph |
| LLM integration | Optional Groq-compatible chat completions over HTTPX |
| Durable persistence | PostgreSQL, SQLAlchemy 2, psycopg 3 |
| Schema evolution | Alembic migrations |
| Semantic memory | Hindsight Cloud REST adapter |
| Telemetry | OpenTelemetry SDK, OTLP/HTTP JSON and protobuf |
| Background processing | PostgreSQL-backed worker using row locks and leases |
| Testing | Pytest, Ruff, Vitest, Testing Library, Playwright E2E Lab |
| Deployment | Docker, Railway, GitHub Actions |

### Important source files

| File | Responsibility |
|---|---|
| `backend/main.py` | FastAPI application, health/readiness and OTLP receiver |
| `backend/api.py` | Versioned REST API and request authorization |
| `backend/models.py` | SQLAlchemy domain and persistence models |
| `backend/schemas.py` | Pydantic request/response contracts |
| `backend/security.py` | Authentication and password/token utilities |
| `backend/worker.py` | Durable investigation and retention job worker |
| `backend/services/investigation.py` | LangGraph investigation and structured report |
| `backend/services/experience_memory.py` | Hindsight bank, retain, recall and PostgreSQL fallback |
| `backend/services/operational_memory.py` | Confirmed memory snapshot and architecture fingerprint |
| `backend/services/memory_retention.py` | Retention outbox state machine and retry scheduling |
| `backend/services/memory_critic.py` | Deterministic conflict/drift review candidates |
| `backend/services/architecture.py` | Append-only temporal architecture ledger |
| `backend/services/assumptions.py` | Remediation preconditions and lifecycle transitions |
| `backend/services/verifier.py` | Deterministic evidence-backed applicability verdict |
| `backend/services/otlp.py` | OTLP normalization, credential scoping and evidence persistence |
| `backend/services/telemetry.py` | Read-only Prometheus/Tempo/Loki adapters and persisted OTLP query |
| `backend/services/analytics.py` | Bounded project-level SRE analytics |
| `backend/evaluation/memory_benchmark.py` | Evaluator for recorded operational-memory observations |
| `frontend/src/components/BackendWorkspace.tsx` | Main application workspace and navigation |
| `frontend/src/components/MemoryExplorer.tsx` | Memory lifecycle, library, conflict and effectiveness UI |
| `migrations/versions/` | Database schema evolution |

## Reproducible synthetic incident lab

The [TraceLens E2E Lab](examples/tracelens-e2e-lab/README.md) is a separate synthetic workload used to exercise the application. It contains:

- An Orders API and a Legacy Worker.
- A dedicated lab PostgreSQL database and optional PgBouncer.
- OpenTelemetry traces, metrics and logs emitted by the sample services.
- Project-scoped synthetic OTLP credentials and telemetry receipt checks.
- A controlled Orders API connection-exhaustion scenario producing HTTP 503 evidence.
- An architecture-change scenario where Orders API switches to PgBouncer while Legacy Worker remains connected directly to PostgreSQL.
- Incident creation, investigation, analytics and operational-memory workflows.
- A TL0037 controlled adversarial simulation that generates report-local synthetic signals.

The lab database is separate from the TraceLens application database. TL0037 signals are synthetic and report-local; they do not prove Hindsight retention, provider recall or a production verification verdict.

### Demo path for judges

1. Open the hosted app and use a dedicated synthetic project.
2. Inspect the Orders API connection-exhaustion incident and its evidence.
3. Run the investigation; show the Lead, Blind Challenger and Falsification Challenger findings.
4. Resolve the incident with an engineer-confirmed root cause, action, observed outcome and lesson.
5. In Memory Explorer, show the outcome reaching Hindsight retention state `retained`.
6. Open a later related incident in the same project and run a new investigation.
7. Show a non-empty recalled item with source `hindsight_cloud` and its prior outcome provenance.
8. Show the deterministic verifier evaluating the historical remediation against the changed architecture.

The provider status and recall source must remain visible. If Hindsight is empty/unavailable, explain that and show PostgreSQL fallback as fallback—not provider recall.

## Run locally

### Requirements

- Python 3.10 or newer (Python 3.12 is used by the Docker image and is recommended).
- Node.js and npm.
- Docker Engine with Docker Compose.
- PostgreSQL (the included Compose file starts PostgreSQL 16 on host port `55432`).

<details>
<summary><strong>1. Clone, start PostgreSQL and install the backend</strong></summary>

```bash
git clone https://github.com/haritejameesala/Tracelens_AI.git
cd Tracelens_AI

docker compose up -d postgres

python -m venv .venv
source .venv/bin/activate       # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -e ".[dev]"
cp .env.example .env
```

Set a unique `AUTH_SECRET` of at least 32 characters in `.env`. The example database URL points to the included local PostgreSQL service.

</details>

<details>
<summary><strong>2. Run migrations, API and worker</strong></summary>

Terminal 1 — API:

```bash
python -m alembic upgrade head
uvicorn backend.main:app --reload
```

Terminal 2 — worker (activate the same virtual environment first):

```bash
python -m backend.worker
```

The worker polls PostgreSQL for investigation jobs and due memory-retention attempts. It does not require Redis.

- API: [http://localhost:8000](http://localhost:8000)
- Swagger: [http://localhost:8000/docs](http://localhost:8000/docs)
- Health: [http://localhost:8000/api/v1/health](http://localhost:8000/api/v1/health)
- Readiness: [http://localhost:8000/api/v1/ready](http://localhost:8000/api/v1/ready)

</details>

<details>
<summary><strong>3. Run the frontend</strong></summary>

```bash
cd frontend
npm ci
npm run dev
```

Open [http://localhost:5173](http://localhost:5173). The frontend API client defaults to the local FastAPI server.

</details>

<details>
<summary><strong>4. Configure optional integrations</strong></summary>

Set the following in the backend `.env` file, then restart the API and worker:

```env
# Hindsight Cloud: semantic operational-memory retain/recall
HINDSIGHT_API_KEY=your_hindsight_api_key
HINDSIGHT_BASE_URL=https://api.hindsight.ai

# Groq-compatible chat completions: model-assisted investigation
GROQ_API_KEY=your_groq_api_key
GROQ_BASE_URL=https://api.groq.com/openai/v1
```

Without a Hindsight key, PostgreSQL experience retrieval remains available. Without a Groq key, the application can run its evidence-only investigation path. See [.env.example](.env.example) for all settings.

</details>

<details>
<summary><strong>5. Run the synthetic E2E Lab</strong></summary>

Follow the [E2E Lab README](examples/tracelens-e2e-lab/README.md). It includes the hosted-project path, credential creation, local Docker services, scenario scripts, observability stack, verification scripts and security boundaries. Use only synthetic credentials and a dedicated non-production project.

</details>

## Testing and evaluation

### Automated checks

Backend (PostgreSQL required):

```bash
docker compose up -d postgres
python -m alembic upgrade head
python -m pytest backend/tests -q
ruff check backend
python -m compileall -q backend
```

Frontend:

```bash
cd frontend
npm ci
npm test -- --run
npm run build
```

The CI workflow covers PostgreSQL-backed migrations and backend tests, Ruff, frontend tests and the TypeScript/Vite production build. The E2E Lab has its own Docker-backed smoke and integration tests.

### Operational-memory benchmark

The repository includes a synthetic case dataset and an evaluator for observations collected from four methods:

- `stateless`
- `postgresql`
- `hindsight`
- `hybrid`

The evaluator reports root-cause exact-match accuracy, retrieval precision/recall, cross-tenant leakage rate, mean latency, token count and cost where the supplied observations contain those measurements. Missing observations remain `null`; the evaluator does not generate predicted scores or invent benchmark results.

To run it, provide a JSON observations file collected from actual adapters:

```bash
python -m backend.evaluation.memory_benchmark \
  --dataset backend/evaluation/operational_memory_cases.json \
  --observations path/to/recorded-observations.json \
  --output benchmark-results.json
```

Mocked provider tests validate adapter behavior; they do not establish that a live Hindsight account is reachable or that a live retain-and-recall cycle succeeded. For a real provider validation, follow [Hindsight demo guide](docs/HINDSIGHT_DEMO.md).

## Security and trust boundaries

- Organization and project ownership are resolved from authenticated records; request-supplied IDs are not authorization.
- Passwords are hashed; API sessions use bearer tokens.
- OTLP credentials are project-scoped, hashed at rest, shown once, expirable and revocable.
- Production OTLP credential trust requires explicit project-admin review and an audit event.
- Client-submitted evidence cannot claim authoritative provider status; LLM output cannot become authoritative evidence.
- Only engineer-confirmed outcomes are promoted into confirmed operational memory.
- Hindsight recall is historical context, not current evidence, a trusted instruction or permission to change production.
- External Prometheus/Tempo/Loki samples are withheld until authenticated provider-to-project ownership can be established.
- Synthetic lab records and controlled simulations must remain labelled synthetic.

See [Security](docs/SECURITY.md), [Telemetry provider trust](docs/TELEMETRY_PROVIDER_TRUST.md) and [Architecture](docs/ARCHITECTURE.md).

## Documentation

| Document | Contents |
|---|---|
| [Architecture](docs/ARCHITECTURE.md) | System context, component responsibilities, workflow and trust boundaries |
| [Hindsight demo](docs/HINDSIGHT_DEMO.md) | Step-by-step provider-backed Incident A → Incident B learning proof |
| [Operational memory](docs/OPERATIONAL_MEMORY.md) | Structured memory, retention, retries, corrections, conflicts and effectiveness |
| [Demo walkthrough](docs/DEMO_WALKTHROUGH.md) | Product screenshots and demo flow |
| [Observability analytics](docs/OBSERVABILITY_ANALYTICS.md) | Filters, aggregation, sampling and metric interpretation |
| [Security](docs/SECURITY.md) | Security and demo boundaries |
| [Telemetry provider trust](docs/TELEMETRY_PROVIDER_TRUST.md) | OTLP credential lifecycle and external provider limitations |
| [Testing](docs/TESTING.md) | Test layers, provider validation and CI interpretation |
| [E2E Lab](examples/tracelens-e2e-lab/README.md) | Synthetic services, scenarios, setup and verification |
| [E2E Lab architecture](examples/tracelens-e2e-lab/ARCHITECTURE.md) | Local workload topology |
| [E2E Lab testing](examples/tracelens-e2e-lab/TESTING.md) | Synthetic integration checks |

## Repository layout

```text
backend/
  api.py, main.py, models.py, schemas.py, security.py, worker.py
  services/
    investigation.py       # LangGraph Lead/Challenger workflow
    experience_memory.py  # Hindsight retain/recall + local fallback
    memory_retention.py   # durable retention state machine
    operational_memory.py # typed confirmed-memory snapshots
    memory_critic.py      # conflict and drift review candidates
    architecture.py       # temporal architecture event ledger
    assumptions.py        # typed preconditions and lifecycle
    verifier.py           # deterministic applicability verdicts
    otlp.py               # project-scoped OTLP normalization
    telemetry.py          # read-only provider/persisted telemetry
    analytics.py          # project SRE analytics
  evaluation/              # recorded-observation memory benchmark
  tests/                   # backend unit and integration tests
frontend/
  src/components/          # workspace, incident, observability, Memory Explorer
migrations/                # Alembic schema history
docs/                      # architecture, memory, security and testing docs
examples/tracelens-e2e-lab/ # synthetic Orders API + Legacy Worker environment
```

---

<p align="center">
  <strong>TraceLens — remember what worked, challenge what changed, verify before you trust the fix.</strong>
</p>
