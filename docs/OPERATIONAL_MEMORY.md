# Operational memory and remediation intelligence

TraceLens treats PostgreSQL as the durable record of confirmed operational
outcomes. Hindsight Cloud is an optional semantic retrieval layer. A recalled
memory is advisory historical context: it cannot create accepted assumptions,
authoritative evidence, or an Arbiter verdict.

## Structured memory and provenance

When an engineer resolves an incident with a confirmed outcome, the backend
stores a typed structured snapshot on `incident_outcomes`. It includes tenant,
project, component, environment, incident/outcome IDs, evidence references,
architecture fingerprint/snapshot, persisted accepted assumptions, remediation,
outcome, lessons, confirmation time, version, source and provenance. Accepted
assumptions are included only when their persisted lifecycle is `accepted` and
their source rows link to the same incident or its scoped evidence. Hindsight
receives the structured object as JSON-serialized string values in provider
metadata (the Hindsight Cloud `MemoryItem.metadata` contract is a string map);
narrative outcome fields are not used to infer assumptions.

Legacy outcomes are backfilled with their persisted incident/component scope,
title, description, scoped evidence references and explicit empty architecture
snapshot/assumptions where historical data cannot support reconstruction.
Environment is left unknown when it was not persisted historically; current
component state is not copied as past fact. The backfill does not invent a
fingerprint or claim that historical architecture is known.

## Retention lifecycle

Retention is a PostgreSQL-backed outbox on the confirmed outcome row:

```text
pending -> processing -> retained
                     -> failed -> processing -> retained
                     -> not_configured (scheduled for retry if configuration is added)
```

The outcome UUID is the stable Hindsight document ID and uses the documented
`update_mode: replace` behavior. Hindsight's synchronous retain response does
not return a fact ID, so TraceLens validates `success`, `bank_id`, `items_count`
and `async` and records the stable document ID as the provider identity.
`memory_attempt_count`,
`memory_attempted_at`, `memory_next_attempt_at`, `memory_processing_started_at`,
and a bounded exception category are persisted. Backoff starts at 30 seconds,
doubles by attempt, and caps at six hours. Missing Hindsight configuration uses
a one-hour retry interval. The worker claims due rows with PostgreSQL
`FOR UPDATE SKIP LOCKED`; a stale `processing` lease is returned to the retry
queue after ten minutes. Manual retry returns conflict while another attempt is
processing and does not re-retain an already retained outcome.

Provider errors or malformed success responses are not stored verbatim; only the exception class is retained
for operational diagnosis. The worker and API never claim `retained` until the
provider adapter returns successfully. A confirmed outcome remains durable if
the provider is unavailable.

## Corrections and version history

`POST /api/v1/memory/outcomes/{outcome_id}/correct` requires an engineer role,
validated correction fields and a meaningful change reason. It locks the
scoped outcome, appends a new immutable snapshot/version with the authenticated
actor, and submits the corrected snapshot using the same stable document ID.
`GET /api/v1/memory/outcomes/{outcome_id}/versions` returns the authorized
project's append-only history. Corrections do not delete prior snapshots.

## Project-scoped API

The authenticated project role is checked on every Memory Explorer API. A
project ID supplied in a request is only a selector: organization ownership and
membership are re-resolved from persisted records. Responses are bounded and do
not include bearer tokens or Hindsight credentials.

| Endpoint | Behavior |
|---|---|
| `GET /api/v1/memory/overview?project_id=…` | Counts confirmed outcomes by retention state, timeline, environment, component and record type, plus monthly retention counts and evidence-reviewed remediation records. Rates are `null` when no reviewed denominator exists. |
| `GET /api/v1/memory/library?project_id=…` | Project-scoped outcome search/filter/sort with offset and bounded limit. |
| `GET /api/v1/memory/outcomes/{id}` | Typed structured memory detail and provenance. |
| `GET /api/v1/memory/outcomes/{id}/versions` | Append-only snapshots and correction actors/reasons. |
| `POST /api/v1/memory/outcomes/{id}/correct` | Engineer-confirmed correction and idempotent Hindsight update. |
| `GET /api/v1/memory/conflicts?project_id=…` | Persisted Critic findings, filtered by status. |
| `POST /api/v1/memory/critic?project_id=…` | Deterministically scans project-confirmed outcomes and persists conflicts for same-component/environment/architecture groups that disagree on cause or remediation. |
| `POST /api/v1/memory/conflicts/{id}/resolve` | Project-admin-only, audited human resolution or re-verification request. |
| `GET /api/v1/memory/architecture?project_id=…&component_id=…` | Current architecture snapshot compared with bounded historical outcome snapshots. |
| `GET /api/v1/memory/remediation?project_id=…` | Lists actual execution records and their verification state. |
| `POST /api/v1/memory/remediation?project_id=…` | Records a persisted remediation execution as `unverified`; validates project, incident, component and any supplied evidence references. |
| `POST /api/v1/memory/remediation/{id}/review` | Engineer review requiring authoritative, verified evidence observed after application and within 24 hours from the same incident/component and an explicit review note. |
| `POST /api/v1/memory/remediation/{id}/recurrence` | Engineer records recurrence or a completed 30-day no-recurrence window with scoped verified evidence and reviewer provenance. |
| `POST /api/v1/outcomes/{id}/retain` | Existing manual retry path for an authorized engineer. |

## Memory Critic

The current deterministic Critic scans up to the 1,000 most recently confirmed
project outcomes. It flags outcome disagreement when records share the same
persisted component, environment and non-empty architecture fingerprint but
disagree on normalized root cause/remediation; it separately flags a confirmed
outcome whose current modeled architecture fingerprint has changed, outcomes
older than one year for review, lexically similar causes, divergent remediation
recommendations, and different persisted assumptions sharing a precondition key.
Near-duplicate candidates use lexical overlap, not an embedding model. Findings
include comparison explanations, confidence semantics, and evidence/event
references, and disclose when the scan cap was reached. It persists findings
with the involved outcome IDs and requests human review. It does not
delete, overwrite, rank as authoritative, or resolve memories. It is a
conservative advisory detector; embedding-based semantic similarity, confidence
probability calibration is not implemented.

Investigation and deterministic verification remain separate: Hindsight's
scope-verified recall may be passed as advisory context to the Lead, while the
existing Challenger pipeline validates model evidence references and the
deterministic verifier evaluates current persisted assumptions and evidence.
The Critic is not an Arbiter and cannot affect a verdict.

## Remediation effectiveness

Suggested remediation records are not treated as executed actions. The
execution endpoint records the applied timestamp, incident, component, and
reported recovery/metric context, but sets effectiveness to `unverified`.
An engineer must separately submit a review with authoritative, provider-backed,
verified evidence observed after application and within the last 24 hours, scoped
to the same incident and component, a declared
classification (`effective`, `partially_effective`, `ineffective`, or
`regressed`) and a rationale. Reviewer identity/time, evidence IDs, method and
note are persisted. The classification is an auditable human assessment, not
an automatically inferred KPI. Overview rates are computed only from these
reviewed records; absence of reviewed data is `null`/“Not measured”, not zero.

Metric comparisons are retained as supplied observations; TraceLens does not
infer that arbitrary metric names or units indicate recovery. Recurrence uses
a fixed 30-day observation window. A positive result requires a linked
same-project/component recurrence incident and verified provider evidence; a
negative result requires an explicit reviewer observation through the complete
window with verified provider evidence. Missing or incomplete windows remain
outside the recurrence denominator. Mean recovery time uses only reviewed
records with an explicit timing value.

## Memory Explorer

The **Memory Explorer** workspace is project-aware and provides:

- Overview of persisted outcome/retention states and evidence-reviewed results.
- Searchable confirmed-outcome library with provenance and version details.
- Conflict findings and project-admin human resolution.
- Due/failed retention queue status and manual retry for writers.
- Historical versus current architecture snapshots and fingerprints.
- Architecture dependency diffs and evidence-linked event timeline; structural
  change is not treated as proof that remediation applies.
- Remediation execution records, separated from suggested actions, and
  evidence-backed effectiveness and recurrence review, with measured charts.

Data is fetched from authenticated APIs; project changes discard stale
responses. Empty states are not replaced by fabricated records.

## Evaluation benchmark

The reproducible synthetic ground-truth cases and corpus are in
`backend/evaluation/operational_memory_cases.json`. The runner executes
stateless investigation, PostgreSQL full-text retrieval, Hindsight recall, and
hybrid retrieval against the same corpus/query. If configured, each method
uses the same Groq root-cause prompt. It emits dataset SHA-256, root-cause exact
match, retrieval precision/recall, cross-tenant leakage, latency, observed
tokens and cost only when measurable:

```bash
python -m backend.evaluation.memory_benchmark_runner \
  --output /path/to/benchmark-result.json
```

The evaluator-only `backend.evaluation.memory_benchmark` entry point remains
available for scoring captured observations. Unconfigured integrations or
models remain unmeasured; the fixture run is labeled synthetic.

Unrun methods, unavailable costs/tokens and empty denominators remain explicit
`not_run`/`null` values. Root-cause accuracy currently uses normalized exact
match; semantic human scoring is not implemented. No benchmark superiority
claim is made until actual comparable runs are supplied.

## Migrations and operations

Migrations through `0020_measured_recurrence` add structured outcome/retry
metadata, append-only versions, conflict/effectiveness records, review notes,
the legacy snapshot backfill, and evidence-backed recurrence windows. Apply with
the normal Alembic upgrade process; do not manually reset an existing database.

Worker deployments must run `python -m backend.worker` with the same PostgreSQL
configuration as the API. Hindsight credentials are optional for local durable
operation; live semantic retrieval/retention remains dependent on a configured
Hindsight Cloud account and was not measured by the benchmark harness.

## Limitations

- Current architecture comparison fingerprints modeled component identity,
  kind, environment, region, attributes, dependencies, identity assertion and
  known conflicts. It does not include unmodeled deployment/configuration
  versions.
- Critic near-duplicate detection currently uses lexical overlap, not semantic embeddings. An
  architecture-change finding indicates structural difference only; it does
  not assert that a prior remediation is contradicted or safe.
- Effectiveness categories require a human review of authoritative evidence;
  generic metric interpretation is intentionally not guessed.
- Benchmark data is synthetic; outputs must remain labeled synthetic, and
  unavailable integrations or model outputs remain unmeasured.
- Hindsight Cloud connectivity, actual throughput/cost, and long-running
  multi-worker recovery have not been verified by this documentation change.
