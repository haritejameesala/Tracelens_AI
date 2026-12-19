# TraceLens architecture

TraceLens is a multi-tenant SRE incident-response platform that connects production signals, durable incident records, agent-assisted investigation, persistent operational memory and deterministic remediation verification. This document describes the implemented system. It does not propose a replacement architecture.

## System architecture

The diagram below is the end-to-end system view supplied for the project and aligned with the current repository implementation.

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

### Data and responsibility boundaries

| Layer | Implementation responsibility | Boundary |
|---|---|---|
| Production systems | Applications and services emit telemetry; alerting systems report incidents | External inputs are not trusted solely because they contain resource attributes |
| FastAPI API | Authentication, organization/project authorization, request validation and orchestration | Tenant and project scope are resolved from persisted authenticated records |
| OTLP ingestion | Accepts traces, metrics and logs; normalizes signals into evidence records | Project-scoped credentials establish ingestion scope; evidence authority depends on credential trust classification |
| PostgreSQL | Incidents, evidence, temporal architecture events, confirmed outcomes, reports, jobs, memory versions and retry state | Durable system of record |
| Background worker | Claims and executes investigation and retention jobs | Database-backed claiming, leases and retry scheduling; no in-memory-only job state |
| LangGraph | Coordinates collection, Lead, Challenger, arbitration and report generation | Model-generated hypotheses remain advisory |
| Hindsight | Stores and retrieves semantically relevant confirmed operational experiences | Historical context only; not current evidence or authorization |
| Deterministic verifier | Evaluates persisted accepted remediation assumptions against temporal architecture and eligible evidence | Verdict is deterministic and separate from LLM reasoning |
| React workspace | Incident, observability, architecture, investigation, verification and Memory Explorer screens | Provider credentials remain server-side; engineers review and confirm outcomes |

## Investigation workflow

The investigation graph is implemented in `backend/services/investigation.py`. It is a stateful LangGraph workflow, not a single prompt call.

```mermaid
flowchart TD
  A([Investigation requested]) --> B[Resolve authenticated tenant, project and incident scope]
  B --> C[Collect persisted evidence, telemetry references and architecture state]
  C --> D[Recall relevant Hindsight experiences and local outcomes]
  D --> E[Lead investigator builds hypotheses and diagnostic checks]
  E --> F[Blind Challenger independently reviews incident facts]
  F --> G[Falsification Challenger tests claims, evidence and missing context]
  G --> H[Deterministic arbitration]
  H --> I[Remediation applicability verifier]
  I --> J[Persist structured report and provenance]
  J --> K([Engineer reviews and decides])
```

| Stage | Responsibility |
|---|---|
| Scope resolution | Confirms authenticated organization, project, incident and component relationships |
| Context collection | Loads incident facts, persisted evidence, telemetry references, current architecture, architecture events and remediation candidates |
| Experience recall | Queries the project's Hindsight bank when configured and obtains local PostgreSQL outcomes as a separately identified fallback |
| Lead investigator | Produces a structured incident summary, hypotheses, rationales, evidence references and diagnostic checks |
| Blind Challenger | Independently reviews incident facts and considers alternative hypotheses |
| Falsification Challenger | Identifies unsupported claims, contradictions, missing evidence and invalid evidence references |
| Arbitration | Evaluates investigation support and human-triage needs; does not turn model output into a remediation authorization |
| Remediation verifier | Checks accepted assumptions against the selected temporal architecture state and eligible evidence |
| Report persistence | Saves the structured report, provenance, evidence references and verification results |

The Lead and Challenger stages assist reasoning. They do not write authoritative provider evidence or directly select the deterministic verifier's verdict. Missing model configuration can leave the workflow in evidence-only behavior; missing or insufficient evidence must not be replaced with fabricated certainty.

## Hindsight learning lifecycle

TraceLens retains engineer-confirmed outcomes, not every alert or unverified model response.

```mermaid
flowchart LR
  A[Incident investigated] --> B[Engineer confirms outcome]
  B --> C[Persist structured outcome in PostgreSQL]
  C --> D[Durable retention job]
  D --> E[Retain in organization/project Hindsight bank]
  E --> F[Later related incident]
  F --> G[Scoped Hindsight recall]
  G --> H[Lead receives historical context]
  H --> I[Current evidence and architecture checked]
  I --> J{Historical remediation still supported?}
  J -->|Yes| K[APPLICABLE]
  J -->|No, authoritative contradiction| L[CONTRADICTED]
  J -->|Insufficient evidence| M[REQUIRES_REVALIDATION]
```

- PostgreSQL stores the confirmed outcome, typed snapshot, provenance, version and retry state before provider retention.
- Hindsight bank identifiers are derived server-side from organization and project IDs.
- The confirmed outcome UUID is the stable provider `document_id`; retry uses replace/upsert semantics.
- Recall results are checked against the expected organization, project, component and environment scope.
- PostgreSQL full-text recall is a resilience fallback and remains labelled `postgresql_fallback`.
- A recalled experience is historical context. It does not become current evidence or an accepted assumption because it was retrieved.

See [Operational memory](OPERATIONAL_MEMORY.md) for the memory schema, provider requests, retention lifecycle, corrections, Memory Critic, conflict handling and remediation effectiveness.

## Temporal architecture and deterministic verification

TraceLens records architecture changes as events. The architecture service in `backend/services/architecture.py` reconstructs state using two time dimensions:

- **Valid time:** when the architecture fact was true in the observed system.
- **Known/recorded time:** when TraceLens had recorded or learned that fact.

This distinction allows an investigation to evaluate the system as it existed at a historical time and the information available at a chosen knowledge cutoff. The ledger models component attributes, dependencies and identity assertions, including superseding events and conflicting assertions.

### Typed remediation assumptions

A remediation can define structured preconditions attached to a component and environment/region scope. Assumptions include a target attribute or dependency, predicate, expected value, required flag, freshness TTL, lifecycle state and source provenance.

The lifecycle is auditable:

```text
candidate -> evidence_linked -> corroborated -> accepted
     \-> rejected
```

Only required, accepted assumptions become verifier preconditions. Implicit assumptions are not inferred from remediation prose.

### Evidence eligibility

The verifier in `backend/services/verifier.py` checks scope and time as well as the evidence's authority and content. Evidence must match the evaluated environment/region, be known by the knowledge cutoff, be observed by the evaluation time, be provider-sourced and authoritative, have a verification timestamp, and remain within the assumption's freshness TTL. The evidence payload must support the architecture event it references.

| Verdict | Deterministic meaning |
|---|---|
| `APPLICABLE` | Every required accepted precondition is supported by eligible evidence in the evaluated scope and time. |
| `CONTRADICTED` | At least one required precondition is authoritatively established as violated. |
| `REQUIRES_REVALIDATION` | Evidence is missing, stale, conflicting, out of scope or insufficient; or no accepted required preconditions are available to evaluate. |

The verifier persists its policy version, evaluated scope, evidence/event references and per-assumption reasoning. It does not execute a remediation or call a production control plane. An `APPLICABLE` verdict is not a guarantee of incident resolution.

## Observability ingestion and evidence trust

### OTLP

The API accepts OTLP/HTTP JSON and protobuf for traces, metrics and logs. Project admins create project-specific ingest credentials. The raw token is returned once; only its hash is stored. Credentials can expire or be revoked.

At ingestion, TraceLens derives organization and project scope from the credential record. Supplied resource attributes cannot override that scope. Service resolution is constrained to the credential's project. Persisted evidence includes source, scope, authority/classification and timestamps. Production trust classification requires explicit administrator review; synthetic lab credentials remain synthetic.

### External query providers

Prometheus, Tempo and Loki configuration can expose connectivity and bounded query diagnostics. Provider labels and resource attributes are selectors, not authenticated ownership. Because the current integration does not establish a trusted provider-to-project ownership boundary for external samples, those samples are withheld rather than promoted to project evidence. Project-scoped OTLP ingestion is the trusted ingestion path described by the current implementation.

### Alerts and analytics

Alert ingestion includes an Alertmanager-compatible endpoint. Alerts can be acknowledged, resolved, reopened and linked to incidents. Follow-ups track ownership/status. Project analytics aggregate persisted scoped records with bounded results and expose freshness, sampling and completeness metadata rather than silently treating missing data as zero.

## Runtime and persistence

- API entry point: `backend/main.py`; versioned routes and orchestration: `backend/api.py`.
- Worker entry point: `backend/worker.py`; it processes durable investigation and retention jobs.
- Database models: `backend/models.py`; schema evolution: `migrations/versions/`.
- The worker uses PostgreSQL-backed job state and locking/leases. It does not require Redis for the documented job lifecycle.
- The application database and E2E Lab database are separate.

## Implementation entry points

| Concern | Source |
|---|---|
| API and application | `backend/api.py`, `backend/main.py` |
| Authentication and authorization | `backend/security.py`, project-scoped API dependencies |
| Investigation graph | `backend/services/investigation.py` |
| Hindsight retain/recall and local fallback | `backend/services/experience_memory.py` |
| Confirmed memory snapshot and fingerprint | `backend/services/operational_memory.py` |
| Retention worker lifecycle | `backend/services/memory_retention.py`, `backend/worker.py` |
| Memory Critic | `backend/services/memory_critic.py` |
| Temporal architecture | `backend/services/architecture.py` |
| Assumption lifecycle | `backend/services/assumptions.py` |
| Deterministic verifier | `backend/services/verifier.py` |
| OTLP normalization and persistence | `backend/services/otlp.py` |
| Telemetry queries and analytics | `backend/services/telemetry.py`, `backend/services/analytics.py` |
| Frontend workspace | `frontend/src/components/BackendWorkspace.tsx` |
| Memory Explorer | `frontend/src/components/MemoryExplorer.tsx` |

## Operational constraints

- Hindsight Cloud access is optional and requires a valid API key. Provider availability and non-empty recall must be demonstrated live; mocks do not establish it.
- Hindsight retain/recall is implemented; Hindsight `reflect()` is not currently called.
- PostgreSQL fallback must not be described as Hindsight provider recall.
- Synthetic E2E Lab evidence and report-local adversarial simulation data must remain labelled synthetic.
- External Prometheus/Tempo/Loki samples are withheld until project ownership can be authenticated.
- Architecture fingerprints cover modeled component state; they do not include unmodeled deployment/configuration versions.
- The Memory Critic's near-duplicate detection uses lexical overlap, not embedding-based semantic similarity.
- Effectiveness and recurrence classifications require engineer review and scoped evidence.
- TraceLens supports investigation and review; it does not automatically execute production remediation.
