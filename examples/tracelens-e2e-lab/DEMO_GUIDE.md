# TraceLens E2E Lab demo guide

This deterministic canonical scenario uses the Lab's isolated PostgreSQL database and a dedicated `tracelens-e2e-lab` organization; it never seeds or updates the legacy `tracelens-demo` organization.

From the repository root, prepare the Lab database and seed the scenario:

```bash
export TRACE_LENS_DEMO_PASSWORD='use-a-unique-development-password-16-chars-or-more'
examples/tracelens-e2e-lab/scripts/demo-prepare.sh
examples/tracelens-e2e-lab/scripts/demo-verify.sh
```

The wrappers start only the Lab PostgreSQL service, apply product migrations to that isolated database, and run the relocated product-backed seed/smoke scenario. The seeder is idempotent and does not delete data. Sign in to an API/UI configured for the same Lab database with organization slug `tracelens-e2e-lab`, email `sre@tracelens-e2e-lab.local`, and the password above. Seeded architecture evidence is synthetic, never live provider data.

The scenario retains confirmed outcomes, recalls PostgreSQL fallback memory, and independently verifies the Orders API and Legacy Worker against accepted persisted assumptions and current synthetic architecture facts. Synthetic evidence is not provider-authoritative telemetry.

## Optional live observability stack

The provider workload, Compose overlay, setup and verification tools are in this Lab. Run them only against a local development TraceLens API and never against production. Detailed configuration and limitations are in [README](README.md) and [SECURITY](SECURITY.md). Live-provider checks are opt-in and need the explicitly configured services and credentials; deterministic tests do not.
