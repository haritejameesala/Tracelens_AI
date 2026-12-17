# TraceLens E2E Lab migration map and ownership audit

This inventory records the repository ownership boundary. Lab-only application code, infrastructure, scenarios, tests, scripts, reports and documentation live below this directory. Product behavior stays in its existing directories; no product implementation is copied into the Lab.

| Existing asset | Classification | Lab use / destination | Keep in main product? |
|---|---|---|---|
| `backend/tests/test_api_workflow.py` | API integration, tenant/auth workflows | Reuse patterns only; keep product contract tests in place | Yes |
| `backend/tests/test_architecture_verification.py` | Temporal architecture + Arbiter | Canonical expected semantics; no moving tests | Yes |
| `backend/tests/test_experience_memory.py` | Hindsight adapter tests | Shared product adapter tests; Lab has separate black-box smoke tests | Yes |
| `backend/tests/test_investigation_output.py` | LangGraph/investigation parsing | Keep product tests | Yes |
| `frontend/src/**/*.test.tsx`, `frontend/e2e/` | UI and Playwright E2E | Existing UI tests remain product UI tests | Yes |
| Former `backend/demo_seed.py`, `backend/demo_smoke.py` | Canonical synthetic architecture demo | Moved to `scripts/demo_seed.py` and `tests/demo_smoke.py`; seeds only the isolated Lab DB/org | No |
| `scripts/demo-prepare.sh`, `scripts/demo-verify.sh` | Product demo wrappers | Keep separate from Lab scripts | Yes |
| Former `backend/observability_demo_app.py` | OTLP workload generator | Moved to `applications/observability_demo/app.py` | No |
| Former `backend/observability_setup.py`, `backend/observability_verify.py` | Live stack provisioning/verification | Moved to `scripts/observability_setup.py` and `scripts/observability_verify.py` | No |
| `docker-compose.yml` | Main local PostgreSQL | Lab gets a separate compose project and named database volume | Yes |
| Former `docker-compose.observability.yml`, `observability/` | Optional live demo stack and configuration | Moved under Lab `docker-compose.observability.yml` and `infrastructure/observability/`; product API source remains shared | No |
| `.github/workflows/ci.yml` | Main product CI | Keep unchanged; Lab-specific workflow filters to examples path | Yes |
| `backend/services/experience_memory.py` | Hindsight adapter with project-specific banks | Shared only through the authenticated product API; Lab has no copied adapter | Yes |
| `backend/services/{investigation,verifier,architecture}.py` | Product orchestration/Arbiter | System under test; never copied into example | Yes |
| `migrations/`, `backend/models.py`, `backend/api.py` | Product schema/API | Shared live service, not a Lab-owned copy | Yes |

## Working-tree classification

- **A — Product implementation:** `backend/api.py`, `backend/services/experience_memory.py`, and `frontend/src/components/BackendWorkspace.tsx`. Project authorization, project-bank selection, recall routing and active-project request handling are genuine product behavior and remain with the product.
- **B — Product regression tests:** `backend/tests/test_api_workflow.py`, `backend/tests/test_architecture_verification.py`, and `backend/tests/test_experience_memory.py`. The live observability test moved to Lab tests. These exercise product contracts, Arbiter behavior, authorization and memory isolation; they are not Lab sample-app tests.
- **C — Lab application:** `applications/orders-api/app.py`, `applications/legacy-worker/worker.py`, and `applications/observability_demo/app.py`.
- **D — Lab tests and fixtures:** `tests/test_sample_contract.py`, `tests/demo_smoke.py`, `tests/test_live_observability.py`, and `tests/frontend/live-observability.spec.ts`; synthetic data and scenarios are scoped to this project and database.
- **E — Lab infrastructure, scripts and documentation:** Lab Dockerfile/Compose, PgBouncer config, `.env.example`, shell scripts, scenario docs, this map, architecture/testing/security/README docs and `reports/.gitkeep`; the workflow is `.github/workflows/e2e-lab.yml` as required by GitHub Actions.
- **F — Unrelated user files:** `frontend/.agents/` and `frontend/skills-lock.json` were already untracked and are preserved unchanged.

The five demo/observability modules, live test, browser test, demo wrappers, observability Compose/configuration, and demo-specific docs were relocated from product directories into the Lab. Product-level backend/frontend code and regression tests remain where they are because they implement or validate reusable product behavior. `backend/`, `backend/tests/`, `frontend/src/`, `scripts/`, and product `docs/` contain no Lab-only implementation or demo runner.

## Shared dependencies and boundaries

The Lab owns its sample Orders API/worker, synthetic workload fixtures, compose infrastructure, and black-box scripts/tests. It talks to the existing TraceLens API and OTLP ingress. TraceLens backend/frontend and PostgreSQL migrations remain shared product dependencies. Lab PostgreSQL is a separate local container/database and never substitutes for the product database.

## Isolation finding and implementation

Hindsight metadata filtering alone is not an authorization boundary. The adapter now derives a separate bank (`org-{organization_id}-project-{project_id}`) for project-scoped retain and recall. The authenticated recall API validates project membership and viewer access before the adapter selects that bank; a caller-supplied project ID alone grants no access. Retention obtains the project ID from the persisted outcome record. Legacy organization-only banks remain supported only for calls that omit project scope and are not automatically imported into project banks. Focused adapter and API tests cover distinct banks and rejection of an inaccessible project. These tests validate TraceLens's bank selection and authorization logic with mocked providers; they do **not** assert external Hindsight Cloud's operational isolation or live-account behavior.

The Lab remains synthetic and defaults to local PostgreSQL memory fallback if Hindsight is not configured. Only the authenticated product API can access product Hindsight; the sample workload does not receive provider credentials.
