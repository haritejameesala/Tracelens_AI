# TraceLens 2.0 experience-learning implementation plan

## Audit findings

- Confirmed outcomes already have a PostgreSQL record and a Hindsight outbox-like status (`pending`, `retained`, `not_configured`, `failed`); the API commits the outcome before calling Hindsight and retries with the outcome UUID as `document_id`.
- Hindsight is organization-banked and recall returns only an ID and bounded text. Local fallback is tenant-filtered PostgreSQL full-text search. Neither path currently applies project/component/environment/category relevance filters or exposes retrieval provenance consistently.
- The LangGraph investigation records recalled memories but does not connect them to deterministic checks. Deterministic verification currently evaluates persisted `Remediation` + `OperationalAssumption` records for the selected component; it cannot safely infer accepted preconditions from recalled prose.
- Architecture events, evidence provenance/authority, temporal reconstruction, Arbiter verdicts, saved reports, and UI surfaces already exist. The report UI renders deterministic checks and memory UI exposes outcome statuses, but recalled memories are not shown as verification candidates.
- Resolution is idempotent per incident via incident locking/status and a unique outcome constraint. Hindsight retries are explicit; no background retry worker is apparent. Existing tests cover stable document IDs and missing credentials, but not provider errors, scoped recall, or the unsafe-memory boundary.

## Implementation plan

1. Preserve the existing outcome record and deterministic Arbiter; improve structured retention with stable identifiers, timestamps, component/environment context, and source-linked fields without inventing preconditions.
2. Normalize Hindsight/local recall into provenance-bearing results, scoped by organization and ranked/filterable by project/component where local metadata permits; preserve explicit fallback status.
3. Persist recalled experience context in investigation reports and explicitly distinguish it from Arbiter-verified remediation. Do not promote unstructured historical memory into authoritative candidates.
4. Extend existing memory/report UI to show source, original incident/component, and the distinction between recalled context and verified checks.
5. Add focused regression tests for timeout/failure, retry/idempotency, scoped retrieval, and report/UI rendering; run available checks and report unavailable PostgreSQL/Hindsight integrations honestly.

## Safety boundary

Historical prose is advisory only. `APPLICABLE`, `CONTRADICTED`, or `REQUIRES_REVALIDATION` may be shown only when produced by the existing deterministic verifier from accepted persisted preconditions and current evidence. Until a schema-backed accepted-precondition link exists for an outcome, recalled outcomes must not be labeled with an Arbiter verdict.
