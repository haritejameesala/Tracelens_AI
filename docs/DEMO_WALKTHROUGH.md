# TraceLens visual demo walkthrough

> A judge-facing guide to three selected product screenshots captured from the authenticated E2E Lab workspace. All records shown are synthetic.

**Live application:** [TraceLens](https://tracelens-frontend-production.up.railway.app)  
**API reference:** [OpenAPI / Swagger](https://tracelensai-production.up.railway.app/docs)  
**Architecture:** [System architecture](ARCHITECTURE.md) · [Hindsight lifecycle](HINDSIGHT_DEMO.md)

## Selected product screenshots

### 1. Deterministic remediation verification

![TraceLens deterministic verification screen](../screenshots/02-deterministic-verification.webp)

The verifier returns a red `CONTRADICTED` verdict and identifies the violated assumptions behind the historical remediation. The example demonstrates the central safety boundary: an old recommendation is not trusted merely because it worked before; its assumptions are checked against current architecture and evidence. The verdict is deterministic, not selected by the language model or recalled memory.

### 2. Temporal architecture history

![TraceLens architecture history screen](../screenshots/03-architecture-history.webp)

The architecture view exposes the Orders API and its recorded dependencies, including PgBouncer. Use it to explain why remediation applicability depends on the architecture state and time being evaluated, rather than on a static diagram or historical memory alone.

### 3. Memory relationship graph

![TraceLens memory relationship graph](../screenshots/08-memory-relationship-graph.webp)

The graph visualises relationships among incident context, remediation and lessons learned. It gives judges a quick visual model of how operational knowledge is connected and explored. A graph relationship is not, by itself, proof of successful Hindsight provider retention or recall; provider status and retention/recall records must be inspected separately.

## Suggested live demonstration sequence

1. **Start with verification.** Show the `CONTRADICTED` verdict and walk through the two violated assumptions.
2. **Explain the architecture context.** Open Architecture history and trace the Orders API dependencies, including PgBouncer.
3. **Show the memory model.** Use the relationship graph to explain how incident context, remediation and lessons are connected.
4. **Connect the learning loop.** Explain that engineers confirm outcomes, confirmed experience is retained, later investigations can recall it, and the deterministic verifier checks historical assumptions against current evidence.

## Evidence integrity

- Label E2E Lab records as synthetic.
- Do not describe a PostgreSQL fallback result as Hindsight provider recall.
- For Hindsight retention proof, show a successful provider-backed retention state.
- For Hindsight recall proof, show provider status, a later investigation, and the returned memory's relationship to the earlier confirmed outcome.
- Keep tokens, API keys, email addresses and private identifiers out of public screenshots.
- Keep current architecture/evidence verification separate from historical memory retrieval.

## Core narration

> “TraceLens preserves engineer-confirmed operational experience, brings relevant history into later investigations, and then checks whether the old remediation assumptions still hold in the system as it exists now. Memory informs the investigation; current evidence and deterministic verification constrain the decision.”
