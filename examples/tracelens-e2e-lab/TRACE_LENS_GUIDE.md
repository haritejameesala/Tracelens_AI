# Connect the E2E Lab to a TraceLens project

This guide runs the synthetic Orders API and Legacy Worker on your machine, while sending their OpenTelemetry traces, metrics and logs to a project in your TraceLens deployment. It is a demo integration: use synthetic data only.

> **Important:** This dashboard-based flow is different from `scripts/observability_setup.py`. That script intentionally supports a local TraceLens API only and creates a separate local demo tenant. Do not run it for this dashboard/hosted-project workflow. Do not point the script at production.

## 1. Create a project in TraceLens

1. Open your TraceLens web app and sign in.
2. In the project selector, open **Manage projects**.
3. Create a project named `E2E Observability Lab` (or another name) with a unique slug, for example `e2e-observability-lab`.
4. Switch the project selector to the new project.
5. Confirm that the project has two service components registered: `orders-api` and `legacy-worker`. The OTLP credential is project-scoped; the service names emitted by the workload must match registered component external IDs. If they are not registered yet, add them in the project's Services/Architecture workspace before ingesting telemetry:
   - service ID / external ID: `orders-api`, display name: `Orders API`, environment: `development`
   - service ID / external ID: `legacy-worker`, display name: `Legacy Worker`, environment: `development`

   If your UI offers a service selector in the credential form, choose the matching service for each credential. The project ID and registered service identity must belong to the selected project.

## 2. Create two synthetic-lab OTLP credentials

Go to **Team & settings → Organization & access → OTLP credentials**. Create two credentials separately:

| Field | Orders API credential | Worker credential |
|---|---|---|
| Name | `e2e-lab-orders-api` | `e2e-lab-legacy-worker` |
| Service | `orders-api` / Orders API | `legacy-worker` / Legacy Worker |
| Expiry | 90 days | 90 days |
| Classification | **Synthetic lab** | **Synthetic lab** |
| Production trust-review note | Leave blank | Leave blank |

Do not select **Production** for this example. Production credentials require a separate trust review and are not appropriate for generated demo telemetry. Create each credential and copy its token immediately; the plaintext token is only shown once. If the service selector displays a generic service such as **Synthetic lab**, select the matching registered service where available; the critical requirements are that both credentials belong to this project and the telemetry service names match its registered components.

## 3. Configure the sample workload

From the repository root:

```bash
cp examples/tracelens-e2e-lab/.env.example examples/tracelens-e2e-lab/.env
```

Edit `examples/tracelens-e2e-lab/.env`:

- Keep the local database values unchanged.
- Set `TRACE_LENS_API_URL` to your TraceLens API base URL (no trailing slash).
- Set `TRACE_LENS_OTLP_ENDPOINT` to that base URL plus `/api/v1/otlp`.
- Paste the Orders API token into `TRACE_LENS_ORDERS_OTLP_CREDENTIAL`.
- Paste the Worker token into `TRACE_LENS_WORKER_OTLP_CREDENTIAL`.

For the hosted TraceLens deployment used in this repository, the endpoint is:

```env
TRACE_LENS_API_URL=https://tracelensai-production.up.railway.app
TRACE_LENS_OTLP_ENDPOINT=https://tracelensai-production.up.railway.app/api/v1/otlp
```

Keep the two tokens private. The root `.gitignore` excludes local env files; verify `git status --ignored` if unsure. Never paste credentials into issues, screenshots, chat, or commit history. If a token is exposed, revoke it in TraceLens and create a replacement.

## 4. Start the Orders API and Worker

Run from the repository root:

```bash
docker compose -f examples/tracelens-e2e-lab/docker-compose.yml \
  --env-file examples/tracelens-e2e-lab/.env up -d --build
```

Check containers:

```bash
docker compose -f examples/tracelens-e2e-lab/docker-compose.yml \
  --env-file examples/tracelens-e2e-lab/.env ps
```

Check the Orders API:

```bash
curl http://127.0.0.1:8091/health
curl http://127.0.0.1:8091/ready
```

Generate normal synthetic traffic:

```bash
curl -X POST http://127.0.0.1:8091/orders \
  -H 'Content-Type: application/json' \
  -d '{"description":"first synthetic E2E lab order"}'
```

Generate several more requests by repeating that command. Each successful request emits a trace, metric and log. The app flushes telemetry after each order; the Worker emits its own signals when it processes a job. To run a one-off Worker job:

```bash
docker compose -f examples/tracelens-e2e-lab/docker-compose.yml \
  --env-file examples/tracelens-e2e-lab/.env run --rm \
  -e LAB_MAX_JOBS=1 legacy-worker
```

If the Worker is designed to poll continuously in your current branch, leave its service running and enqueue work using the documented lab scenario scripts. Check its output with:

```bash
docker compose -f examples/tracelens-e2e-lab/docker-compose.yml \
  --env-file examples/tracelens-e2e-lab/.env logs -f legacy-worker
```

## 5. Find traces, metrics and logs in TraceLens

1. Switch to **E2E Observability Lab** in the project selector.
2. Open **Telemetry** and select `orders-api` or `legacy-worker`.
3. Set the time range to **Last 15 minutes** (or a range covering the test).
4. Inspect the OTLP source and its traces, metrics and logs. Look for the `orders.create` span, the `orders_api_requests` metric and the `order_created` log event. Worker records appear under `legacy-worker`.
5. If the service or records do not appear, check that the credential belongs to the same project, the component external ID matches the emitted `service.name`, the environment is `development`, and both containers can reach the HTTPS endpoint.

The sample deliberately marks records as synthetic. TraceLens should classify them as synthetic/untrusted evidence, not authoritative production-provider evidence.

## 6. Generate a controlled failure and inspect evidence

The lab includes a deterministic connection-exhaustion scenario. From the lab directory, run:

```bash
./scripts/scenario-exhaustion.sh
```

This toggles the Orders API's synthetic failure mode, generates a controlled 503, and restores the workload. It does not damage the database. Then revisit **Telemetry** and **Evidence**, widen the time range, and inspect the error span/log evidence. You can also inspect container output:

```bash
docker compose --env-file .env logs --tail=100 orders-api
```

## 7. Incidents, investigation runs and post-mortems

Telemetry ingestion does **not** automatically guarantee that an incident is created. Treat the lab failure as an evidence-generation exercise first:

1. Open **Evidence** and confirm the synthetic error evidence is present.
2. Open **Investigations** and start an investigation for the affected Orders API/service or the relevant evidence/incident context. Use a focused question such as: `Why did orders.create return a synthetic 503, and what evidence supports the suspected database connection exhaustion?`
3. Review the investigation run, cited evidence, assumptions, verification status and recommended next steps. Do not treat synthetic evidence as proof of a real production outage.
4. If your workspace exposes incident creation or an alert queue, create a clearly labelled **synthetic lab** incident for the controlled 503 and link the relevant evidence. Otherwise, use an existing incident in this lab project or create one through the incident workflow available to your account; do not create a production incident for this test.
5. Open **Post-mortems** after the investigation to record the synthetic scenario, impact, timeline, evidence, root-cause hypothesis and follow-up actions. Use **Reports** to review the resulting investigation/analytics output where available.

The exact controls shown can vary with role permissions and the deployed UI version. A successful OTLP ingest proves telemetry receipt; it does not prove that incident creation, alert routing, or an investigation has been triggered automatically.

## 8. Troubleshooting

- **No service in Telemetry:** register the component in the same project and ensure its external ID equals the OTLP `service.name` (`orders-api` or `legacy-worker`).
- **401/403 from OTLP:** use a valid, unexpired token from the selected project; check that the Orders API and Worker have their own token. Revoke and replace an exposed token.
- **No records yet:** generate requests, check container logs, and set the UI time range to Last 15 minutes.
- **Service environment mismatch:** keep `LAB_DEPLOYMENT_ENVIRONMENT=development` and register the service with environment `development`.
- **Docker cannot resolve the endpoint:** use the publicly reachable HTTPS TraceLens endpoint from inside containers, not `127.0.0.1` (which points inside the container).
- **Do not use production database URLs:** the `LAB_*_DATABASE_URL` values point to the isolated lab database and should stay as supplied.

Stop the lab when finished:

```bash
docker compose -f examples/tracelens-e2e-lab/docker-compose.yml \
  --env-file examples/tracelens-e2e-lab/.env down
```

This keeps the local volume. Add `-v` only if you intentionally want to delete the lab's local database.

## Related local-only workflow

For a fully isolated local TraceLens instance, the repository also provides `scripts/observability_setup.py` and `scripts/verify_telemetry_receipt.py`. Follow the **Project-scoped OTLP receipt demo** in [README](README.md) for that mode. Its setup script refuses remote API hosts by design; do not use it for the hosted dashboard flow above.
