# Challenger, simulation, and OTLP integration map

## Source comparison

- Current product baseline: `5fd7ce6fcdf4a3f2751c1e3073c78d99929b056e` (`origin/main`). It already has project-scoped Hindsight banks, hash-only project OTLP credentials, and deterministic architecture remediation verification.
- Challenger archive: adds independent blind/falsification reviews and a rule-based arbitration stage. These can extend the existing LangGraph/report, but must not replace remediation verification or let model labels decide verdicts.
- Simulation archive: provides a server-defined TL0037 scenario and simulation-isolated investigation patterns. Its `architecture-demo-migration` fixture is tied to the legacy `tracelens-demo` tenant and is intentionally excluded; fixtures belong in the E2E Lab.
- OTLP archive: adds strict per-signal/per-datapoint timestamps and credential trust classification. The archive's migrations conflict with the deployed migration chain and are not reused. An additive migration will follow `0011_otlp_project_credentials`.
- Archive hygiene: inspected 23,567 entries; 23,365 are generated/local entries. No generated files, secrets, dependency trees, compiled files, or archive migrations are to be imported.

## Selective integration

1. Added blind and falsification review nodes after the existing Lead stage in the investigation graph. The blind request receives facts only; both outputs use strict bounded Pydantic schemas and unknown evidence references make the stage unavailable.
2. Added report arbitration that is separate from `APPLICABLE`/`CONTRADICTED`/`REQUIRES_REVALIDATION`. It abstains when Groq/review or authoritative provenance is missing, only calls a competing hypothesis contested with at least two distinct authoritative source references, and never treats an unsupported/hard model label by itself as a contradiction.
3. Added project-role-scoped `tl0037-controlled-adversarial` API execution, fixed server-side evidence, and a persisted report. Simulation evidence exists only inside that report; the route does not call Hindsight, provider evidence persistence, or the remediation verifier. A Lab scenario walkthrough is documented in the E2E Lab scenarios directory.
4. Added strict per-span, per-log, and per-metric-point timestamp normalization. Added `production`/`synthetic_lab` credential classification and additive migration `0012_otlp_credential_trust_classification`. Client synthetic markers only downgrade. Metadata expressly says classification is administrative, not cryptographic provider attestation.
5. Added structured review/simulation sections to the current investigation view and regression tests. PostgreSQL-backed integration and migration checks remain unverified while the configured local PostgreSQL endpoint is unavailable.

## Deliberately excluded

- The ZIP's organization-wide Hindsight bank implementation.
- The legacy `architecture-demo-migration` simulation, which uses `tracelens-demo`.
- Archive migrations, generated files, and any duplicate backend/frontend implementation.
- Any claim that an LLM label alone constitutes a deterministic contradiction.
