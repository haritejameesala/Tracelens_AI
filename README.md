# TraceLens — Memory-Augmented Incident Response for Production Systems

> **An SRE agent that remembers how incidents were resolved, recalls relevant operational experience with Hindsight, and checks whether yesterday's fix is still safe in today's architecture.**

TraceLens is an evidence-first incident response and operational learning platform. It combines OpenTelemetry signals, temporal service architecture, persistent incident memory, multi-perspective AI investigation and deterministic remediation verification in one workflow.

**The central idea:** incident response should not start from zero every time. When an engineer confirms an incident's root cause, remediation and outcome, TraceLens turns that experience into structured, scoped memory. During a later incident, the agent recalls relevant past experience through **Hindsight**, compares it with current telemetry and architecture, and helps the engineer make a better-informed decision.

Hindsight is a first-class part of TraceLens's learning architecture and the core memory technology used for the hackathon. PostgreSQL remains the durable system of record for confirmed outcomes, provenance and retry state; the local recall path is a resilience fallback, not a replacement for the Hindsight-powered experience.

<p align="center">
  <a href="https://tracelens-frontend-production.up.railway.app"><strong>Live Demo</strong></a> ·
  <a href="https://tracelensai-production.up.railway.app/docs"><strong>API Docs</strong></a> ·
  <a href="docs/DEMO_WALKTHROUGH.md"><strong>Visual Demo Walkthrough</strong></a> ·
  <a href="https://github.com/haritejameesala/Tracelens_AI"><strong>Source Code</strong></a>
</p>

[![CI](https://github.com/haritejameesala/Tracelens_AI/actions/workflows/ci.yml/badge.svg)](https://github.com/haritejameesala/Tracelens_AI/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/Python-3.12+-blue)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-API-009688)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/React-TypeScript-61DAFB)](https://react.dev/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-system%20of%20record-4169E1)](https://www.postgresql.org/)
[![Hindsight](https://img.shields.io/badge/Memory-Hindsight-7C3AED)](https://hindsight.vectorize.io/)
[![LangGraph](https://img.shields.io/badge/Orchestration-LangGraph-1C3C3C)](https://github.com/langchain-ai/langgraph)

> **Demo environment notice:** the hosted links point to the current demonstration deployment. Do not send real customer data, production secrets or live production telemetry to a demo environment.

---

## Product screenshots

The following captures are from the authenticated TraceLens E2E Lab workspace. They show the product UI and synthetic demo records, not production customer data. Image assets are kept in the repository-level `screenshots/` directory so the same paths can be reused in the README and demo documentation.

| Workspace | Screenshot |
|---|---|
| Incidents and resolution workflow | ![Incident resolution workspace](screenshots/05-incident-resolution.webp) |
| Evidence relationships | ![Evidence relationship graph](screenshots/07-evidence-relationship-graph.webp) |
| Memory relationships | ![Memory relationship graph](screenshots/08-memory-relationship-graph.webp) |
| Alert ingestion and active alerts | ![Alerts workspace](screenshots/04-alerts.webp) |
| Temporal service architecture | ![Architecture history workspace](screenshots/03-architecture-history.webp) |
| Deterministic remediation verification | ![Deterministic verification workspace](screenshots/02-deterministic-verification.webp) |
| Experience memory and recall UI | ![Memory retrieval workspace](screenshots/01-memory-retrieval.webp) |

The memory retrieval capture shows a **local PostgreSQL fallback result** while the Hindsight status is `connected_empty`. It demonstrates the UI's fallback and status transparency; it is **not** evidence of a successful Hindsight provider recall. The relationship graphs are visual exploration views over the demo dataset; they are not standalone proof of provider-backed retrieval. All screenshots use synthetic E2E Lab data.

![Evidence relationship visualisation](screenshots/07-evidence-relationship-graph.webp)

*Evidence relationship visualisation from the demo dataset.*

![Memory relationship visualisation](screenshots/08-memory-relationship-graph.webp)

*Memory relationship visualisation from the demo dataset.*

See the [six-stage demo walkthrough](docs/DEMO_WALKTHROUGH.md) for the narrative, evidence boundaries and capture guidance.

---

## The problem

Production incidents repeatedly cost engineering teams time because operational knowledge is scattered across dashboards, tickets, chat threads and post-mortems.

- Engineers investigate similar failures repeatedly because past root causes and fixes are hard to retrieve at the moment they matter.
- A remediation that worked before may no longer be safe after a deployment, dependency, database or network topology change.
- A one-shot LLM can generate a convincing explanation without enough evidence, or confidently repeat an outdated fix.
- Traditional telemetry shows what happened, but rarely preserves the reasoning and verified outcome that should improve the next investigation.

TraceLens addresses this with a **memory-augmented incident response agent**: it learns from engineer-confirmed outcomes, recalls relevant experiences through Hindsight, grounds current investigations in evidence, and independently evaluates whether a previous remediation still applies.

## What happens in TraceLens

1. **Observe:** ingest traces, metrics, logs, alerts and service architecture context.
2. **Investigate:** collect evidence scoped to the incident, project, service, environment and time.
3. **Recall:** query Hindsight for relevant confirmed incident experiences from the same project context.
4. **Challenge:** use independent Lead and Challenger perspectives to test possible explanations.
5. **Verify:** evaluate remediation assumptions against current temporal architecture and trustworthy evidence.
6. **Learn:** when an engineer confirms the outcome, persist a structured experience and retain it in Hindsight for future recall.

This creates a feedback loop: **confirmed incident → persistent memory → relevant recall → better-informed next investigation → confirmed learning.**

## Hindsight is central to the learning loop

TraceLens uses [Hindsight by Vectorize](https://hindsight.vectorize.io/) as its persistent experience memory layer. It is not merely a chat-history store or a decorative integration. The memory unit is a structured, engineer-confirmed operational experience.

### What TraceLens remembers

When an engineer resolves an incident and records its outcome, TraceLens builds a structured memory containing the available, provenance-backed information:

- Incident identity and confirmed title.
- Engineer-confirmed root cause, remediation, outcome and lessons.
- Project, component, environment and incident scope.
- Relevant persisted evidence identifiers.
- Architecture snapshot and fingerprint at the time the experience is recorded.
- Accepted operational assumptions and their source references.
- Available remediation-verification result and provenance.
- Confirmation time and memory version.

Only persisted, engineer-confirmed outcomes form operational memories. Model-generated hypotheses or unconfirmed narratives are not promoted into confirmed learning.

### How Hindsight is used

**1. Retention after resolution**

The confirmed outcome is first stored durably in PostgreSQL. TraceLens then sends the structured experience to a Hindsight bank scoped to the organization and project. A stable outcome/document identifier makes retries idempotent, while metadata preserves the memory's operational provenance.

**2. Recall during a later investigation**

When a new incident is investigated, TraceLens queries the relevant Hindsight bank using the incident and service context. Retrieved memories are checked against organization, project, component and environment scope before being included as historical context.

**3. Learning informs the Lead, not the verdict**

Relevant memories are supplied as advisory context to the Lead investigator. They can help surface a previously successful diagnostic path or remediation, but they cannot override current telemetry, evidence provenance or the deterministic Arbiter.

**4. Current architecture is checked again**

A remembered fix is not blindly replayed. TraceLens reconstructs the current architecture and evaluates the fix's accepted assumptions against current scoped evidence. A changed pool size, dependency, service relationship or missing/stale signal can make the old remediation contradicted or require revalidation.

**5. Durable recovery**

PostgreSQL remains the source of truth for outcomes, versions, provenance and retention/retry state. If a Hindsight operation is unavailable, the confirmed outcome is not lost; the application exposes the provider state and has a PostgreSQL full-text recall fallback. That fallback preserves resilience, but the full Hindsight-backed recall experience is the intended hackathon path.

### Hindsight integration at a glance

| Stage | TraceLens behavior |
|---|---|
| Memory creation | Builds a typed memory from an engineer-confirmed incident outcome |
| Memory storage | Retains the experience in an organization/project-scoped Hindsight bank |
| Idempotency | Uses the stable outcome UUID as the Hindsight document identifier |
| Recall | Searches relevant historical experiences during a future investigation |
| Scope safety | Checks returned metadata against tenant, project, component and environment |
| Agent use | Provides recalled experience as advisory context to the Lead investigator |
| Verification | Re-evaluates remembered assumptions against current architecture and evidence |
| Resilience | Keeps PostgreSQL as durable source of truth and tracks retention/retry state |

**Important distinction:** Hindsight provides persistent recall; it does not decide whether a remediation is safe. The deterministic verifier makes that decision from accepted assumptions, temporal architecture and eligible evidence.

---

## The agent: Lead, Challenger and deterministic Arbiter

TraceLens avoids asking one model to generate an answer and then grade itself.

| Role | Responsibility |
|---|---|
| **Lead investigator** | Analyses scoped incident facts, evidence, architecture and recalled Hindsight experiences; proposes hypotheses and diagnostic checks |
| **Blind Challenger** | Independently reviews the incident context without seeing the Lead's conclusions and can propose an alternative explanation |
| **Falsification Challenger** | Tests Lead claims for unsupported evidence references, contradictions and missing critical evidence |
| **Deterministic Arbiter** | Validates evidence identity, provenance, scope and temporal assumptions; decides whether the result is supported, contested or must abstain |
| **Human engineer** | Confirms incident outcomes and owns production decisions |

The system does not use an LLM majority vote to authorize a fix. If evidence or review stages are insufficient, TraceLens can abstain and require human triage rather than invent confidence.

### Why this matters

A historical incident may show that increasing a database pool fixed a previous outage. But if the service now runs behind a different pooler, has a new dependency or has changed its connection budget, blindly applying that fix could make the system worse.

TraceLens retrieves the historical experience, then asks: **are the assumptions behind that fix still true in the system we have now?**

---

## Temporal architecture and remediation verification

TraceLens models architecture as a history of changes rather than a static service diagram.

It distinguishes:

- **Valid time:** when an architecture fact was true in the real system.
- **Recorded/known time:** when TraceLens learned or recorded that fact.

For a candidate remediation, the deterministic verification pipeline:

1. Loads its required operational assumptions.
2. Resolves the lifecycle of those assumptions.
3. Reconstructs architecture for the relevant valid-time and known-time scope.
4. Checks organization, project, component, environment and region boundaries.
5. Finds eligible evidence and checks authority, provenance, freshness and timestamps.
6. Evaluates the assumption predicates.

| Verdict | Meaning |
|---|---|
| `APPLICABLE` | Required accepted preconditions are established in the evaluated scope and time |
| `CONTRADICTED` | Evidence establishes that a required precondition is false |
| `REQUIRES_REVALIDATION` | A precondition cannot safely be established because evidence is missing, stale, unknown or untrusted |

The verifier is separate from model-generated reasoning. A model can recommend a remediation for human consideration; it cannot manufacture a successful verification verdict.

---

## Verified implementation status

The project team has exercised the implemented product workflows in the hosted demo environment, including the incident lifecycle, AI investigations, evidence and telemetry views, service/project workflows, dashboards and analytics, and the Hindsight learning loop. This section describes the working implementation, not a proposed roadmap.

The end-to-end Hindsight check covered both sides of the memory lifecycle:

1. Resolve an incident and record the engineer-confirmed root cause, remediation, outcome and lessons.
2. Retain that confirmed experience in the project-scoped Hindsight bank.
3. Create a later related incident in the same project/service context.
4. Run another investigation and confirm that relevant historical experience is recalled and made available to the Lead investigator.
5. Check the historical remediation against current architecture and evidence rather than automatically replaying it.

The team has also exercised the incident creation and investigation workflow, evidence inspection, service telemetry, dashboard/analytics views, and the synthetic E2E Lab scenarios. CI remains an additional automated quality gate; live workflow testing and CI are different kinds of verification. See the workflow runs for the latest automated result.

> **Scope of this statement:** these are team-tested application workflows in the demo environment. They are not a claim of independent third-party security certification, formal production-readiness certification, or testing against every possible customer infrastructure.

## LangGraph workflow: from raw signals to a defensible report

LangGraph coordinates the investigation as a stateful workflow. It passes a typed investigation state containing the incident and tenant scope, collected facts, remediation candidates, challenger assessments, verification results and final report. This is more than a linear prompt chain: each stage works from shared, bounded state, and the final safety decision is kept outside the LLM.

```mermaid
flowchart TD
  START([Investigation request]) --> COLLECT[Collect scoped incident context]
  COLLECT --> FACTS[Load evidence, telemetry and temporal architecture]
  FACTS --> MEMORY[Recall Hindsight experiences]
  MEMORY --> LEAD[Lead investigator proposes hypotheses and checks]
  LEAD --> BLIND[Blind Challenger forms an independent assessment]
  BLIND --> FALSIFY[Falsification Challenger tests claims and evidence]
  FALSIFY --> ARBITER[Deterministic Arbiter validates evidence and assumptions]
  ARBITER --> VERIFY[Verify remediation against current architecture]
  VERIFY --> REPORT[Persist structured investigation report]
  REPORT --> END([Return report for engineer review])
```

### What each stage contributes

| Workflow stage | Input | Output and responsibility |
|---|---|---|
| Scoped collection | Authenticated organization, project, incident, component and environment | Rejects out-of-scope incident/component references and gathers relevant persisted evidence, architecture events and telemetry |
| Historical recall | Current incident context and project/component/environment scope | Retrieves relevant Hindsight memories; uses PostgreSQL full-text recall when Hindsight is not configured or unavailable |
| Lead investigation | Collected facts, telemetry references and recalled experience | Produces a structured summary, hypotheses, evidence references and recommended checks |
| Blind Challenger | Incident facts without the Lead's conclusions | Independently assesses the incident and can propose an alternative hypothesis |
| Falsification Challenger | Lead claims and available evidence | Identifies unsupported claims, contradictions and missing critical evidence |
| Deterministic Arbiter | Accepted assumptions, evidence provenance and architecture state | Checks what is supported, contradicted or not sufficiently established; can abstain |
| Remediation verification | Candidate remediation and its preconditions | Evaluates preconditions against the reconstructed architecture and eligible evidence |
| Report persistence | Workflow findings and verification results | Saves a structured report for the SRE workspace and human review |

The graph deliberately separates **probabilistic reasoning** from **deterministic verification**. The Lead and Challengers help explore explanations; they do not vote a remediation into production. Hindsight supplies historical context; it does not act as the authority for current system state. The Arbiter and verifier evaluate persisted assumptions and evidence, and the engineer remains responsible for operational action.

### Why the workflow is distinctive

- **Memory is in the investigation path:** Hindsight recall is available to the Lead when analysing a later incident, rather than being an isolated chat-history feature.
- **Independent challenge:** a blind second perspective can identify a plausible alternative without anchoring on the Lead's answer.
- **Explicit falsification:** a separate review stage looks for unsupported claims, contradictions and missing evidence.
- **Evidence-backed arbitration:** the system validates references, scope, provenance and temporal assumptions instead of trusting fluent model output.
- **Temporal safety:** historical fixes are checked against the architecture that exists now, not assumed to remain valid forever.
- **Human-controlled learning:** only engineer-confirmed incident outcomes are promoted into durable operational experience.

## End-to-end architecture

```mermaid
flowchart TB
  subgraph INPUT["Operational inputs"]
    OTEL["OpenTelemetry traces / metrics / logs"]
    ALERTS["Alerts and incident reports"]
    ARCH["Service and architecture changes"]
  end

  subgraph TRACE["TraceLens platform"]
    UI["React + TypeScript SRE workspace"]
    API["FastAPI + tenant authorization"]
    DB[("PostgreSQL: incidents, evidence, outcomes, architecture, jobs")]
    JOB["Durable investigation worker"]
    GRAPH["LangGraph investigation workflow"]
    LEAD["Lead investigator"]
    CHALLENGE["Blind + falsification Challengers"]
    ARBITER["Deterministic Arbiter"]
    VERIFY["Temporal remediation verifier"]
  end

  subgraph MEMORY["Persistent experience learning"]
    HINDSIGHT["Hindsight project-scoped memory"]
    RECALL["Recall relevant confirmed experiences"]
    RETAIN["Retain confirmed incident outcomes"]
  end

  OTEL --> API
  ALERTS --> API
  ARCH --> API
  UI <--> API
  API <--> DB
  API --> JOB
  JOB --> GRAPH
  GRAPH --> LEAD
  HINDSIGHT <--> RECALL
  DB --> RETAIN --> HINDSIGHT
  RECALL --> LEAD
  LEAD --> CHALLENGE --> ARBITER --> VERIFY
  DB <--> GRAPH
  VERIFY --> DB
  GRAPH --> UI
```

### Technology stack

| Layer | Technology |
|---|---|
| Frontend | React, TypeScript, Vite, Tailwind CSS, Base UI |
| Backend | Python, FastAPI, Pydantic |
| Persistence | PostgreSQL, SQLAlchemy, Alembic |
| Agent orchestration | LangGraph |
| Persistent agent memory | **Hindsight Cloud** |
| LLM provider | Groq-compatible Chat Completions API |
| Telemetry | OpenTelemetry OTLP/HTTP |
| Investigation jobs | PostgreSQL-backed worker with row locks |
| Testing | Pytest, Ruff, Vitest, Testing Library, optional Playwright |
| Deployment | Docker, Railway, GitHub Actions |

---

## Product capabilities

### Incident response
- Organization- and project-scoped incident management.
- Incident workspaces with affected services, alerts, evidence, architecture events, investigations, follow-ups, outcomes and timelines.
- Synchronous investigations and durable background investigation jobs.
- Structured investigation reports with hypotheses, checks, provenance and arbitration status.
- Engineer-confirmed incident resolution and operational learning.

### Observability and evidence
- Project-scoped OTLP/HTTP ingestion for traces, metrics and logs.
- OTLP JSON and protobuf payload support.
- Registered service telemetry views.
- Evidence provenance and trust classification.
- Project analytics with time, service, environment, region and classification filters.
- Optional Prometheus, Tempo, Loki and Grafana provider adapters.

### Architecture intelligence
- Append-only architecture event history.
- Valid-time and recorded-time reconstruction.
- Component and dependency relationships.
- Operational assumption lifecycle.
- Remediation catalogue and deterministic precondition verification.

### Persistent learning
- Structured memories from confirmed incident outcomes.
- Hindsight retention and scoped recall.
- Memory versions, provenance and retention/retry state.
- PostgreSQL durable fallback.
- Memory Explorer for operational experience and review.

### Team and security
- Organization and project membership/role enforcement.
- Invitations and revocation.
- Project-scoped OTLP credentials with hash-only storage, expiry and revocation.
- Separate synthetic-lab and production credential classifications.
- Scoped alert ingestion keys.

---

## Demo: watch TraceLens learn from an incident

The repository includes a reproducible synthetic workload with an Orders API and Legacy Worker. It emits real OpenTelemetry signals to a dedicated TraceLens project and provides controlled scenarios for demonstrating incident investigation.

### Suggested judge walkthrough

**Act 1 — Observe a failure**

1. Open the E2E Lab project.
2. Show `orders-api` and `legacy-worker` as registered services.
3. Generate normal orders and worker activity; show traces, metrics and logs.
4. Run the controlled connection-exhaustion scenario and inspect the synthetic HTTP 503 evidence.

**Act 2 — Investigate and learn**

1. Create a clearly labelled synthetic incident from the observed failure.
2. Start an investigation and show the Lead, independent Challenger, evidence references and Arbiter status.
3. Resolve the incident as an engineer with a confirmed root cause, remediation, outcome and lessons.
4. Show the structured outcome in Memory Explorer and its Hindsight retention state.

**Act 3 — Recall and improve**

1. Create or select a later, similar incident in the same project/service context.
2. Start a new investigation with a related question.
3. Show the historical experience recalled from Hindsight and the way it informs the Lead's investigation.
4. Compare the old architecture assumptions with the current architecture and evidence.
5. Show that TraceLens does not blindly reuse the old fix: it reports the deterministic verification result or asks for human triage when evidence is insufficient.

This is the key before/after story: **without persistent memory, the new investigation starts from the current incident alone; with Hindsight, TraceLens can bring forward confirmed operational experience and then test whether it still applies.**

The E2E Lab also includes a PgBouncer scenario and TL0037 controlled adversarial simulation. TL0037 is intentionally report-local synthetic evidence: it demonstrates safe simulation handling, not live Hindsight recall or production verification. Do not present it as proof that the memory-learning loop ran.

### Run the E2E Lab

Follow the complete guide in [examples/tracelens-e2e-lab/README.md](examples/tracelens-e2e-lab/README.md).

The lab uses a dedicated project and synthetic OTLP credentials for `orders-api` and `legacy-worker`. Never reuse production credentials or send real customer data.

---

## Run locally

### Prerequisites

- Python 3.12+
- Node.js 22+
- Docker and Docker Compose v2
- PostgreSQL (the root Compose file provides a local instance)
- A Hindsight Cloud account/API key for the full persistent-memory experience
- A Groq-compatible LLM API key for Lead and Challenger model calls

### 1. Clone and configure

```bash
git clone https://github.com/haritejameesala/Tracelens_AI.git
cd Tracelens_AI
cp .env.example .env
```

Set a unique local `AUTH_SECRET` (at least 32 characters). Never commit `.env`.

### 2. Configure Hindsight and the model provider

Add your provider credentials to the backend `.env`:

```env
APP_ENV=development
AUTH_SECRET=replace-with-a-unique-random-secret-at-least-32-characters

HINDSIGHT_API_KEY=your_hindsight_cloud_api_key
HINDSIGHT_BASE_URL=https://api.hindsight.ai

GROQ_API_KEY=your_groq_api_key
GROQ_BASE_URL=https://api.groq.com/openai/v1
```

Hindsight Cloud setup and documentation:

- [Hindsight documentation](https://hindsight.vectorize.io/)
- [Hindsight Cloud](https://ui.hindsight.vectorize.io)
- [Hindsight GitHub](https://github.com/vectorize-io/hindsight)

The application has a PostgreSQL fallback for resilience and local development. To demonstrate the hackathon's central learning capability, configure Hindsight and show successful retention and recall in the demo; a local-only fallback is not equivalent to demonstrating Hindsight.

### 3. Start PostgreSQL

```bash
docker compose up -d postgres
```

The root Compose configuration maps local PostgreSQL to port `55432`.

### 4. Install backend dependencies and migrate

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -e ".[dev]"
python -m alembic upgrade head
```

### 5. Start the API

```bash
python -m uvicorn backend.main:app --reload
```

- API: http://localhost:8000
- Swagger: http://localhost:8000/docs
- Health: http://localhost:8000/api/v1/health
- Readiness: http://localhost:8000/api/v1/ready

### 6. Start the frontend

In another terminal:

```bash
cd frontend
cp .env.example .env
npm ci
npm run dev
```

Open http://localhost:5173. Set `VITE_API_BASE_URL=http://localhost:8000` if the API is not on the default origin.

Register a user, create an organization/project and register the services you intend to observe.

---

## Configuration

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | PostgreSQL connection string |
| `AUTH_SECRET` | JWT signing secret; use a unique value |
| `APP_ENV` | Runtime environment |
| `HINDSIGHT_API_KEY` | Hindsight Cloud authentication |
| `HINDSIGHT_BASE_URL` | Hindsight API base URL |
| `GROQ_API_KEY` | LLM provider authentication |
| `GROQ_BASE_URL` | OpenAI-compatible Groq API base URL |
| `TELEMETRY_MODE` | Telemetry mode; production must not use synthetic mode |
| `PROMETHEUS_URL`, `TEMPO_URL`, `LOKI_URL` | Optional external telemetry provider endpoints |
| `GRAFANA_URL` | Optional Grafana link/configuration |

Keep all secrets on the backend. Never expose Hindsight, Groq, database or OTLP credentials in frontend bundles or source control.

---

## API overview

The API is rooted at `/api/v1`. The running OpenAPI specification at `/docs` is the definitive request/response contract.

| Area | Representative endpoints |
|---|---|
| Authentication | `POST /auth/register`, `POST /auth/login`, `GET /auth/me` |
| Projects | `POST/GET /projects`, `PUT /projects/{project_id}` |
| Components | `POST/GET /components` |
| Incidents | `POST/GET /incidents`, `GET /incidents/{id}/workspace`, `POST /incidents/{id}/resolve` |
| Evidence | `POST/GET /evidence` |
| Architecture | `POST /architecture/events`, `GET /architecture/components/{id}/state` |
| Investigations | `POST /incidents/{id}/investigations`, `GET /investigations/{id}` |
| Background jobs | `POST /incidents/{id}/investigation-jobs`, `GET /investigation-jobs/{id}` |
| Memory | `GET /outcomes`, `POST /outcomes/{id}/retain`, `POST /memory/recall` |
| Telemetry | `POST /otlp/v1/traces`, `POST /otlp/v1/metrics`, `POST /otlp/v1/logs` |
| Analytics | `GET /projects/{id}/analytics` |
| Simulation | `POST /projects/{id}/simulations/{scenario_key}/investigations` |

Authenticated endpoints require a bearer access token unless explicitly documented otherwise. OTLP ingestion uses a project-scoped OTLP bearer credential.

---

## Testing

### Backend

```bash
pytest
ruff check backend
```

### Frontend

```bash
cd frontend
npm ci
npm test -- --run
npm run build
```

### E2E Lab

See [Lab testing guide](examples/tracelens-e2e-lab/TESTING.md) and [Testing documentation](docs/TESTING.md) for deterministic, browser and opt-in live tests.

A passing CI run verifies the code paths exercised by CI. It does not replace a live Hindsight retention/recall check, a production smoke test or user acceptance testing.

---

## Deployment

The project is deployed using Railway with separate services for the FastAPI backend, React frontend, PostgreSQL and investigation worker. GitHub Actions validates backend migrations/tests/lint and frontend tests/build.

For a production deployment:

- Configure a unique `AUTH_SECRET`.
- Configure `APP_ENV=production` and a non-synthetic telemetry mode.
- Set the same PostgreSQL database URL for backend and worker.
- Configure Hindsight and LLM credentials as backend-only secrets.
- Apply Alembic migrations before routing production traffic.
- Keep backups and verify database restore procedures.
- Use separate synthetic lab credentials for demonstrations.

Current demo endpoints:

- [TraceLens Web](https://tracelens-frontend-production.up.railway.app)
- [TraceLens API](https://tracelensai-production.up.railway.app)
- [OpenAPI / Swagger](https://tracelensai-production.up.railway.app/docs)

---

## Security and trust boundaries

- PostgreSQL is the durable system of record; Hindsight is the persistent experience-recall layer.
- Hindsight memories are advisory and cannot override current evidence or deterministic verification.
- Only engineer-confirmed incident outcomes are promoted to confirmed operational memory.
- Memory recall is scoped and returned metadata is checked against tenant/project/component/environment context.
- OTLP credentials are project-scoped, expiring and revocable; raw tokens are not stored.
- Client-supplied telemetry/evidence cannot grant itself provider authority.
- Synthetic lab evidence is not production truth.
- LLM output does not authorize remediation or production changes.
- Missing, stale, contradictory or untrusted evidence must not be silently treated as a successful verification.

See [Security documentation](docs/SECURITY.md) and [Telemetry provider trust](docs/TELEMETRY_PROVIDER_TRUST.md).

---

## Product experience: from incident to operational learning

TraceLens presents the workflow in one SRE workspace rather than hiding the learning loop behind an API-only demo.

| Workspace | What an engineer can inspect |
|---|---|
| Incidents | Active and resolved incidents, severity, timelines, evidence and engineer-confirmed resolution |
| Alerts | Alert source, service context, occurrences, acknowledgement and resolution workflow |
| Architecture history | Registered services, dependencies and the architecture state known at a selected time |
| Investigations | Structured AI investigation reports and evidence-linked reasoning |
| Verification | Historical remediation recommendations and deterministic applicability verdicts |
| Experience memory | Confirmed operational outcomes, memory lifecycle and historical recall |

### User experience walkthrough

```mermaid
flowchart LR
  A[Incident and alert] --> B[Inspect evidence]
  B --> C[Run investigation]
  C --> D[Review hypotheses and challenges]
  D --> E[Confirm outcome]
  E --> F[Explore retained experience]
  F --> G[Investigate a related incident]
  G --> H[Recall historical experience]
  H --> I[Verify against current architecture]
```

The screenshots used in the team's demo should be presented in this same order: incident resolution, alert context, architecture history, deterministic verification and experience-memory retrieval. The most important evidence is the later recall result together with its provider status; a memory card alone is not sufficient to establish that Hindsight supplied the result.

### Architecture and evidence visualisations

TraceLens includes service/dependency views, architecture history, evidence relationships, and memory exploration. These are useful because the investigator can inspect not only the generated explanation but also the operational context and provenance behind it.

```mermaid
flowchart TB
  Incident["Incident: Orders API connection pressure"]
  Evidence["Evidence: traces, logs, metrics"]
  Architecture["Architecture: service → pooler → database"]
  Outcome["Confirmed root cause + remediation"]
  Memory["Hindsight experience"]
  Recall["Later related incident"]
  Verify["Current-state verification"]
  Incident --> Evidence
  Incident --> Architecture
  Evidence --> Outcome
  Architecture --> Outcome
  Outcome --> Memory
  Memory --> Recall
  Recall --> Verify
  Architecture --> Verify
  Evidence --> Verify
```

### Hackathon judging weights

The official brief weights the evaluation as follows:

```mermaid
pie showData
  title Hackathon judging weights
  "Innovation" : 30
  "Hindsight memory" : 25
  "Technical implementation" : 20
  "User experience" : 15
  "Real-world impact" : 10
```

TraceLens's strongest story connects these criteria: a real SRE problem, a visible Hindsight learning loop, a multi-stage LangGraph investigation, deterministic safety checks and an engineer-facing workflow.

## Hackathon alignment and submission

TraceLens is an **Engineering & DevOps incident response agent**: it remembers past incidents, root causes, resolution steps and which runbooks worked, then uses those experiences to inform future investigations. This directly addresses the business workflow described in the hackathon brief.

The project is designed around the judging dimensions:

| Judging criterion | Weight | TraceLens focus |
|---|---:|---|
| Innovation | 30% | Combines persistent incident experience, temporal architecture and deterministic remediation safety instead of producing a one-shot chatbot answer |
| Use of Hindsight memory | 25% | Confirmed incident outcomes are retained and recalled through Hindsight; historical experience changes the context available to a later investigation |
| Technical implementation | 20% | FastAPI, PostgreSQL, LangGraph, scoped OTLP, provenance checks, worker jobs and deterministic verification |
| User experience | 15% | A focused SRE workflow from incident evidence to investigation, learning and subsequent recall |
| Real-world impact | 10% | Targets costly, repetitive production incident response for engineering and SRE teams |

The most important demo proof is not simply that a Hindsight API call succeeds. It is the visible learning progression:

- First incident: investigate and record an engineer-confirmed outcome.
- Memory step: show the outcome retained in Hindsight with its project/service context.
- Later similar incident: show Hindsight recall supplying relevant historical experience.
- Decision step: show the system checking whether the old fix's assumptions still hold against current evidence and architecture.

The hackathon submission brief also calls for:

- A clean, documented GitHub repository.
- A demo video showing the agent in action.
- A live project demonstration.
- An explanation of how Hindsight memory is used.
- The required article, social post and video content deliverables described in the official content guide.

Project storytelling should focus on the real SRE pain point and show the learning curve in a short, clear scenario. Avoid presenting synthetic simulation output as live production evidence or claiming Hindsight recall unless it is visible in the run.

---

## Documentation

| Document | Description |
|---|---|
| [Architecture](docs/ARCHITECTURE.md) | Runtime architecture and trust boundaries |
| [Observability analytics](docs/OBSERVABILITY_ANALYTICS.md) | Analytics filters, classification, caps and interpretation |
| [Security](docs/SECURITY.md) | Secrets, evidence trust and safety boundaries |
| [Telemetry provider trust](docs/TELEMETRY_PROVIDER_TRUST.md) | OTLP credentials and evidence trust model |
| [Operational memory](docs/OPERATIONAL_MEMORY.md) | Structured memories, retention, versions, conflicts and evaluation |
| [Testing](docs/TESTING.md) | Test strategy and verification |
| [E2E Lab](examples/tracelens-e2e-lab/README.md) | Synthetic workload and complete demo walkthrough |
| [E2E dashboard guide](examples/tracelens-e2e-lab/TRACE_LENS_GUIDE.md) | Hosted project, credentials and telemetry setup |
| [TL0037 simulation](examples/tracelens-e2e-lab/scenarios/tl0037-controlled-adversarial.md) | Controlled adversarial simulation contract |

---

## The question TraceLens is built to answer

> **We've seen this failure before. What did we learn, what has changed since then, and can we prove the old fix is still safe?**

TraceLens turns confirmed operational experience into persistent memory, brings that experience into the next investigation with Hindsight, and checks it against the system that exists now.
