# TL0037 — Pool reduction versus DNS delay

This Lab walkthrough calls the product's server-defined simulation endpoint; it does
not seed provider telemetry or write evidence rows. The API generates four report-local
synthetic signals (deployment audit, pool saturation metrics, DNS resolver latency,
and trace timing), labels every item synthetic/unverified, skips Hindsight and the
remediation verifier, and persists the report in the selected Lab project.

After starting the product and preparing the isolated Lab project, use the authenticated
Lab session and existing incident/component identifiers. POST to:

    $TRACE_LENS_API_URL/api/v1/projects/$TRACE_LENS_PROJECT_ID/simulations/tl0037-controlled-adversarial/investigations

Send a bearer token and JSON body containing only the existing `incident_id`,
`component_id`, and `environment` fields. The server does not accept evidence or
scenario definitions from the request.

Retrieve the returned report ID with `GET /api/v1/investigations/{id}`. Expected
metadata is `mode=simulation`, `data_classification=synthetic`, and
`verification_status=skipped_simulation`. The report must contain no production
verification result or recalled memory. Do not use this endpoint to simulate live
provider connectivity.
