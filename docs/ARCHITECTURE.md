# TraceLens architecture

TraceLens is an evidence-first, memory-augmented incident response platform. Its architecture separates telemetry ingestion, durable operational records, agent orchestration, historical experience recall and deterministic remediation verification.

## System context

```mermaid
flowchart TB
  subgraph Sources["Operational sources"]
    OTel["OpenTelemetry: traces, metrics, logs"]
    Alert["Alert providers"]
    Change["Architecture and service changes"]
  end
  subgraph Product["TraceLens"]
    Web["React + TypeScript workspace"]
    API["FastAPI API and authorization"]
    PG[("PostgreSQL")]
    Worker["Durable investigation worker"]
    Graph["LangGraph workflow"]
    Verifier["Deterministic verifier"]
  end
  subgraph Experience["Experience memory"]
    H["Hindsight bank"]
  end
  OTel --> API
  Alert --> API
  Change --> API
  Web <--> API
  API <--> PG
  API --> Worker --> Graph
  Graph <--> PG
  Graph <--> H
  Graph --> Verifier --> PG
  Graph --> API
```

## Component responsibilities

| Component | Responsibility | Trust boundary |
|---|---|---|
| React workspace | Incident, evidence, architecture, investigation, verification and memory views | User-facing; never stores provider secrets |
| FastAPI | Authentication, tenant/project authorization, API contracts and orchestration | Re-resolves ownership from persisted records |
| PostgreSQL | Incidents, evidence, architecture events, outcomes, reports, memory-retention state and jobs | Durable source of truth |
| OTLP receiver | Accepts scoped traces, metrics and logs | Requires project-scoped ingest credentials; telemetry is not automatically authoritative |
| LangGraph | Coordinates stateful investigation stages | LLM-generated hypotheses remain advisory |
| Hindsight | Retains and recalls confirmed operational experiences | Recall is historical context, not current-state authority |
| Deterministic Arbiter/verifier | Evaluates accepted assumptions against scoped evidence and temporal architecture | Produces supported, contradicted or revalidation-required outcomes |
| Worker | Processes durable investigation and memory-retention work | Uses database-backed claims/retries; no in-memory-only job assumption |

## Investigation workflow

```mermaid
flowchart TD
  A([Investigation requested]) --> B[Resolve authenticated tenant, project and incident scope]
  B --> C[Collect persisted evidence, telemetry references and architecture state]
  C --> D[Recall relevant Hindsight experiences]
  D --> E[Lead investigator builds hypotheses and diagnostic checks]
  E --> F[Blind Challenger independently reviews incident facts]
  F --> G[Falsification Challenger tests claims and evidence]
  G --> H[Deterministic Arbiter evaluates accepted assumptions]
  H --> I[Temporal remediation verifier checks current architecture]
  I --> J[Persist report and provenance]
  J --> K([Engineer reviews and decides])
```

The implementation is a stateful LangGraph workflow, not a single prompt call. Each stage contributes to the investigation state and the report. The graph's model stages assist reasoning; they do not authorize production changes. The deterministic verifier evaluates persisted assumptions and evidence separately.

## Hindsight learning lifecycle

```mermaid
flowchart LR
  A[Incident investigated] --> B[Engineer confirms outcome]
  B --> C[Persist typed outcome in PostgreSQL]
  C --> D[Durable retention work]
  D --> E[Retain in scoped Hindsight bank]
  E --> F[Later related incident]
  F --> G[Scoped Hindsight recall]
  G --> H[Lead receives historical context]
  H --> I[Current evidence and architecture rechecked]
  I --> J{Old remediation still supported?}
  J -->|Yes| K[Show applicable recommendation]
  J -->|Contradicted| L[Flag contradiction]
  J -->|Insufficient evidence| M[Require revalidation / human triage]
```

### Memory trust model

- Only engineer-confirmed outcomes are promoted as confirmed operational experience.
- PostgreSQL is the durable record for the outcome, provenance, version and retry state.
- Hindsight is the semantic memory/recall layer.
- Recall is checked against tenant, project, component and environment scope.
- Historical memory does not become current evidence merely because it was retrieved.
- The deterministic verifier checks whether assumptions remain true in the current architecture.
- If Hindsight is unavailable or not configured, PostgreSQL recall is a resilience fallback. It must not be presented as a successful Hindsight-provider recall.

## Temporal architecture

TraceLens distinguishes **valid time** (when a fact was true in the observed system) from **known/recorded time** (when the platform learned or recorded that fact). This lets the verifier evaluate an assumption against the architecture that existed at the relevant time and the evidence available at the investigation's knowledge cutoff. A past remediation can therefore be marked contradicted or require revalidation after a topology, dependency or configuration change.

## Data and trust flow

1. A project-scoped OTLP credential authenticates telemetry ingestion and constrains the service/project context.
2. Telemetry, evidence, alerts and architecture events are persisted with their scope and provenance.
3. An investigation loads only authorized, relevant records.
4. Hindsight recall supplies historical context after metadata scope checks.
5. Lead and Challenger stages generate and test hypotheses.
6. The Arbiter and verifier evaluate accepted assumptions and eligible evidence.
7. The structured report is persisted for engineer review.
8. A confirmed incident outcome is written to PostgreSQL and queued for Hindsight retention.

## Repository entry points

| Area | Entry point |
|---|---|
| API application | `backend/api.py` |
| Investigation workflow | `backend/services/investigation.py` |
| Hindsight adapter | `backend/services/experience_memory.py` |
| Confirmed outcome builder | `backend/services/operational_memory.py` |
| Remediation verifier | `backend/services/verifier.py` |
| Database evolution | `migrations/versions/` |
| Frontend workspace | `frontend/src/components/BackendWorkspace.tsx` |
| Synthetic E2E workload | `examples/tracelens-e2e-lab/` |

## Operational limitations

- Hindsight recall is advisory and depends on configured provider access; PostgreSQL fallback is not the same as Hindsight.
- TL0037 controlled adversarial simulation produces report-local synthetic signals. It does not prove provider retention, live recall or production verification.
- Synthetic E2E Lab evidence must remain labelled synthetic.
- A verification result is bounded by the available persisted evidence and architecture history; missing information should lead to revalidation, not an invented pass.
- TraceLens supports engineer review and decision-making; it does not automatically execute production remediation.
