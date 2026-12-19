# TraceLens 2.0

> **Evidence-first incident intelligence for systems that change.** TraceLens combines observability, temporal architecture, persistent operational memory, adversarial investigation and deterministic remediation verification so SRE teams can understand not only *what failed*, but whether a previously successful fix is still safe in today's system.

[![CI](https://github.com/haritejameesala/Tracelens_AI/actions/workflows/ci.yml/badge.svg)](https://github.com/haritejameesala/Tracelens_AI/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/Python-3.12+-blue)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/API-FastAPI-009688)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/UI-React%20%2B%20TypeScript-61DAFB)](https://react.dev/)
[![Database](https://img.shields.io/badge/Database-PostgreSQL-4169E1)](https://www.postgresql.org/)
[![AI workflow](https://img.shields.io/badge/AI-LangGraph%20%2B%20Hindsight-7C3AED)](https://github.com/langchain-ai/langgraph)

TraceLens is an architecture-aware SRE investigation and operational learning platform. It correlates incidents with scoped evidence, telemetry and the system architecture that existed at a particular time; retrieves relevant historical incident outcomes; asks independent LLM challengers to question the lead analysis; and uses a deterministic Arbiter to decide whether a historical remediation's preconditions still hold.

**Core safety invariant:** LLMs and recalled memories can explain, suggest and challenge. They cannot authorize a remediation verdict. The deterministic verifier evaluates accepted operational assumptions against temporally reconstructed architecture and authoritative, fresh evidence.

- **Live application:** https://tracelens-frontend-production.up.railway.app
- **API:** https://tracelensai-production.up.railway.app
- **API health:** https://tracelensai-production.up.railway.app/api/v1/health
- **API readiness:** https://tracelensai-production.up.railway.app/api/v1/ready
- **OpenAPI:** https://tracelensai-production.up.railway.app/docs
- **Repository:** https://github.com/haritejameesala/Tracelens_AI

> The hosted URLs are the currently configured demo deployment. Availability, credentials and data are environment-dependent; do not send real production telemetry or secrets to a demo without an approved deployment and data policy.

---

## Contents

- [The problem](#the-problem)
- [What makes TraceLens different](#what-makes-tracelens-different)
- [Capabilities](#capabilities)
- [System architecture](#system-architecture)
- [End-to-end investigation flow](#end-to-end-investigation-flow)
- [Memory and learning with Hindsight](#memory-and-learning-with-hindsight)
- [Lead, Challenger and Arbiter](#lead-challenger-and-arbiter)
- [Temporal architecture and deterministic verification](#temporal-architecture-and-deterministic-verification)
- [Telemetry and evidence trust](#telemetry-and-evidence-trust)
- [Project analytics and incident workspaces](#project-analytics-and-incident-workspaces)
- [Multi-tenancy and access control](#multi-tenancy-and-access-control)
- [Background jobs and reliability](#background-jobs-and-reliability)
- [Technology stack](#technology-stack)
- [Repository map](#repository-map)
- [Run locally](#run-locally)
- [Configure AI and memory providers](#configure-ai-and-memory-providers)
- [API overview](#api-overview)
- [Run the end-to-end lab](#run-the-end-to-end-lab)
- [Testing and quality](#testing-and-quality)
- [Operational memory](#operational-memory)
- [Deployment](#deployment)
- [Security and limitations](#security-and-limitations)
- [Roadmap](#roadmap)
- [Documentation](#documentation)

---

## The problem

Modern incident response is fragmented:

1. Telemetry tells an engineer that something is wrong, but not necessarily which architectural change made a previous fix unsafe.
2. Incident tickets and post-mortems contain valuable operational knowledge, but engineers repeatedly rediscover it.
3. A remediation that worked six months ago may be dangerous after a database, dependency, network or deployment topology change.
4. LLM-generated root-cause explanations can sound convincing while citing incomplete, stale or untrusted evidence.
5. Teams need a traceable reason for a recommendation, not an opaque AI answer.

Most AI incident assistants stop after generating a plausible explanation. TraceLens connects historical learning to current system state and independently checks whether the assumptions behind a proposed fix remain valid.

## What makes TraceLens different

| Typical incident assistant | TraceLens |
|---|---|
| One-shot prompt over an alert | Correlates incident, telemetry, evidence and architecture |
| Conversation context is ephemeral | Retains confirmed outcomes and recalls relevant experience with Hindsight |
| One model produces and validates its own answer | Lead analysis, blind challenger, falsification challenger and deterministic arbitration |
| Recommends a fix because it worked before | Checks the fix's accepted preconditions against current and historical system state |
| Treats all telemetry as equally trustworthy | Tracks provider provenance, authority, trust classification and verification time |
| Assumes a service is the same over time | Reconstructs architecture with valid-time and recorded-time semantics |
| Gives a verdict without an audit trail | Persists evidence references, policy version, evaluated assumptions and timeline |

## Capabilities

### Incident and SRE workflow
- Organization- and project-scoped incident management.
- Incident workspace with affected services, alerts, evidence, architecture events, investigations, follow-ups, outcomes and source-attributed timeline.
- Synchronous investigation endpoint and durable background investigation jobs.
- Investigation reports with hypotheses, recommended checks, evidence references, telemetry references, historical memory and remediation verification results.
- Follow-up tracking, incident resolution and outcome retention.

### Observability
- Project-scoped OTLP/HTTP ingestion for traces, metrics and logs.
- JSON and protobuf OTLP payload support.
- Persisted telemetry discovery by registered project service and time range.
- Project analytics with time, service, environment, region and data-classification filters.
- Service-level telemetry workbench and incident-linked evidence.
- Optional Prometheus, Tempo, Loki and Grafana integrations. External provider data is not treated as authoritative unless ownership/scope can be verified.

### Architecture intelligence
- Append-only architecture event history.
- Temporal state reconstruction using valid time and recorded/known time.
- Component and dependency relationships.
- Operational assumptions and lifecycle transitions.
- Remediation catalogue and PostgreSQL full-text search.
- Independent deterministic verification of remediation applicability.

### Persistent operational learning
- Confirmed incident outcomes retained in PostgreSQL.
- Optional Hindsight Cloud recall, scoped by organization and project context.
- Local PostgreSQL full-text recall fallback.
- Retention status and retry path for failed Hindsight writes.
- Versioned structured snapshots, worker-managed retry state, and a Memory Explorer for project-scoped outcomes, conflicts, architecture and verified remediation records.
- Historical memories are advisory; current evidence and deterministic policy remain authoritative.

### Adversarial investigation
- Lead LLM investigation.
- Blind Challenger that independently examines incident facts without receiving the Lead's conclusions.
- Falsification Challenger that tests Lead claims for unsupported statements, contradictions and missing evidence.
- Deterministic arbitration based on evidence identity and provenance.
- Human-triage abstention when evidence or challenger execution is insufficient.
- Remediation verification remains a separate deterministic stage.

### Access and administration
- Organization and project boundaries.
- Organization/project memberships and role checks.
- Project invitations and revocation.
- Project-scoped OTLP credentials with hash-only storage, expiry and revocation.
- Production trust-review workflow distinct from synthetic-lab credentials.
- Alert ingestion keys with revocation.
- Project-scoped service and evidence authorization.

---

## System architecture

The diagram below shows the major runtime, data, AI and trust boundaries represented in this repository. Optional external integrations are explicitly marked; they are not required for the deterministic local workflow.

```mermaid
flowchart TB
  subgraph ACTORS["People and systems"]
    SRE["SRE / Incident Commander"]
    ADMIN["Org / Project Administrator"]
    WORKLOAD["Customer services and workers"]
    ALERTS["Alertmanager / alert producers"]
  end

  subgraph EXPERIENCE["Experience layer"]
    WEB["React + TypeScript + Vite workspace"]
    OVERVIEW["Project overview and SRE analytics"]
    INCIDENT_UI["Incident workspace"]
    TELEMETRY_UI["Telemetry workbench"]
    TEAM_UI["Team, invitations and credentials"]
    INVESTIGATION_UI["Investigation feed and report"]
    WEB --> OVERVIEW
    WEB --> INCIDENT_UI
    WEB --> TELEMETRY_UI
    WEB --> TEAM_UI
    WEB --> INVESTIGATION_UI
  end

  subgraph API_LAYER["Application/API layer"]
    API["FastAPI /api/v1"]
    AUTH["JWT authentication + role authorization"]
    ROUTES["Projects, incidents, evidence, architecture, memory, analytics"]
    OTLP["OTLP HTTP receiver"]
    ALERT_INGEST["Alert ingestion"]
    API --> AUTH
    AUTH --> ROUTES
    API --> OTLP
    API --> ALERT_INGEST
  end

  subgraph INTELLIGENCE["Investigation and decision layer"]
    GRAPH["LangGraph investigation workflow"]
    COLLECT["Collect scoped facts"]
    LEAD["Lead investigator LLM"]
    BLIND["Blind Challenger"]
    FALSIFY["Falsification Challenger"]
    ARBITER["Deterministic Challenger Arbiter"]
    VERIFY["Deterministic remediation verifier"]
    REPORT["Persisted investigation report"]
    GRAPH --> COLLECT --> LEAD --> BLIND --> FALSIFY --> ARBITER --> VERIFY --> REPORT
  end

  subgraph DATA["Durable PostgreSQL data plane"]
    PG[("PostgreSQL")]
    TENANT["Organizations, users, projects, memberships"]
    OPS["Incidents, alerts, follow-ups, outcomes"]
    ARCH["Components, architecture events, temporal state"]
    EVIDENCE["Evidence and OTLP signal records"]
    REM["Remediations, assumptions, lifecycle, verification"]
    JOBS["Investigation jobs and persisted runs"]
    PG --- TENANT
    PG --- OPS
    PG --- ARCH
    PG --- EVIDENCE
    PG --- REM
    PG --- JOBS
  end

  subgraph MEMORY["Experience memory"]
    HINDSIGHT["Hindsight Cloud (optional)"]
    LOCAL["PostgreSQL full-text experience recall"]
    OUTBOX["Outcome retention and retry state"]
  end

  subgraph OBS["External observability (optional)"]
    PROM["Prometheus"]
    TEMPO["Tempo"]
    LOKI["Loki"]
    GRAFANA["Grafana"]
  end

  subgraph RUNTIME["Runtime and delivery"]
    WORKER["PostgreSQL-backed investigation worker"]
    RAILWAY["Railway: API, UI, worker, PostgreSQL"]
    CI["GitHub Actions: backend + frontend CI"]
  end

  SRE --> WEB
  ADMIN --> WEB
  WEB --> API
  WORKLOAD --> OTLP
  ALERTS --> ALERT_INGEST
  API --> PG
  ROUTES --> GRAPH
  GRAPH --> PG
  GRAPH --> HINDSIGHT
  GRAPH --> LOCAL
  OPS --> OUTBOX
  OUTBOX --> HINDSIGHT
  WORKER --> JOBS
  WORKER --> GRAPH
  PROM --> ROUTES
  TEMPO --> ROUTES
  LOKI --> ROUTES
  ROUTES --> GRAFANA
  RAILWAY --- API
  RAILWAY --- WEB
  RAILWAY --- WORKER
  RAILWAY --- PG
  CI -. validates .-> RAILWAY
```

### Component responsibilities

| Component | Responsibility |
|---|---|
| React workspace | Authenticated user experience for projects, incidents, telemetry, analytics, investigations and administration |
| FastAPI | REST API, authentication, validation, tenant/project authorization and orchestration |
| PostgreSQL | Durable source of truth for application state, evidence, architecture history, reports and jobs |
| SQLAlchemy + Alembic | Data access and versioned schema migrations |
| LangGraph | Explicit investigation workflow and stage boundaries |
| Groq-compatible LLM API | Advisory lead and challenger model calls |
| Hindsight | External persistent experience recall, when configured |
| Deterministic Arbiter | Evaluates accepted assumptions against scoped, temporal architecture and evidence |
| OTLP receiver | Validates project credential and persists traces, metrics and logs as scoped evidence |
| Worker | Claims and executes durable investigation jobs from PostgreSQL |
| Railway | Deployment runtime for backend, frontend, worker and PostgreSQL |
| GitHub Actions | Backend migrations/tests/lint and frontend tests/build |

---

## End-to-end investigation flow

A user starts an investigation from an incident. TraceLens gathers evidence and system context before asking models to reason. The output is persisted with its provenance.

```mermaid
sequenceDiagram
  autonumber
  actor SRE
  participant UI as React workspace
  participant API as FastAPI
  participant DB as PostgreSQL
  participant LG as LangGraph
  participant HS as Hindsight (optional)
  participant LLM as Groq LLM API
  participant AR as Deterministic Arbiter
  participant W as Background worker (optional)

  SRE->>UI: Select incident, service, environment and query
  UI->>API: POST investigation / enqueue job
  API->>DB: Validate tenant, project and role
  alt Background job
    API->>DB: Persist queued investigation job
    API-->>UI: Return job ID
    W->>DB: Claim job using row lock / SKIP LOCKED
    W->>LG: Execute investigation
  else Synchronous request
    API->>LG: Execute investigation
  end
  LG->>DB: Collect incident, architecture, evidence and remediations
  LG->>HS: Recall scoped historical experience (if configured)
  HS-->>LG: Advisory memories
  LG->>LLM: Lead analysis over bounded facts
  LLM-->>LG: Hypotheses and recommended checks
  LG->>LLM: Blind review without Lead conclusions
  LLM-->>LG: Independent alternative assessment
  LG->>LLM: Falsify Lead claims against evidence catalogue
  LLM-->>LG: Unsupported claims, gaps and contradictions
  LG->>AR: Evidence references + provenance + reviewer findings
  AR->>DB: Reconstruct temporal architecture and verify assumptions
  AR-->>LG: Deterministic verdicts and arbitration outcome
  LG->>DB: Persist report, timeline and verification
  DB-->>UI: Investigation report / completed job
  UI-->>SRE: Evidence-backed result and human-triage status
```

### Investigation report contents

Depending on available providers and evidence, a report can include:
- Summary and model/memory availability status.
- Lead hypotheses with validated evidence references.
- Recommended checks.
- Blind Challenger assessment and alternative hypothesis.
- Falsification findings: unsupported claims, contradictions and missing critical evidence.
- Arbitration outcome, reason codes, validated/rejected evidence IDs and human-triage requirement.
- Candidate remediations and independent verification verdicts.
- Architecture, incident, evidence and verification timeline.
- Provenance: component, environment, region, evidence IDs, telemetry references and architecture event IDs.

---

## Memory and learning with Hindsight

**Hindsight is an experience-recall layer, not the system of record.** TraceLens uses it to make prior confirmed incident outcomes available to later investigations. The durable outcome record remains in PostgreSQL.

```mermaid
flowchart TD
  RESOLVE["Engineer resolves incident"]
  OUTCOME["Record confirmed outcome, root cause and resolution"]
  PG[("PostgreSQL outcome record")]
  RETAIN["Retention operation / retry state"]
  HS["Hindsight organization-scoped bank"]
  QUERY["Future incident investigation"]
  RECALL["Recall relevant historical experiences"]
  FILTER["Scope and provenance checks"]
  CONTEXT["Advisory historical context for Lead"]
  VERIFY["Current architecture + current evidence"]
  DECIDE["Deterministic verification"]

  RESOLVE --> OUTCOME --> PG --> RETAIN --> HS
  QUERY --> RECALL --> HS
  HS --> FILTER --> CONTEXT
  PG --> RECALL
  CONTEXT --> VERIFY --> DECIDE
```

### How memory is used

1. An incident is resolved and an outcome is recorded in PostgreSQL.
2. TraceLens attempts to retain the confirmed outcome in the organization's Hindsight bank when Hindsight is configured.
3. Retention failures remain visible and can be retried; the PostgreSQL outcome is not discarded.
4. A later investigation recalls relevant historical experiences using incident/service context.
5. Retrieved memory is passed as advisory context to the Lead investigator.
6. The system still collects fresh evidence and reconstructs current architecture.
7. The deterministic verifier decides whether the old remediation's accepted assumptions still hold.

### Provider configuration

- `HINDSIGHT_API_KEY`: enables Hindsight Cloud integration.
- `HINDSIGHT_BASE_URL`: defaults to `https://api.hindsight.ai`.
- Without a Hindsight key, PostgreSQL full-text recall remains available; reports expose whether memory is `local_only`, `not_configured`, connected or unavailable.
- Hindsight banks are organization-scoped in the application design. Project/component/environment context is used for scoped recall.
- Hindsight output is advisory and cannot override evidence provenance or Arbiter verdicts.

This is intentionally not a generic chat-history feature: the memory unit is operational experience from confirmed incident outcomes.

---

## Lead, Challenger and Arbiter

TraceLens uses multiple reasoning perspectives but does not use a majority vote to decide whether a fix is safe.

```mermaid
flowchart TD
  FACTS["Scoped incident facts, architecture, evidence and telemetry"]
  LEAD["Lead investigator"]
  CLAIMS["Hypotheses + evidence references"]
  BLIND["Blind Challenger"]
  ALT["Alternative hypothesis / independent assessment"]
  FALSIFY["Falsification Challenger"]
  FINDINGS["Unsupported claims / contradictions / missing evidence"]
  CHECK["Deterministic reference and provenance checks"]
  OUTCOME{"Arbitration"}
  SUPPORTED["Lead supported"]
  CONTESTED["Contested — human triage"]
  ABSTAIN["Abstain — human triage"]
  VERIFIER["Separate remediation verifier"]

  FACTS --> LEAD --> CLAIMS
  FACTS --> BLIND --> ALT
  CLAIMS --> FALSIFY
  ALT --> FALSIFY
  FACTS --> FALSIFY --> FINDINGS
  CLAIMS --> CHECK
  ALT --> CHECK
  FINDINGS --> CHECK
  CHECK --> OUTCOME
  OUTCOME --> SUPPORTED
  OUTCOME --> CONTESTED
  OUTCOME --> ABSTAIN
  SUPPORTED --> VERIFIER
  CONTESTED --> VERIFIER
  ABSTAIN --> VERIFIER
```

### Three reasoning roles

**Lead investigator**
- Receives bounded incident, component, architecture, evidence, telemetry and historical-memory context.
- Produces a structured summary, hypotheses and recommended checks.
- Model output is parsed through strict Pydantic schemas.
- Hypothesis references must match the supplied evidence/telemetry reference catalogue.

**Blind Challenger**
- Receives incident and system facts, not the Lead's conclusions.
- Produces an independent assessment and optional alternative hypothesis.
- Alternative evidence IDs are validated against the allowed catalogue.

**Falsification Challenger**
- Receives Lead claims, the evidence catalogue and blind assessment.
- Identifies unsupported claims, contradictions and missing critical evidence.
- Uses bounded structured output; unknown claim indexes or evidence IDs cause the review to be treated as unavailable.

### Deterministic arbitration

Arbitration checks evidence references and provenance. An LLM's label such as "hard contradiction" is not enough by itself. The implementation requires independent, authoritative, provider-sourced evidence with valid scope and temporal verification before treating a contradiction or alternative as independently supported.

Possible outcomes:
- `lead_supported`: the Lead's claims have authoritative support and challenger reviews completed without unresolved findings.
- `contested_human_triage`: an alternative or contradiction has sufficient independent authoritative evidence.
- `abstain_human_triage`: required review is unavailable or evidence is insufficient.

If Groq is not configured, the Lead can fall back to evidence-oriented reporting and Challenger stages are marked unavailable; arbitration abstains. TraceLens does not present a skipped review as a successful review.

---

## Temporal architecture and deterministic verification

A remediation is not safe merely because it worked once. TraceLens models the operational assumptions under which it worked and checks those assumptions against the architecture at the time of a later incident.

### Bi-temporal architecture

TraceLens distinguishes:
- **Valid time:** when a fact was true in the real system.
- **Recorded/known time:** when TraceLens learned or recorded the fact.

This supports questions such as: "What did the system look like when the incident occurred?" and "What information was actually available when this decision was made?"

```mermaid
flowchart LR
  E1["Architecture event A<br/>valid from t1<br/>recorded at k1"]
  E2["Architecture event B<br/>valid from t2<br/>recorded at k2"]
  E3["Architecture event C<br/>valid from t3<br/>recorded at k3"]
  Q["Reconstruct state<br/>valid_time = t<br/>known_at = k"]
  STATE["Scoped architecture state<br/>attributes + dependencies + conflicts"]
  E1 --> Q
  E2 --> Q
  E3 --> Q
  Q --> STATE
```

### Verification pipeline

```mermaid
flowchart TD
  R["Candidate remediation"]
  A["Load its required operational assumptions"]
  L["Resolve assumption lifecycle at known_at"]
  T["Reconstruct architecture at valid_time / known_at"]
  S["Check organization, project, component, environment and region"]
  E["Find eligible evidence"]
  F["Check evidence authority, provider provenance, freshness and timestamps"]
  P["Evaluate predicate: exists / absent / equals / not_equals / in"]
  D{"All required preconditions satisfied?"}
  AP["APPLICABLE"]
  CO["CONTRADICTED"]
  RV["REQUIRES_REVALIDATION"]
  R --> A --> L --> T --> S --> E --> F --> P --> D
  D -->|Yes| AP
  D -->|Known conflicting state| CO
  D -->|Unknown, stale, missing or untrusted| RV
```

### Verdict semantics

| Verdict | Meaning |
|---|---|
| `APPLICABLE` | Required accepted preconditions are established in the evaluated scope and time. |
| `CONTRADICTED` | Evidence establishes that a required precondition is false. |
| `REQUIRES_REVALIDATION` | The system cannot safely establish the precondition (for example stale, missing, unknown or non-authoritative evidence). |

The verifier is implemented separately from LLM code. It evaluates accepted assumptions, lifecycle state, temporal architecture and evidence freshness. The policy version and evaluated assumptions are persisted with the result.

---

## Telemetry and evidence trust

### OTLP ingestion

TraceLens accepts OTLP/HTTP JSON and protobuf for traces, metrics and logs. A project administrator creates a project-scoped credential. The raw token is returned at creation and only its SHA-256 hash is stored.

```mermaid
sequenceDiagram
  participant SDK as OpenTelemetry SDK / Collector
  participant API as TraceLens OTLP receiver
  participant AUTH as Credential validation
  participant DB as PostgreSQL evidence store
  participant UI as Telemetry workspace

  SDK->>API: POST /api/v1/otlp/v1/{traces|metrics|logs}
  API->>AUTH: Validate Bearer token hash, expiry and revocation
  AUTH-->>API: Credential's organization + project scope
  API->>API: Validate signal and resource scope
  API->>DB: Persist scoped evidence with trust metadata
  API-->>SDK: OTLP response + accepted/rejected headers
  UI->>API: Query registered service telemetry
  API->>DB: Select persisted evidence in project scope/time
  DB-->>UI: Traces, metrics, logs and provenance
```

Key controls:
- Credentials are project-scoped, expiring and revocable.
- Organization/project identity is derived from the credential, not trusted from caller-supplied resource attributes.
- Supplied organization/project attributes are checked for consistency.
- Services must already be registered in the target project.
- Production credentials require an explicit trust review; synthetic-lab credentials are classified separately.
- Client-provided synthetic markers can downgrade trust, not promote data to authoritative.
- Credential classification is administrative metadata, not cryptographic provider attestation.

### Trust model

| Evidence class | Interpretation |
|---|---|
| Authoritative provider evidence | Provider-sourced evidence that passed the applicable ownership, scope and verification requirements |
| Synthetic | Explicitly synthetic or lab-originated evidence; useful for demos and tests, not production truth |
| Unverified | Source or ownership cannot be sufficiently established |
| Corroborated | Evidence classification used by analytics where the persisted evidence model supports corroboration |

TraceLens keeps evidence provenance visible. A connected provider does not automatically make every record authoritative. Prometheus, Tempo and Loki integrations are optional; external provider data is withheld where authenticated ownership/scope cannot be established.

### OTLP endpoints

- `POST /api/v1/otlp/v1/traces`
- `POST /api/v1/otlp/v1/metrics`
- `POST /api/v1/otlp/v1/logs`

All require `Authorization: Bearer <project-credential>`.

---

## Project analytics and incident workspaces

### Project analytics

`GET /api/v1/projects/{project_id}/analytics` returns bounded project-scoped analytics. Filters include:
- Start/end time (maximum seven-day window).
- Registered service.
- Environment and region.
- Evidence classification: production, synthetic, unverified or corroborated.

The response includes effective scope, interval, classification/authority, completeness/freshness, signal and incident counts, bounded time-series samples, services and linked incidents.

Important interpretation details:
- Trace counts represent persisted span evidence, not request throughput.
- Error ratios use explicit OTLP span error status.
- Latency is computed only from valid span timing/duration fields.
- No availability/SLO percentage is fabricated without a defensible denominator.
- Sample caps and incomplete scopes are disclosed; missing values are not silently converted to zero.
- Incident classification is derived from persisted linked evidence, not untrusted alert payload labels.

### Incident workspace

`GET /api/v1/incidents/{incident_id}/workspace` returns authorized incident-linked context such as affected services, alerts, evidence provenance, architecture events, saved investigations, follow-ups, confirmed outcomes and source-attributed timeline.

### User-facing workspaces

The React application is organized around a unified SRE workspace with:
- Project overview and analytics.
- Incidents and incident detail/workspace.
- Evidence and telemetry.
- Investigations and agent investigation feed.
- Architecture/service observability.
- Experience memory.
- Post-mortems and reports.
- Team and settings, including organization access, project membership, invitations, OTLP credentials and alert keys.

UI components are under `frontend/src/components/`; the API client and response types are in `frontend/src/lib/api.ts`.

---

## Multi-tenancy and access control

TraceLens uses organization and project boundaries throughout the API and data model.

- Authentication uses bearer access tokens.
- Users belong to organizations and projects through explicit membership/role records.
- Project-scoped reads and writes validate both membership and resource ownership.
- Organization/project administrators manage members, invitations and ingestion credentials according to role.
- Invitation creation is serialized to protect against concurrent duplicate active invitations.
- Invitation revocation is supported.
- OTLP credentials are scoped to a project and do not accept client-provided tenant IDs as authority.
- Alert ingestion keys are separately managed and revocable.
- Project archive/deletion is intentionally not exposed until a lifecycle policy can preserve and govern associated incidents, evidence, outcomes and credentials.

See [Security documentation](docs/SECURITY.md).

---

## Background jobs and reliability

Long-running investigations can be enqueued and executed by a separate PostgreSQL-backed worker.

```mermaid
stateDiagram-v2
  [*] --> queued
  queued --> running: worker claims with row lock
  running --> completed: report persisted
  running --> queued: retryable failure / stale lease
  running --> failed: max attempts or permanent failure
  completed --> [*]
  failed --> [*]
```

The worker:
- Claims jobs using PostgreSQL row locks and `SKIP LOCKED`, allowing multiple worker replicas without duplicate claims.
- Tracks attempts and timestamps.
- Recovers stale running jobs after a lease timeout.
- Retries up to a bounded maximum.
- Persists the investigation run and job completion status.
- Avoids exposing provider response bodies in job errors/logs.

No Redis dependency is required for the investigation queue.

---

## Technology stack

| Layer | Technologies |
|---|---|
| Frontend | React, TypeScript, Vite, Tailwind CSS, Base UI, Lucide, Shiki |
| Backend | Python, FastAPI, Pydantic, SQLAlchemy |
| Database | PostgreSQL, Alembic |
| Agent orchestration | LangGraph |
| LLM provider | Groq-compatible Chat Completions API |
| Persistent experience memory | Hindsight Cloud (optional) + PostgreSQL fallback |
| Telemetry | OpenTelemetry OTLP/HTTP; optional Prometheus, Tempo, Loki and Grafana |
| Background processing | PostgreSQL-backed worker with row locks |
| Testing | Pytest, Ruff, Vitest, Testing Library, Playwright (optional E2E) |
| Deployment | Docker, Railway, GitHub Actions |

---

## Repository map

```text
Tracelens_AI/
├── backend/
│   ├── api.py                 # REST routes, auth/role checks and orchestration
│   ├── main.py                # FastAPI app, middleware, OTLP receiver, health/readiness
│   ├── config.py              # Typed environment configuration and safety validation
│   ├── database.py            # SQLAlchemy engine and sessions
│   ├── models.py              # Tenant, incident, architecture, evidence, memory and job models
│   ├── schemas.py             # Request/response validation
│   ├── security.py            # Authentication and password/token security
│   ├── worker.py              # Durable investigation worker
│   ├── services/
│   │   ├── analytics.py       # Bounded project analytics and classifications
│   │   ├── architecture.py    # Temporal architecture reconstruction
│   │   ├── assumptions.py     # Operational assumption lifecycle
│   │   ├── authorization.py   # Organization/project role enforcement
│   │   ├── evidence.py        # Evidence and provenance handling
│   │   ├── experience_memory.py # Hindsight integration + local recall/retention
│   │   ├── investigation.py   # LangGraph Lead/Challenger/Arbiter workflow
│   │   ├── otlp.py            # OTLP parsing and scoped evidence persistence
│   │   ├── simulation.py      # Controlled, isolated investigation scenarios
│   │   ├── telemetry.py       # Component telemetry/provider adapters
│   │   └── verifier.py        # Deterministic remediation verification
│   └── tests/                 # Backend regression, trust, workflow and policy tests
├── frontend/
│   ├── src/App.tsx
│   ├── src/components/        # SRE workspace, dashboards and feature workspaces
│   ├── src/lib/api.ts         # Typed API client
│   └── package.json
├── migrations/                # Alembic migration history
├── examples/tracelens-e2e-lab/
│   ├── applications/          # Synthetic Orders API and Legacy Worker
│   ├── infrastructure/        # Optional local observability stack configuration
│   ├── scripts/               # Setup, scenarios and telemetry receipt verification
│   ├── tests/                 # Lab contracts and optional browser/live tests
│   ├── README.md
│   └── TRACE_LENS_GUIDE.md
├── docs/
│   ├── ARCHITECTURE.md
│   ├── OBSERVABILITY_ANALYTICS.md
│   ├── SECURITY.md
│   ├── TELEMETRY_PROVIDER_TRUST.md
│   ├── TESTING.md
│   └── challenger-simulation-otlp-integration-map.md
├── .github/workflows/
│   ├── ci.yml
│   └── e2e-lab.yml
├── Dockerfile
├── docker-compose.yml
├── railway.json
├── pyproject.toml
└── README.md
```

---

## Run locally

### Prerequisites

- Python 3.12+
- Node.js 22+
- Docker + Docker Compose
- PostgreSQL (Docker Compose provides a local PostgreSQL 16 instance)

### 1. Clone and configure

```bash
git clone https://github.com/haritejameesala/Tracelens_AI.git
cd Tracelens_AI
cp .env.example .env
```

Set a unique local `AUTH_SECRET` (at least 32 characters). Never commit `.env`.

### 2. Start PostgreSQL

```bash
docker compose up -d postgres
```

The compose file maps local PostgreSQL to port `55432` and persists data in a named volume.

### 3. Install backend and migrate

```bash
python -m venv .venv
# Linux / macOS
source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1

python -m pip install --upgrade pip
pip install -e ".[dev]"
python -m alembic upgrade head
```

### 4. Start the API

```bash
python -m uvicorn backend.main:app --reload
```

- API: http://localhost:8000
- Swagger UI: http://localhost:8000/docs
- Health: http://localhost:8000/api/v1/health
- Readiness: http://localhost:8000/api/v1/ready

### 5. Start the frontend

In a second terminal:

```bash
cd frontend
cp .env.example .env
npm ci
npm run dev
```

Open http://localhost:5173. Set `VITE_API_BASE_URL=http://localhost:8000` if the API is not on the default origin.

### 6. Register and create a project

Use the registration screen to create the first organization/user, sign in, then create or select a project. Register the services/components you intend to observe. Project creation and administration are role-gated.

---

## Configure AI and memory providers

Example environment variables (see [.env.example](.env.example) for the full list):

```env
APP_ENV=development
DATABASE_URL=postgresql+psycopg://tracelens:tracelens@127.0.0.1:55432/tracelens
AUTH_SECRET=replace-with-a-unique-random-secret-at-least-32-characters

GROQ_API_KEY=
GROQ_BASE_URL=https://api.groq.com/openai/v1

HINDSIGHT_API_KEY=
HINDSIGHT_BASE_URL=https://api.hindsight.ai

TELEMETRY_MODE=synthetic
```

- Set `GROQ_API_KEY` to enable Lead and Challenger LLM calls.
- Set `HINDSIGHT_API_KEY` to enable external experience recall and retention.
- Without these keys, deterministic workflows and local PostgreSQL fallback paths remain available; the report indicates unavailable providers rather than pretending they ran.
- Never put provider keys in the frontend environment or commit them to Git.

---

## API overview

The API is rooted at `/api/v1`. The OpenAPI page at `/docs` is the definitive request/response contract for the running version.

| Area | Representative endpoints |
|---|---|
| Authentication | `POST /auth/register`, `POST /auth/login`, `GET /auth/me` |
| Organization | `GET/PUT /organizations/me`, `GET /organizations/members` |
| Projects | `POST/GET /projects`, `PUT /projects/{project_id}` |
| Membership/invitations | `GET /projects/{id}/members`, `PATCH/DELETE /projects/{id}/members/{user_id}`, `POST/GET/DELETE /projects/{id}/invitations`, `POST /invitations/accept` |
| Components | `POST/GET /components` |
| Incidents | `POST/GET /incidents`, `GET /incidents/{id}/workspace`, `POST /incidents/{id}/resolve` |
| Alerts/follow-ups | `POST /alerts/ingest`, `POST /alerts/alertmanager`, `GET /alerts`, `POST /alerts/{id}/{action}`, `GET/POST /follow-ups` |
| Evidence | `POST/GET /evidence` |
| Architecture | `POST /architecture/events`, `GET /architecture/components/{id}/state`, `GET /architecture/components/{id}/events` |
| Remediation and assumptions | `POST /remediations`, `GET /remediations/search`, `POST /remediations/{id}/preconditions`, `POST /assumptions/{id}/lifecycle` |
| Verification | `POST /verification`, `GET /verification/{id}` |
| Investigation | `POST /incidents/{id}/investigations`, `GET /incidents/{id}/investigations`, `GET /investigations/{id}` |
| Background jobs | `POST /incidents/{id}/investigation-jobs`, `GET /investigation-jobs/{id}` |
| Memory | `GET /outcomes`, `POST /outcomes/{id}/retain`, `POST /memory/recall` |
| OTLP | `POST /otlp/v1/traces`, `POST /otlp/v1/metrics`, `POST /otlp/v1/logs` |
| Telemetry | `GET /telemetry/components/{id}`, `GET /projects/{id}/telemetry/services` |
| Analytics | `GET /projects/{id}/analytics` |
| Simulation | `POST /projects/{id}/simulations/{scenario_key}/investigations` |

Authenticated endpoints require a bearer access token unless explicitly documented otherwise. OTLP endpoints require a project-scoped OTLP bearer credential. See Swagger for exact schemas, query parameters and status codes.

---

## Run the end-to-end lab

The [TraceLens E2E Lab](examples/tracelens-e2e-lab/README.md) is a synthetic Orders API and Legacy Worker that emits real OpenTelemetry signals to a TraceLens project. It has an isolated workload database and can demonstrate normal traffic and controlled failure scenarios.

- [Full dashboard setup guide](examples/tracelens-e2e-lab/TRACE_LENS_GUIDE.md)
- [Lab README](examples/tracelens-e2e-lab/README.md)
- [Demo walkthrough](examples/tracelens-e2e-lab/DEMO_GUIDE.md)
- [Scenario documentation](examples/tracelens-e2e-lab/scenarios/SCENARIO.md)

The lab supports creating separate project-scoped synthetic credentials for Orders API and Worker, sending traces/metrics/logs, generating controlled synthetic database-exhaustion failures, and verifying persisted telemetry receipt. The optional local Prometheus/Tempo/Loki/Grafana stack is separate from direct OTLP delivery to TraceLens.

For the dashboard flow, create a dedicated project, register `orders-api` and `legacy-worker`, create two **Synthetic lab** OTLP credentials, and place the tokens in the ignored local `.env`. Never use production credentials or real customer data for the lab.

---

## Operational memory

Operational memories are confirmed incident outcomes in PostgreSQL. The same
structured snapshot is sent to the project-specific Hindsight bank as searchable
metadata; Hindsight is not the source of truth and never makes Arbiter decisions.
Retention state, retry deadlines, corrections, and version snapshots are
durable. The worker retries due operations using row locks and the stable
outcome UUID as the provider document identifier.

Open **Memory Explorer** from the workspace navigation after selecting a
project. It provides confirmed memory search and provenance, version history,
retention operations, architecture snapshot comparisons, persisted Memory
Critic conflicts, and remediation execution/evidence-review records. Conflict
findings are advisory and require a project administrator to resolve. A
remediation record remains `unverified` until a reviewer supplies scoped,
authoritative evidence and an explicit rationale. Rates and recovery averages
remain unavailable when no reviewed measurements exist.

See [Operational memory](docs/OPERATIONAL_MEMORY.md) for API contracts,
lifecycle semantics, evaluation inputs, and known limitations.

## Testing and quality

### Backend

```bash
pytest
ruff check backend
```

The CI backend job provisions PostgreSQL, installs the project, applies all Alembic migrations, runs Pytest and checks Ruff.

### Frontend

```bash
cd frontend
npm ci
npm test -- --run
npm run build
```

### End-to-end lab

The lab includes deterministic sample contracts, telemetry receipt checks, setup security tests, optional Playwright browser tests and opt-in live checks. See [Lab testing guide](examples/tracelens-e2e-lab/TESTING.md) and [Testing documentation](docs/TESTING.md).

### What CI verifies

- Backend dependency installation.
- PostgreSQL-backed Alembic migration to head.
- Backend test suite and Ruff lint.
- Frontend dependency installation, Vitest tests and production build.

A green CI run verifies the tested code paths in CI; it does not replace a live provider test, a production smoke test or an end-to-end user acceptance test.

---

## Deployment

The repository contains Docker and Railway configuration:
- Root `Dockerfile` packages the backend.
- `railway.json` configures the backend health check at `/api/v1/ready`.
- Frontend has its own Dockerfile and Railway configuration.
- Worker runs as a separate process using `python -m backend.worker`.
- PostgreSQL is the durable application database.

A typical Railway topology is:

```mermaid
flowchart LR
  INTERNET["Users / OTLP workloads"]
  FE["Frontend service"]
  BE["FastAPI backend service"]
  WK["Investigation worker service"]
  DB[("Railway PostgreSQL")]
  EXT["Groq / Hindsight (optional)"]
  INTERNET --> FE
  INTERNET --> BE
  FE --> BE
  BE --> DB
  WK --> DB
  WK --> EXT
  BE --> EXT
```

Configure the same PostgreSQL database URL for backend and worker. Apply migrations before the API is considered ready. Configure secrets in the deployment platform, not in repository files. Set production `APP_ENV=production`, a unique `AUTH_SECRET` of at least 32 characters, and a non-synthetic telemetry mode with the required provider configuration. Keep database backups and test restore procedures before risky migrations.

---

## Security and limitations

- PostgreSQL is the only application database; Hindsight is an external memory provider, not a replacement database.
- Tenant/project scoping is enforced server-side. Do not rely on client-supplied tenant IDs.
- OTLP tokens are stored as hashes, expire and can be revoked. Plaintext is returned only at creation.
- Production OTLP credentials require trust review. Synthetic lab credentials must never be reused for production.
- Model input is bounded and treated as untrusted data; structured outputs are validated.
- Model output does not authorize remediation.
- External provider telemetry is not automatically trusted simply because a provider is reachable.
- The sample lab is synthetic. Do not use it to send customer data or to create production incidents.
- Hindsight/Groq require valid external configuration and network access. Their absence is visible in report status.
- Analytics are bounded and disclose when samples or inventories are capped.
- TraceLens does not claim an SLO/availability percentage without a defensible denominator.
- The current project deliberately avoids project deletion/archive until data lifecycle and retention rules can be applied safely.

Report security issues privately to the repository maintainer rather than publishing credentials or exploit details in an issue.

---

## Roadmap

The following are product directions, not claims that they are already shipped:
- More provider-specific ownership verification and signed ingestion identity.
- Richer incident correlation and alert deduplication.
- Automated execution of fair, equivalent model/provider evaluations; the current operational-memory benchmark scores measured adapter output but does not launch all four retrieval paths.
- More granular investigation traceability and human feedback capture.
- SLO-aware analytics once reliable service-level denominators and objectives are modelled.
- Stronger end-to-end tests against isolated, production-like deployments.

---

## Documentation

| Document | What it covers |
|---|---|
| [Architecture](docs/ARCHITECTURE.md) | Runtime architecture and trust boundaries |
| [Observability analytics](docs/OBSERVABILITY_ANALYTICS.md) | Analytics filters, classification, caps and interpretation |
| [Security](docs/SECURITY.md) | Secrets, evidence trust and safety boundaries |
| [Telemetry provider trust](docs/TELEMETRY_PROVIDER_TRUST.md) | OTLP credential and evidence trust model |
| [Operational memory](docs/OPERATIONAL_MEMORY.md) | Structured memories, retention, versions, conflict review, effectiveness and benchmark scoring |
| [Testing](docs/TESTING.md) | Test strategy and verification |
| [Challenger integration map](docs/challenger-simulation-otlp-integration-map.md) | Selective integration decisions and exclusions |
| [E2E Lab](examples/tracelens-e2e-lab/README.md) | Synthetic workload and demo |
| [E2E dashboard guide](examples/tracelens-e2e-lab/TRACE_LENS_GUIDE.md) | Project, credential and telemetry walkthrough |

---

## Why this matters

TraceLens is built around a practical SRE question:

> **A fix worked before. What has changed since then, and can we prove it is still safe now?**

By combining persistent operational experience, observability evidence, temporal architecture and deterministic verification, TraceLens aims to turn incident response from repeated rediscovery into a continuously improving, auditable engineering workflow.

