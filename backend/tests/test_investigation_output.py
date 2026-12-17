import json

from backend.services.investigation import _parse_investigation_output, _telemetry_references


def test_investigation_references_keep_otlp_evidence_separate_from_provider_data():
    references = _telemetry_references({"sources": {
        "prometheus": {"metrics": [{"name": "request_total"}]},
        "tempo": {"traces": [{"traceID": "provider-trace"}]},
        "loki": {"streams": [{}]},
        "otlp": {
            "traces": [{"evidence_id": "trace-evidence"}],
            "metrics": [{"evidence_id": "metric-evidence"}],
            "logs": [{"evidence_id": "log-evidence"}],
        },
    }})

    assert references == [
        "prometheus:request_total", "tempo:provider-trace", "loki:0",
        "otlp:traces:trace-evidence", "otlp:metrics:metric-evidence",
        "otlp:logs:log-evidence",
    ]


def test_investigation_output_accepts_separate_telemetry_refs_and_structured_checks():
    parsed = _parse_investigation_output(json.dumps({
        "summary": "Pool pressure increased after a database request failure.",
        "hypotheses": [{
            "title": "Database pool saturation",
            "rationale": "The correlated request telemetry shows failed database work.",
            "evidence_ids": ["evidence-1"],
            "telemetry_refs": ["prometheus:http_server_request_total", "loki:0"],
            "confidence": 0.87,
        }],
        "recommended_checks": [{"check": "Inspect active connection counts."}],
    }))

    hypothesis = parsed.hypotheses[0]
    assert hypothesis.evidence_ids == ["evidence-1"]
    assert hypothesis.telemetry_refs == ["prometheus:http_server_request_total", "loki:0"]
    assert parsed.recommended_checks == ["Inspect active connection counts."]


def test_investigation_output_accepts_fallback_model_checks():
    parsed = _parse_investigation_output(json.dumps({
        "summary": "The connection pool needs inspection.",
        "hypotheses": [],
        "recommended_checks": [{"description": "Check the worker connection limit."}],
    }))

    assert parsed.recommended_checks == ["Check the worker connection limit."]
