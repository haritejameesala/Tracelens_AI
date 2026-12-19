# Project observability analytics and workspaces

The project Overview now includes a bounded SRE analytics view backed by
`GET /api/v1/projects/{project_id}/analytics`. The request accepts optional
timezone-aware `start` and `end` (default: the previous hour), an authorized
project `service_id`, `environment`, `region`, and one `classification` of
`production`, `synthetic`, `unverified`, or `corroborated`. The maximum window is
seven days. The authenticated user's project membership and the persisted
component's organization/project are checked before evidence is aggregated.

The response includes the effective query scope, interval, data classification
and authority, completeness/freshness, persisted signal and incident counts,
bounded time-series samples, services and linked incidents. Trace and metric
values come only from persisted OTLP evidence rows. External Prometheus, Tempo,
and Loki telemetry remains withheld when authenticated provider ownership is
unavailable; this dashboard does not reinterpret provider connectivity as
trusted data. Ingest credential trust determines evidence authority, not
resource attributes.

The Overview filters are shared across analytics panels and saved per project
in the browser session. They include 15m, 30m, 1h, 6h, 24h and 7d windows,
service, environment, region and data classification. Query responses are
discarded after a project/filter change so older requests cannot overwrite the
new selection.

Detailed telemetry for a selected registered service reuses
`GET /api/v1/telemetry/components/{component_id}` with explicit start/end times.
Incident details use `GET /api/v1/incidents/{incident_id}/workspace`, returning
only records linked to the authorized incident/project: affected services,
alerts, evidence with its authority/provenance, architecture events,
saved investigations, follow-ups, confirmed outcomes, and a source-attributed
timeline.

## Interpretation and limitations

- “Trace spans” is a count of persisted span evidence records. It is not
  request throughput; spans may not be one-to-one with requests.
- Error ratio uses explicit OTLP span error status codes. Latency uses valid
  span start/end or recorded duration fields. No availability percentage is
  derived because the current data model has no defensible SLO denominator.
- Exact aggregate signal counts are SQL-counted. Detailed samples and derived
  percentile/error breakdowns are capped at 5,000 recent evidence rows; the UI
  marks those results as bounded when the cap applies.
- There is no incident severity or resolution timestamp on the current
  `Incident` model. Alert severity remains available on linked alert records;
  incident duration after resolution is therefore not fabricated.
- The current `Component` and `ArchitectureEvent` APIs remain the source for
  service registration and architecture/dependency history. An absent
  correlation is shown as unavailable instead of inferred from similar names.
- Metrics are displayed with their recorded names, values and dimensions; no
  request-rate or availability estimate is synthesized from arbitrary metric
  names.

The API adds no schema or migration. Run backend coverage with
`.venv/bin/python -m pytest backend/tests -q`; run frontend tests and build with
`cd frontend && npm test -- --run && npm run build`. The E2E Lab remains an
independent integration suite under `examples/tracelens-e2e-lab/`.
