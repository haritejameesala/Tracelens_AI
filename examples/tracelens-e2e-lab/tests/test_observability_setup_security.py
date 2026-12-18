import os
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "observability_setup.py"


def test_observability_setup_requires_environment_credentials_without_network():
    env = os.environ.copy()
    for name in ("TRACE_LENS_DEMO_PASSWORD", "TRACE_LENS_DATABASE_URL", "GRAFANA_ADMIN_PASSWORD"):
        env.pop(name, None)
    env["TRACE_LENS_API_URL"] = "http://127.0.0.1:8000"

    result = subprocess.run([sys.executable, str(SCRIPT)], check=False, env=env,
                            capture_output=True, text=True)

    assert result.returncode != 0
    assert "Set TRACE_LENS_DEMO_PASSWORD" in result.stderr
    assert "Traceback" not in result.stderr


def test_observability_setup_refuses_non_local_api_before_network():
    env = os.environ.copy()
    env.update({
        "TRACE_LENS_API_URL": "https://example.invalid",
        "TRACE_LENS_DEMO_PASSWORD": "development-only-test-password",
        "TRACE_LENS_DATABASE_URL": "postgresql+psycopg://localhost/test",
        "GRAFANA_ADMIN_PASSWORD": "another-development-test-password",
    })

    result = subprocess.run([sys.executable, str(SCRIPT)], check=False, env=env,
                            capture_output=True, text=True)

    assert result.returncode != 0
    assert "refusing remote target" in result.stderr
    assert "Traceback" not in result.stderr
