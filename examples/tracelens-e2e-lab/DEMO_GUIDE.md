# TraceLens E2E Lab demo guide

This deterministic canonical scenario uses the Lab's isolated PostgreSQL database and a dedicated `tracelens-e2e-lab` organization; it never seeds or updates the legacy `tracelens-demo` organization.

From the repository root, prepare the Lab database and seed the scenario:

```bash
export TRACE_LENS_DEMO_PASSWORD='use-a-unique-development-password-16-chars-or-more'
examples/tracelens-e2e-lab/scripts/demo-prepare.sh
examples/tracelens-e2e-lab/scripts/demo-verify.sh
```

The wrappers start only the Lab PostgreSQL service, apply product migrations to that isolated database, and run the relocated product-backed seed/smoke scenario. The seeder is idempotent and does not delete data. Sign in to an API/UI configured for the same Lab database with organization slug `tracelens-e2e-lab`, email `sre+lab@example.com`, and the password above. Seeded architecture evidence is synthetic, never live provider data.

Start the product API against the Lab database in one terminal (from the repository root):

```bash
DATABASE_URL='postgresql+psycopg://lab:local-lab-only@127.0.0.1:55433/lab' \
CORS_ORIGINS='http://localhost:5173' \
.venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Start the existing frontend in another terminal:

```bash
npm --prefix frontend run dev -- --host 127.0.0.1
```

Open `http://localhost:5173` and follow this product flow:

1. **Overview → Analytics:** use the Synthetic laboratory classification and check the selected time range and source provenance. Missing error or latency data stays unavailable; registered services without telemetry have unknown health.
2. **Incidents:** open `Orders API connection pressure after pooler migration`. The seeded project contains two historical resolved incidents and one current open incident.
3. **Investigation:** start an investigation and compare the Lead hypothesis, independent Challenger results, historical context, evidence references, and deterministic Arbiter result. Model/challenger availability depends on local credentials.
4. **Verification:** search historical remediations for `connection pool`; verify `legacy-worker` (direct PostgreSQL) and `orders-api` (PgBouncer) separately to show that the same historical assumption can have different current applicability.
5. **Memory retrieval / Memory Explorer:** inspect locally confirmed outcomes, versions, retention state and provenance. Hindsight is optional; PostgreSQL is the durable record.
6. **Resolve and learn:** return to the open incident and record the confirmed cause, action and observed result. This writes an outcome; it does not execute a production change.

For real synthetic workload telemetry, credentials and the controlled HTTP 503 exercise, use the separate setup in [TRACE_LENS_GUIDE.md](TRACE_LENS_GUIDE.md). The 503 response itself does not create an incident unless an alert integration is configured; create/select an incident in the UI for the investigation demonstration.

The scenario retains confirmed outcomes, recalls PostgreSQL fallback memory, and independently verifies the Orders API and Legacy Worker against accepted persisted assumptions and current synthetic architecture facts. Synthetic evidence is not provider-authoritative telemetry.

## Optional live observability stack

The provider workload, Compose overlay, setup and verification tools are in this Lab. Run them only against a local development TraceLens API and never against production. Detailed configuration and limitations are in [README](README.md) and [SECURITY](SECURITY.md). Live-provider checks are opt-in and need the explicitly configured services and credentials; deterministic tests do not.
