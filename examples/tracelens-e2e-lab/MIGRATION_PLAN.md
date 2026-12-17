# Repository separation plan (completed)

- Keep the reusable TraceLens product in `backend/`, `frontend/`, and `migrations/`.
- Keep synthetic Orders API/worker code, canonical demo seeding and verification, optional OTLP workload, provider stack configuration, scenarios, browser checks and demo documentation inside this example.
- Use the actual product HTTP API for Lab verification. The seed helper uses product SQLAlchemy models only to create deterministic, evidence-linked fixture records in the Lab's isolated PostgreSQL database.
- Keep normal CI at `.github/workflows/ci.yml` and the Lab-only workflow at `.github/workflows/e2e-lab.yml`.
- Do not modify the legacy `tracelens-demo` organization or product user data; do not commit local credentials or generated `.local` reports.
