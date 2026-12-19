# TraceLens visual demo walkthrough

> A judge-facing guide to the visible TraceLens product experience. The screenshots in this document are real captures supplied from the authenticated E2E Lab workspace and are stored in the repository-level `screenshots/` directory.

**Live application:** [TraceLens](https://tracelens-frontend-production.up.railway.app)  
**API reference:** [OpenAPI / Swagger](https://tracelensai-production.up.railway.app/docs)  
**Architecture:** [System architecture](ARCHITECTURE.md) · [Hindsight lifecycle](HINDSIGHT_DEMO.md)

## Screenshot gallery

### 1. Experience memory and retrieval

![TraceLens experience memory and retrieval screen](../screenshots/01-memory-retrieval.webp)

The screen shows the experience-memory interface and a returned local experience. The provider status is `connected_empty`, so this capture demonstrates the **local PostgreSQL fallback and provider-status transparency**, not a successful Hindsight provider recall. Do not use this screenshot as proof that Hindsight returned the displayed memory.

### 2. Deterministic remediation verification

![TraceLens deterministic verification screen](../screenshots/02-deterministic-verification.webp)

The example shows a historical recommendation to increase direct PostgreSQL connection-pool limits, followed by a deterministic `CONTRADICTED` verdict because the current architecture evidence says the Orders API uses a direct connection mode and the PostgreSQL primary dependency. The important product distinction is that historical recommendations are advisory; the current verifier evaluates their assumptions against current architecture/evidence.

### 3. Temporal architecture history

![TraceLens architecture history screen](../screenshots/03-architecture-history.webp)

The architecture view exposes registered services and recorded dependencies for the Orders API. Use it to explain why remediation applicability depends on the architecture state and time being evaluated, rather than on a static diagram or a historical memory alone.

### 4. Alert ingestion and operations

![TraceLens alerts screen](../screenshots/04-alerts.webp)

The alerts view shows an active synthetic pool-pressure alert and a resolved PostgreSQL connection-exhaustion alert, along with alert acknowledgement/resolution controls and the provider-ingest-key area. The records shown are synthetic demo data.

### 5. Incident evidence and resolution workflow

![TraceLens incident resolution screen](../screenshots/05-incident-resolution.webp)

The incident workspace brings incident selection, evidence attachment and engineer-confirmed resolution into one flow. The resolution form records confirmed root cause, action taken, observed result and optional lessons. This is the human confirmation boundary for operational learning; an AI-generated hypothesis alone should not become a confirmed memory.

### 6. Evidence relationship graph

![TraceLens evidence relationship graph](../screenshots/07-evidence-relationship-graph.webp)

This graph visualises relationships among evidence concepts such as traces, logs, metrics, architecture, database and service context. Treat it as an exploration aid over the demo dataset, not as a substitute for inspecting source evidence and provenance.

### 7. Memory relationship graph

![TraceLens memory relationship graph](../screenshots/08-memory-relationship-graph.webp)

This graph visualises relationships among incident context, remediation and lessons. A graph relationship is not itself proof of Hindsight retention or recall; provider status and retention/recall records must be inspected separately.

## Suggested live demonstration sequence

1. **Start with the incident.** Identify the synthetic Orders API connection-pressure incident and show its service/environment context.
2. **Establish the operational context.** Open Alerts and Architecture history to show the alert and recorded service dependencies.
3. **Show the human confirmation boundary.** Explain that root cause, remediation and observed result are recorded by an engineer after investigation.
4. **Show memory behavior accurately.** Distinguish PostgreSQL fallback from Hindsight provider-backed retention and recall. For a Hindsight proof, show a successful provider status and a later recall tied to the earlier confirmed outcome.
5. **Show verification.** Open the deterministic verification view and explain why a historical fix can be contradicted by current architecture evidence.
6. **Close with the graphs.** Use the evidence and memory relationship graphs as navigation/inspection aids, not as independent correctness proofs.

## What these screenshots do and do not establish

| Screenshot | What it demonstrates | What it does not prove |
|---|---|---|
| Memory retrieval | Experience-memory UI, local fallback result, visible Hindsight status | Successful Hindsight provider recall |
| Verification | Historical remediation recommendation and deterministic contradiction example | That every remediation is safe or that the model authorises changes |
| Architecture history | Recorded service/dependency context | Complete discovery of every runtime dependency |
| Alerts | Synthetic alert records and alert workflow UI | Production alerting against customer infrastructure |
| Incident resolution | Evidence attachment and engineer-confirmed resolution form | That an unconfirmed AI hypothesis is promoted to memory |
| Evidence graph | Relationship visualisation | Evidence validity without source/provenance inspection |
| Memory graph | Memory relationship visualisation | Successful Hindsight retention or recall |

## Evidence integrity checklist

- Label E2E Lab records as synthetic.
- Never describe a PostgreSQL fallback result as Hindsight recall.
- For Hindsight retention proof, show a successful provider-backed retention state.
- For Hindsight recall proof, show provider status, the later investigation, and the returned memory's relationship to the earlier confirmed outcome.
- Keep tokens, API keys, email addresses and private identifiers out of public screenshots.
- Do not infer production readiness, security certification or universal reliability from a demo walkthrough.
- Keep current architecture/evidence verification separate from historical memory retrieval.

## Core narration

> “TraceLens preserves engineer-confirmed operational experience, brings relevant history into later investigations, and then checks whether the old remediation assumptions still hold in the system as it exists now. Memory informs the investigation; current evidence and deterministic verification constrain the decision.”
