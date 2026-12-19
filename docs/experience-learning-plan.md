# Operational memory implementation status

This document records the operational-memory design that grew from the earlier
experience-learning plan. The implementation is summarized in
[OPERATIONAL_MEMORY.md](./OPERATIONAL_MEMORY.md); that document is the source of
truth for current routes and limitations.

## Implemented

- Confirmed outcome snapshots are durable in PostgreSQL and carry project,
  component, environment, architecture, persisted accepted-assumption, evidence
  and actor provenance where the source records provide it.
- Hindsight retention uses the stable outcome UUID, structured provider
  metadata, retryable status/timestamps, exponential backoff and a worker claim
  using PostgreSQL `FOR UPDATE SKIP LOCKED`.
- Legacy records remain confirmed PostgreSQL outcomes but are backfilled with
  explicit empty architecture/assumption information when history cannot
  establish those values.
- Corrections append version snapshots rather than deleting history.
- Recalled unverified Hindsight items are excluded from Lead model context;
  Hindsight remains advisory and the deterministic verifier is unchanged.
- Memory Explorer is project-aware and uses real APIs for overview, library,
  version history, retention, conflict review, architecture comparison and
  evidence-reviewed remediation execution records.
- Memory Critic conflict findings are deterministic, scoped, persisted for
  human review, and separate from Lead/Challenger/Arbiter results.
- A reproducible scoring harness and synthetic ground-truth dataset are
  available. The harness scores actual supplied observations and leaves
  unexecuted provider methods and missing cost/token fields unmeasured.

## Safety decisions

- No assumption is created from Hindsight prose, an LLM response, or a
  post-mortem narrative. Accepted preconditions must already exist in the
  persisted assumption lifecycle and have source links.
- Confirmed outcomes store only evidence references that can be reconstructed
  inside the outcome's project boundary.
- Conflict candidates do not mutate memory or authorize a remediation.
- Execution does not imply effectiveness. A separate engineer review must
  cite fresh authoritative provider evidence tied to that incident/component
  and include an auditable explanation.
- Hindsight provider availability is not required for PostgreSQL durability.

## Remaining work and measurement limitations

- The benchmark evaluator is implemented, but the four equivalent
  stateless/PostgreSQL/Hindsight/hybrid experiment adapters are not launched
  automatically. No quality, cost or latency superiority claim is made until
  actual comparable observations are captured.
- Root-cause benchmark scoring uses normalized exact match. Human semantic
  scoring and model-token accounting adapters remain future work.
- Critic detection currently finds disagreement for the same component,
  environment and architecture fingerprint. Semantic near-duplicate detection,
  freshness decay, and broad remediation contradiction categories are not
  inferred.
- Architecture fingerprints cover the modeled snapshot (component identity,
  type, environment/region, attributes, dependencies and known conflicts), not
  unmodeled deployment/configuration versions.
- Live Hindsight Cloud behavior and long-running multi-replica retry recovery
  remain external integration checks, not implied by mocked adapter tests.
