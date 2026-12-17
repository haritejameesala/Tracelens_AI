# Five-stage architecture-change scenario

1. Start clean Lab infrastructure with `./scripts/prepare.sh`; submit a sample order and inspect direct service logs/health.
2. Enable controlled `ORDERS_FAIL_MODE`, recreate the API, submit a request, and collect the 503 plus marked synthetic signal context.
3. In the separately provisioned **TraceLens E2E Lab** product project, create/associate an incident with Orders API. An authorized engineer records the confirmed outcome and remediation; check the API's retention state and recall source.
4. Change only Orders API's Lab DB URL to the PgBouncer service DNS/port and recreate that service. Worker remains direct. Record architecture/evidence through the product UI and mark fixtures synthetic/unverified.
5. Investigate Orders API and Legacy Worker as separate component scopes. Inspect every Arbiter precondition/evidence reference and report. Synthetic data alone must not establish authoritative applicability; expected safe behavior without trusted evidence is revalidation.

The existing product canonical demo has a trusted test fixture and demonstrates the APPLICABLE/CONTRADICTED pair. This Lab does not claim those verdicts from its own synthetic app or duplicate trusted-provider internals.
