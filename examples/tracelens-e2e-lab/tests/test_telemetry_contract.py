"""Unit checks for Lab signal identity and project-credential configuration."""
from __future__ import annotations

import logging
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "applications"))
from telemetry import configure, log_event


@pytest.mark.parametrize("service", ["orders-api", "legacy-worker"])
def test_resource_identity_is_stable_and_contains_no_secret(monkeypatch, service):
    monkeypatch.delenv("TRACE_LENS_OTLP_ENDPOINT", raising=False)
    monkeypatch.delenv("TRACE_LENS_OTLP_CREDENTIAL", raising=False)
    monkeypatch.setenv("SERVICE_VERSION", "1.2.3")
    providers = configure(service)
    attrs = dict(providers[0].resource.attributes)
    assert attrs["service.name"] == service
    assert attrs["service.version"] == "1.2.3"
    assert attrs["deployment.environment.name"] == "development"
    assert attrs["service.namespace"] == "tracelens-e2e-lab"
    assert "cloud.region" not in attrs
    assert "TRACE_LENS_OTLP_CREDENTIAL" not in attrs


def test_otlp_endpoint_requires_per_service_project_credential(monkeypatch):
    monkeypatch.setenv("TRACE_LENS_OTLP_ENDPOINT", "http://collector:4318")
    monkeypatch.delenv("TRACE_LENS_OTLP_CREDENTIAL", raising=False)
    with pytest.raises(RuntimeError, match="must be configured together"):
        configure("orders-api")


def test_structured_event_is_emitted_to_stdout_logger_and_otel_logger(monkeypatch, caplog):
    monkeypatch.delenv("TRACE_LENS_OTLP_ENDPOINT", raising=False)
    monkeypatch.delenv("TRACE_LENS_OTLP_CREDENTIAL", raising=False)
    providers = configure("legacy-worker")
    caplog.set_level(logging.INFO, logger="lab-test")
    event = {"service": "legacy-worker", "event": "job_completed", "synthetic": True}
    log_event(logging.getLogger("lab-test"), providers[3], "INFO", event)
    assert '"event":"job_completed"' in caplog.text
