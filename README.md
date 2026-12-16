# TraceLens 2.0

Architecture-aware, evidence-backed SRE investigation. PostgreSQL is the only application database. The current vertical slice includes a FastAPI service, tenant-scoped APIs, a bi-temporal append-only architecture ledger, typed remediation preconditions, provenance-aware evidence, and the deterministic Arbiter, alongside the React/Vite investigation workspace.

## Local setup

1. Copy `.env.example` to `.env`. Keep the local secret for development; set a unique random `AUTH_SECRET` of at least 32 characters and `APP_ENV=production` outside local development.
2. Start PostgreSQL: `docker compose up -d postgres`.
3. Create a Python environment and install `pip install -e ".[dev]"`.
4. Apply schema: `python -m alembic upgrade head`.
5. Start API: `python -m uvicorn backend.main:app --reload` (health: `/api/v1/health`, readiness: `/api/v1/ready`, OpenAPI: `/docs`).
6. In `frontend/`, run `npm install` then `npm run dev`.

## Current scope

Register an organization through `POST /api/v1/auth/register`, then obtain a bearer token through `POST /api/v1/auth/login` using its slug, email, and password. Authenticated endpoints support project, incident, component, evidence, architecture-event, remediation, and precondition operations. Architecture history can be read at `valid_time` and `known_at`; event corrections supersede prior events. Verification results can be created and retrieved through `/api/v1/verification`.

Client-submitted evidence is marked `unverified` or `synthetic`; clients cannot self-assert authoritative evidence. The internal trusted-provider ingestion service produces verified records with content hashes and provider provenance. LLM output is excluded from that path. The Arbiter evaluates accepted, scoped preconditions against architecture events and fresh authoritative evidence, and persists one of `APPLICABLE`, `CONTRADICTED`, or `REQUIRES_REVALIDATION` with evidence and event references. Implicit assumptions require corroboration from two distinct source incidents before acceptance.

The frontend workspace remains a synthetic development fixture and is not connected to the API or real telemetry providers. LangGraph investigation, Hindsight memory, live provider adapters, rate limiting, fine-grained role permissions, and production deployment hardening remain future work. This foundation is not production-ready; use it locally only.

PostgreSQL 16 is provided on host port `55432` for local development to avoid clashing with a local PostgreSQL installation. Tests run with `python -m pytest` and require the compose database. The health endpoint intentionally works without PostgreSQL, while readiness checks the live connection.
