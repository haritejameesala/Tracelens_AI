import json

from backend.services.investigation import _parse_investigation_output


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
