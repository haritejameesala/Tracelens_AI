# Demo guide

The deterministic demo requires only the local PostgreSQL service and a development password; it does not call Groq or Hindsight.

```bash
docker compose up -d postgres
.venv/bin/alembic upgrade head
export TRACE_LENS_DEMO_PASSWORD='use-a-unique-local-password'
.venv/bin/python -m backend.demo_seed
.venv/bin/python -m backend.demo_smoke
```

Sign in to the UI using organization slug `tracelens-demo`, email `sre@tracelens.demo`, and the password supplied above. Open Incidents, select the current Orders API incident and run an investigation. Review the historical memory/source, architecture event timeline, and Arbiter preconditions. Then verify the same candidate for `legacy-worker` from the API smoke flow. Seed data and configuration evidence are synthetic; they are not live telemetry. The seeder refuses production and does not delete or reset existing user data. An existing complete demo is left intact (the development password is refreshed).

## Optional live AI + Hindsight

Configure `GROQ_API_KEY` and `HINDSIGHT_API_KEY` in the local environment before starting the backend. Set `HINDSIGHT_BASE_URL` only for the intended Hindsight deployment. Resolve an incident through the UI/API to exercise actual outcome retention; use Experience Memory to recall. The response status identifies provider versus local fallback. No live provider connectivity is implied by deterministic demo success. Credentials are not committed or printed.

For the observability provider lab, see the existing `docker-compose.observability.yml`, `backend/observability_setup.py`, and `backend/observability_verify.py` workflow.
