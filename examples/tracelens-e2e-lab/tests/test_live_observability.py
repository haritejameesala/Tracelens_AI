import importlib.util
import os
from pathlib import Path

import pytest

VERIFY_PATH = Path(__file__).resolve().parents[1] / "scripts" / "observability_verify.py"
SPEC = importlib.util.spec_from_file_location("lab_observability_verify", VERIFY_PATH)
assert SPEC and SPEC.loader
VERIFY_MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VERIFY_MODULE)
verify = VERIFY_MODULE.verify


@pytest.mark.skipif(
    os.environ.get("TRACE_LENS_LIVE_INTEGRATION") != "1",
    reason="requires the Lab Docker observability stack and generated local credentials",
)
def test_connected_observability_incident_workflow():
    result = verify()
    assert result["status"] == "verified"
    assert result["provider_samples"]["prometheus_series"] > 0
    assert result["provider_samples"]["loki_streams"] > 0
    assert result["provider_samples"]["tempo_traces"] > 0
    if result["groq_configured"]:
        assert result["ai_status"].startswith("configured:"), result["ai_status"]
