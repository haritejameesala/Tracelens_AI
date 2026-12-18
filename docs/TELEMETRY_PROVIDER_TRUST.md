# Telemetry provider scope and trust

## What TraceLens currently trusts

The supported authenticated telemetry path is project-scoped OTLP ingestion at
`/api/v1/otlp/v1/{traces,metrics,logs}`. A project administrator creates a
credential for one project. The receiver hashes and resolves that credential,
derives organization/project ownership server-side, checks any supplied
`tracelens.organization.id` and `tracelens.project.id` attributes for mismatch,
and persists records under the credential's scope. The raw credential is shown
only at creation. Telemetry queries read those persisted records by organization,
component, signal, and time range.

## OTLP credential trust lifecycle

OTLP credentials have three trust states:

- `pending_review`: legacy credentials backfilled by migration 0013. They can
  still ingest telemetry, but it is stored as unverified evidence and cannot be
  used by the deterministic remediation verifier.
- `synthetic_lab`: explicitly selected at credential creation. Its evidence is
  marked synthetic and is never authoritative.
- `production`: explicitly selected by a project administrator at creation,
  with a required review note, or granted after a project administrator reviews
  a legacy credential. Approval records the administrator, timestamp, note, and
  an append-only trust event.

Project administrators can inspect credentials with
`GET /api/v1/otlp-ingest-credentials?project_id=...` (the response omits bearer
secrets and hashes). A legacy credential can be reviewed with
`POST /api/v1/otlp-ingest-credentials/{credential_id}/approve-production` and a
required review note. Only unrevoked, unexpired `pending_review` credentials are
eligible. A synthetic credential cannot be promoted through this endpoint;
issue a new production credential after verifying collector ownership instead.

Migration 0013 conservatively changes every credential currently classified as
production by migration 0012 to `pending_review`, because 0012 did not preserve
enough history to distinguish legacy credentials from later production
credentials. It does not infer trust from resource attributes or the absence of
a synthetic marker. Until an administrator reviews a credential, ingestion is
available for continuity but evidence remains unverified. Production trust is
an administrative decision about credential custody and telemetry source; it is
not cryptographic attestation of each individual emitter.

If migration 0013 is downgraded, both pending and production-classified
credentials are changed to `synthetic_lab` before review metadata is removed.
This prevents an older application version from treating production trust as
approved after its review proof has been discarded.

## What does not establish provider ownership

The current product has no authenticated project-to-tenant mapping for external
Prometheus, Tempo, or Loki results. These values are not proof of ownership:

- `tracelens_organization_id` and `tracelens_project_id` labels;
- `tracelens.organization.id` and `tracelens.project.id` resource attributes;
- matching service, environment, region, or time selectors;
- the request's `X-Scope-OrgID` header;
- the shared `TELEMETRY_AUTH_TOKEN` used by TraceLens to call a provider;
- a Grafana dashboard variable such as `var-project_id`.

Emitters can supply or spoof telemetry attributes. Query filters reduce the
candidate set but do not authenticate its source. A global provider URL and a
shared read token cannot prove project isolation, even if the provider is
reachable and returns matching labels.

## Current provider behavior

`PROMETHEUS_URL`, `TEMPO_URL`, and `LOKI_URL` remain independently optional.
They are base URLs used for bounded connectivity/query diagnostics with the
selected component's organization, project, service, environment, optional
region, and time selectors. Responses use strict JSON parsing (including
duplicate-key and non-finite-number rejection) and provider-specific schema
validation, but **all external samples are withheld**:
the source status is `insufficiently_scoped`, `scope_status` is `unverified`,
and result arrays are empty. `connectivity_status` separately reports
`connected`, `partially_available`, `unreachable`, or `query_failed`. If an
endpoint is unset, both statuses are `not_configured`. If trusted component
scope is unavailable, no external query is made and connectivity is
`not_checked`.

Tempo search summaries do not return independently verifiable project resource
attributes through the current adapter. A TraceQL predicate alone is therefore
not accepted as proof, and returned traces are suppressed. Grafana links are
suppressed for the same reason: dashboard variables are not an authorization
boundary.

There is currently **no supported configuration value** that enables trusted
Prometheus/Tempo/Loki sample retrieval. Adding a URL, label, shared token, or
operator boolean is not sufficient. To support external samples, a future
implementation must establish a verified project boundary at ingestion (for
example, authenticate the project credential at a trusted collector and have
that collector stamp immutable scope) or use a provider tenant/credential
mapping that the server can independently bind to the authorized project. Until
such an implementation exists, use project-scoped OTLP ingestion for telemetry
that must be exposed in TraceLens.
