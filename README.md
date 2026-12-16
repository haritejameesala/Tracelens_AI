# TraceLens 2.0

Architecture-aware, evidence-backed SRE investigation. PostgreSQL is the only application database. The initial working slice includes a FastAPI service, Argon2 password hashing, signed bearer tokens, tenant-scoped project/incident/component/evidence endpoints, SQLAlchemy models, Alembic migration, PostgreSQL compose service, and React/Vite investigation workspace.

## Local setup

1. Copy `.env.example` to `.env`. Keep the local secret for development; set a unique random `AUTH_SECRET` of at least 32 characters and `APP_ENV=production` outside local development.
2. Start PostgreSQL: `docker compose up -d postgres`.
3. Create a Python environment and install `pip install -e ".[dev]"`.
4. Apply schema: `python -m alembic upgrade head`.
5. Start API: `python -m uvicorn backend.main:app --reload` (health: `/api/v1/health`, readiness: `/api/v1/ready`, OpenAPI: `/docs`).
6. In `frontend/`, run `npm install` then `npm run dev`.

## Current scope

Register an organization through `POST /api/v1/auth/register`, then obtain a bearer token through `POST /api/v1/auth/login` using its slug, email, and password. Authenticated endpoints support current organization lookup, project and incident creation/listing, component creation/listing, and evidence creation/listing. Data queries are scoped to the token's organization. Client-submitted evidence is marked `unverified` or `synthetic`; clients cannot self-assert authoritative evidence.

The frontend is currently a product workspace preview. Its PgBouncer scenario is labeled synthetic and is not connected to the API or real telemetry providers. Deterministic remediation verification, temporal architecture history, audit history, rate limiting, role-based permissions, integration credential management, and production deployment hardening remain future work. This foundation is not production-ready; use it locally only.

PostgreSQL 16 is provided on host port `55432` for local development to avoid clashing with a local PostgreSQL installation. Tests run with `python -m pytest`; the workflow and readiness tests require the compose database. The health endpoint intentionally works without PostgreSQL, while readiness checks the live connection.
