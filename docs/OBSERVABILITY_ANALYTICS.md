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
new selection. Results render only when the returned project scope matches the
active project.

Incident classification is derived from persisted evidence linked to the
incident, not from incident or alert payload fields. The incident and all
classification evidence must belong to the authorized organization/project;
component-linked evidence must reference a component in that project. An
incident is included only when its valid linked evidence has exactly one
distinct authority and that authority matches the selected classification
(production → authoritative, synthetic → synthetic, unverified → unverified,
corroborated → corroborated). Classification uses the complete linked-evidence history for the incident, not
only evidence observed inside the selected analytics time window. The selected
time window filters incident occurrence and telemetry series; it does not change
the incident's trust classification. An incident with mixed-authority evidence
at any point in its linked history is excluded from every classification view
rather than assigned whichever class happens to be queried. Service, environment and region filters require a
matching linked evidence record and are applied identically to the incident
list and the active/resolved KPI counts. Records with no component can qualify
only when no service/environment/region filter is selected.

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
- Signal totals are SQL-counted over the selected registered-component scope;
  they are distinct from the detailed payload sample. If the service inventory
  exceeds 500 components, the inventory is truncated and the API marks
  `aggregate_counts_scope_limited` because counts cover only the returned
  components. No missing value is converted to zero.
- Detailed payloads are sampled from at most 5,000 recent evidence records.
  Error ratios, latency percentiles, log-severity breakdowns and telemetry
  series derive from that sample and carry explicit sampled flags when the cap
  is reached. Per-service ratios use sampled span counts as their denominator
  while displayed signal totals remain SQL-counted. Incident list results are
  capped at 200; `incidents_sampled` discloses this, while active/resolved KPI
  counts use the full eligible filtered incident set.
- `complete` means none of the configured evidence, component-inventory or
  incident-list caps was reached. `bounded` means at least one cap applied;
  `bounded_reasons` names the cap. A bounded response can still contain exact
  SQL totals where component scope is complete, but sample-derived measures
  must not be interpreted as exact.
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
independent integration suite under `examples/tracelens-e2e-lab/`. The current
suite reports 8 passed and 1 skipped; the skipped test is
`test_live_observability.py`, which requires the Lab Docker observability stack
and generated local credentials. That skip does not validate live provider
connectivity or browser integration.
