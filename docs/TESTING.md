# Testing and validation

This document distinguishes automated repository checks from live application and provider-specific demonstrations. A command listed here is a reproducible procedure; do not interpret it as a claim that every optional integration ran in every CI job.

## Test layers

| Layer | What it protects | Typical command |
|---|---|---|
| Backend unit/integration | API contracts, domain logic, authorization, persistence and workflows | `python -m pytest backend/tests -q` |
| Static analysis | Python lint and common correctness issues | `ruff check backend` |
| Python compilation | Import/syntax compilation | `python -m compileall -q backend` |
| Frontend tests | UI behavior and component logic | `npm test -- --run` |
| Frontend production build | TypeScript/Vite production bundle | `npm run build` |
| Database migrations | Schema upgrade path | `alembic upgrade head` |
| E2E Lab | Synthetic services, OTLP, failure scenarios and UI workflow | See the E2E Lab guide |
| Provider smoke test | Real Hindsight retain/recall with configured credentials | Follow `HINDSIGHT_DEMO.md` |

## Local backend checks

Prerequisites: Python 3.12+, a running PostgreSQL instance and a configured test environment.

```bash
docker compose up -d postgres
python -m alembic upgrade head
python -m pytest backend/tests -q
ruff check backend
python -m compileall -q backend
```

The backend test suite uses PostgreSQL. Provider-specific tests mock Hindsight/Groq so ordinary CI does not require cloud credentials.

## Local frontend checks

```bash
cd frontend
npm ci
npm test -- --run
npm run build
```

## End-to-end synthetic lab

See [examples/tracelens-e2e-lab/README.md](../examples/tracelens-e2e-lab/README.md). The lab uses synthetic services and data. Verify container health, generate telemetry, trigger a controlled failure, inspect the resulting incident and run the investigation. The lab's TL0037 simulation is report-local synthetic evidence and is not a substitute for a Hindsight provider test.

## Hindsight provider validation

A genuine provider validation should capture all of the following:

1. Hindsight is configured and the provider connection is healthy.
2. An engineer confirms an incident outcome with root cause, action, observed result and lessons.
3. The outcome is durably stored in PostgreSQL.
4. The retention state reaches `retained` after a successful provider response.
5. A later related incident is investigated.
6. The recall result identifies a relevant retained experience in the correct organization/project/component/environment scope.
7. The report or UI makes clear that the experience is historical/advisory.
8. Current architecture and evidence are independently evaluated by the deterministic verifier.

Do not use a PostgreSQL fallback result as proof of Hindsight recall. Record the provider status shown by the application alongside the result.

## Reading CI correctly

- A green CI run means the checks configured in that workflow passed for that commit.
- Mocked provider tests validate adapter behavior without proving the external provider is reachable.
- A frontend build does not prove every interactive flow was manually tested.
- Live hosted testing is separate from CI and should include the target deployment/commit and date in a test record.
- A deployment being healthy does not by itself prove the end-to-end Hindsight learning loop.

## Suggested release evidence table

Update this table with the exact commit and observed results before a hackathon submission.

| Check | Result | Commit / environment | Evidence |
|---|---|---|---|
| Backend pytest | Record actual CI/local result | Commit SHA | GitHub Actions run |
| Ruff | Record actual CI/local result | Commit SHA | GitHub Actions run |
| Frontend tests/build | Record actual CI/local result | Commit SHA | GitHub Actions run |
| Database migration | Record actual result | DB environment | Migration log |
| Incident + investigation workflow | Team-tested; retain current proof | Hosted demo | Screenshot/video |
| Hindsight retention + later recall | Team-tested; retain provider-status proof | Hosted demo + Hindsight | Screenshot/video |
| Remediation verification | Team-tested; retain current proof | Hosted demo | Screenshot/video |
| E2E Lab | Record exact scenario and result | Synthetic lab | Logs/screenshots |
