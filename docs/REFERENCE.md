# TraceLens implementation reference

This document is the contributor-facing reference for the API surface, source tree, product workspaces, evaluation workflow, local validation and security boundaries. For the system design, see [Architecture](ARCHITECTURE.md). For memory data structures and lifecycle details, see [Operational memory](OPERATIONAL_MEMORY.md).

## API surface

The API is versioned under `/api/v1`. The hosted [OpenAPI / Swagger UI](https://tracelensai-production.up.railway.app/docs) is the canonical request/response reference.

| Domain | Representative routes |
|---|---|
| Authentication | `POST /auth/register`, `POST /auth/login`, `GET /auth/me` |
| Organizations and projects | `/organizations/*`, `/projects/*`, `/projects/{id}/members`, `/projects/{id}/invitations` |
| Components and services | `POST /components`, `GET /components`, `/projects/{id}/telemetry/services` |
| Incidents and evidence | `/incidents`, `/incidents/{id}/workspace`, `/evidence`, `/architecture/events` |
| Alerts and follow-ups | `/alerts`, `/alerts/alertmanager`, `/follow-ups` |
| OTLP ingestion | `/v1/traces`, `/v1/metrics`, `/v1/logs`, `/otlp-ingest-credentials` |
| Investigation | `/incidents/{id}/investigations`, `/incidents/{id}/investigation-jobs`, `/investigations/{id}` |
| Architecture and assumptions | `/architecture/events`, `/architecture/components/{id}/state`, `/remediations`, `/assumptions/{id}/lifecycle` |
| Verification | `POST /verification`, `GET /verification/{id}` |
| Operational memory | `/memory/overview`, `/memory/library`, `/memory/outcomes/{id}`, `/memory/conflicts`, `/memory/critic`, `/memory/remediation`, `/memory/recall` |
| Analytics | `/projects/{id}/analytics` |

All project-facing operations re-resolve organization ownership and project membership from authenticated persisted records. A request-supplied project ID is a selector, not proof of authorization. Consult Swagger for exact request models, response schemas, status codes and query parameters.

## Product workspaces

| Workspace | Responsibilities |
|---|---|
| Overview | Project-level SRE analytics, incident trends, signal summaries and filters |
| Projects and team | Project creation, membership, roles and invitations |
| Incidents | Incident lifecycle, evidence, timeline, investigations, outcomes and follow-ups |
| Alerts | Alert ingestion, deduplication/fingerprints, acknowledgement, resolution, reopening and incident linking |
| Services | Registered components and service-level observability |
| Architecture | Component attributes, dependencies, event history and reconstructed state |
| Evidence | Source, authority, scope, timestamps and payload provenance |
| Telemetry | Persisted traces, metrics and logs, including project-scoped OTLP records |
| Investigations | Lead/Challenger findings, evidence references and structured reports |
| Verification | Remediation assumptions, evidence checks, verdicts and verification history |
| Memory Explorer | Confirmed outcomes, retention lifecycle, memory library, conflicts, architecture comparisons and remediation effectiveness |
| Post-mortems | Engineer-confirmed outcome review and operational learning |

## Source map

| File | Responsibility |
|---|---|
| `backend/main.py` | FastAPI application, health/readiness and OTLP receiver |
| `backend/api.py` | Versioned REST API and request authorization |
| `backend/models.py` | SQLAlchemy domain and persistence models |
| `backend/schemas.py` | Pydantic request/response contracts |
| `backend/security.py` | Authentication and password/token utilities |
| `backend/worker.py` | Durable investigation and memory-retention worker |
| `backend/services/investigation.py` | LangGraph investigation and structured report |
| `backend/services/experience_memory.py` | Hindsight bank, retain, recall and PostgreSQL fallback |
| `backend/services/operational_memory.py` | Typed confirmed-memory snapshot and architecture fingerprint |
| `backend/services/memory_retention.py` | Retention outbox state machine and retry scheduling |
| `backend/services/memory_critic.py` | Deterministic conflict/drift review candidates |
| `backend/services/architecture.py` | Append-only temporal architecture ledger |
| `backend/services/assumptions.py` | Typed remediation preconditions and lifecycle transitions |
| `backend/services/verifier.py` | Deterministic evidence-backed applicability verdict |
| `backend/services/otlp.py` | OTLP normalization, credential scoping and evidence persistence |
| `backend/services/telemetry.py` | Read-only provider and persisted telemetry queries |
| `backend/services/analytics.py` | Bounded project-level SRE analytics |
| `backend/evaluation/` | Synthetic operational-memory cases and benchmark tooling |
| `frontend/src/components/BackendWorkspace.tsx` | Main application workspace and navigation |
| `frontend/src/components/MemoryExplorer.tsx` | Memory lifecycle, library, conflict and effectiveness UI |
| `migrations/versions/` | Database schema evolution |

## Repository layout

```text
.
├── backend/
│   ├── api.py, main.py, models.py, schemas.py, security.py, worker.py
│   ├── services/
│   │   ├── investigation.py
│   │   ├── experience_memory.py
│   │   ├── operational_memory.py
│   │   ├── memory_retention.py
│   │   ├── memory_critic.py
│   │   ├── architecture.py
│   │   ├── assumptions.py
│   │   ├── verifier.py
│   │   ├── otlp.py
│   │   ├── telemetry.py
│   │   └── analytics.py
│   ├── evaluation/
│   └── tests/
├── frontend/src/
│   ├── components/
│   └── lib/
├── migrations/versions/
├── docs/
├── examples/tracelens-e2e-lab/
├── screenshots/
├── docker-compose.yml
├── Dockerfile
├── railway.json
└── pyproject.toml
```

## Operational-memory evaluation

The synthetic ground-truth cases and corpus are in `backend/evaluation/operational_memory_cases.json`. The benchmark runner compares four retrieval modes against the same corpus and queries:

- `stateless`
- `postgresql`
- `hindsight`
- `hybrid`

Where configured, methods use the same Groq root-cause prompt. The runner records dataset SHA-256, root-cause exact match, retrieval precision/recall, cross-tenant leakage, latency, tokens and cost only when measurable.

```bash
python -m backend.evaluation.memory_benchmark_runner \
  --output /path/to/benchmark-result.json
```

The evaluator-only `backend.evaluation.memory_benchmark` entry point can score captured observations. Missing providers, models, costs, tokens and empty denominators remain `not_run` or `null`; the evaluator does not invent benchmark results. The corpus is synthetic and must be labelled as such. Root-cause accuracy uses normalized exact match; semantic human scoring is not implemented. No benchmark superiority claim should be made without comparable recorded runs.

## Local validation

Backend (PostgreSQL required):

```bash
docker compose up -d postgres
python -m alembic upgrade head
python -m pytest backend/tests -q
ruff check backend
python -m compileall -q backend
```

Frontend:

```bash
cd frontend
npm ci
npm test -- --run
npm run build
```

The CI workflow covers PostgreSQL-backed migrations and backend tests, Ruff, frontend tests and the TypeScript/Vite production build. E2E Lab checks require their documented Docker-backed services. Provider smoke tests require real Hindsight credentials and must not be inferred from mocked adapter tests.

## Security and trust boundaries

- Organization/project ownership is resolved from authenticated persisted records.
- Passwords are hashed; API sessions use bearer tokens.
- OTLP credentials are project-scoped, hashed at rest, shown once, expirable and revocable.
- Production OTLP credential trust requires explicit project-admin review and an audit event.
- Client-submitted evidence cannot claim authoritative provider status; LLM output cannot become authoritative provider evidence.
- Only engineer-confirmed outcomes are promoted into confirmed operational memory.
- Hindsight recall is historical context, not current evidence, a trusted instruction or permission to change production.
- External Prometheus/Tempo/Loki samples are withheld until authenticated provider-to-project ownership can be established.
- Synthetic lab records and controlled simulations must remain labelled synthetic.
- TraceLens supports investigation and engineer review; it does not automatically execute production remediation.

For the complete provider and evidence trust model, see [Security](SECURITY.md) and [Telemetry provider trust](TELEMETRY_PROVIDER_TRUST.md).
