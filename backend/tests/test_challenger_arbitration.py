import json
from datetime import datetime, timezone
from types import SimpleNamespace

from pydantic import SecretStr

from backend.services import investigation


class _Response:
    def __init__(self, content):
        self.content = content

    def raise_for_status(self):
        return None

    def json(self):
        return {"choices": [{"message": {"content": json.dumps(self.content)}}]}


def _state():
    now = datetime.now(timezone.utc).isoformat()
    return {
        "organization_id": "org",
        "project_id": "project",
        "environment": "development",
        "region": None,
        "facts": {
            "incident": {"title": "Synthetic test"},
            "component": {"id": "component"},
            "architecture": {},
            "architecture_events": [],
            "evidence": [{
                "id": "evidence-1", "authority": "authoritative", "source_kind": "provider",
                "observed_at": now, "verified_at": now, "organization_id": "org",
                "project_id": "project", "component_id": "component", "incident_id": None,
                "environment": "development", "region": None, "source_ref": "source-1",
            }],
            "knowledge_time": now,
            "telemetry_refs": [],
        },
        "report": {"hypotheses": [{"title": "Lead claim", "rationale": "reason",
                                   "evidence_ids": ["evidence-1"]}],
                   "summary": "LEAD_ONLY_SECRET_STRING"},
    }


def test_blind_challenger_prompt_excludes_lead_findings(monkeypatch):
    monkeypatch.setattr(investigation, "get_settings", lambda: SimpleNamespace(
        groq_api_key=SecretStr("not-a-real-key"), groq_base_url="https://example.invalid"))
    outputs = [
        {"assessment": "Independent review.", "alternative_hypothesis": None},
        {"summary": "No challenge.", "unsupported_claims": [], "contradictions": [],
         "missing_critical_evidence": [], "alternative_survives": False,
         "alternative_evidence_ids": []},
    ]
    prompts = []

    def fake_post(*args, **kwargs):
        prompts.append(kwargs["json"]["messages"][1]["content"])
        return _Response(outputs.pop(0))

    monkeypatch.setattr(investigation.httpx, "post", fake_post)
    result = investigation._challenger_stage(_state())
    assert "LEAD_ONLY_SECRET_STRING" not in prompts[0]
    assert "Lead claim" not in prompts[0]
    assert result["report"]["arbitration"]["outcome"] == "lead_supported"
    assert result["report"]["arbitration"]["human_triage_required"] is False


def test_challenger_invalid_reference_fails_closed(monkeypatch):
    monkeypatch.setattr(investigation, "get_settings", lambda: SimpleNamespace(
        groq_api_key=SecretStr("not-a-real-key"), groq_base_url="https://example.invalid"))
    outputs = [
        {"assessment": "Review.", "alternative_hypothesis": {
            "claim": "Alternative", "explanation": "Maybe", "supporting_evidence_ids": ["made-up"],
            "contradicting_evidence_ids": []}},
        {"summary": "No challenge.", "unsupported_claims": [], "contradictions": [],
         "missing_critical_evidence": [], "alternative_survives": False,
         "alternative_evidence_ids": []},
    ]
    monkeypatch.setattr(investigation.httpx, "post",
                        lambda *args, **kwargs: _Response(outputs.pop(0)))
    result = investigation._challenger_stage(_state())
    assert result["challenger_blind"]["status"] == "unavailable"
    assert result["report"]["arbitration"]["outcome"] == "abstain_human_triage"


def test_challenger_cannot_approve_remediation_write_evidence_or_memory(monkeypatch):
    monkeypatch.setattr(investigation, "get_settings", lambda: SimpleNamespace(
        groq_api_key=SecretStr("not-a-real-key"), groq_base_url="https://example.invalid"))
    state = _state()
    evidence_before = json.dumps(state["facts"]["evidence"], sort_keys=True)
    outputs = [
        {"assessment": "Looks good.", "alternative_hypothesis": None,
         "approve_remediation": True, "write_authoritative_evidence": True,
         "modify_hindsight_memory": True},
        {"summary": "Approve the fix.", "unsupported_claims": [], "contradictions": [],
         "missing_critical_evidence": [], "alternative_survives": False,
         "alternative_evidence_ids": [], "approve_remediation": True,
         "write_authoritative_evidence": True, "modify_hindsight_memory": True},
    ]
    monkeypatch.setattr(investigation.httpx, "post",
                        lambda *args, **kwargs: _Response(outputs.pop(0)))
    result = investigation._challenger_stage(state)
    assert result["challenger_blind"]["status"] == "unavailable"
    assert result["challenger_falsification"]["status"] == "unavailable"
    assert result["report"]["arbitration"]["outcome"] == "abstain_human_triage"
    assert result["report"]["arbitration"]["human_triage_required"] is True
    assert json.dumps(state["facts"]["evidence"], sort_keys=True) == evidence_before
    assert "verification" not in result["report"]


def test_missing_groq_and_unverified_lead_abstain(monkeypatch):
    monkeypatch.setattr(investigation, "get_settings", lambda: SimpleNamespace(
        groq_api_key=None, groq_base_url="https://example.invalid"))
    state = _state()
    state["facts"]["evidence"][0]["authority"] = "synthetic"
    result = investigation._challenger_stage(state)
    assert result["report"]["arbitration"]["outcome"] == "abstain_human_triage"
    assert result["report"]["arbitration"]["human_triage_required"] is True


def test_independently_supported_alternative_requires_human_triage(monkeypatch):
    monkeypatch.setattr(investigation, "get_settings", lambda: SimpleNamespace(
        groq_api_key=SecretStr("not-a-real-key"), groq_base_url="https://example.invalid"))
    state = _state()
    state["facts"]["evidence"].extend([
        {"id": "evidence-2", "authority": "authoritative", "source_kind": "provider",
         "observed_at": state["facts"]["knowledge_time"], "verified_at": state["facts"]["knowledge_time"],
         "organization_id": "org", "project_id": "project", "component_id": "component",
         "incident_id": None, "environment": "development", "region": None, "source_ref": "source-2"},
        {"id": "evidence-3", "authority": "authoritative", "source_kind": "provider",
         "observed_at": state["facts"]["knowledge_time"], "verified_at": state["facts"]["knowledge_time"],
         "organization_id": "org", "project_id": "project", "component_id": "component",
         "incident_id": None, "environment": "development", "region": None, "source_ref": "source-3"},
    ])
    outputs = [
        {"assessment": "Independent review.", "alternative_hypothesis": {
            "claim": "DNS resolver latency", "explanation": "Two independent sources support it.",
            "supporting_evidence_ids": ["evidence-2", "evidence-3"], "contradicting_evidence_ids": []}},
        {"summary": "Alternative remains plausible.", "unsupported_claims": [], "contradictions": [],
         "missing_critical_evidence": [], "alternative_survives": True,
         "alternative_evidence_ids": ["evidence-2", "evidence-3"]},
    ]
    monkeypatch.setattr(investigation.httpx, "post",
                        lambda *args, **kwargs: _Response(outputs.pop(0)))
    result = investigation._challenger_stage(state)
    assert result["report"]["arbitration"]["outcome"] == "contested_human_triage"
    assert result["report"]["arbitration"]["human_triage_required"] is True


def test_duplicate_source_alternative_does_not_count_as_independent(monkeypatch):
    monkeypatch.setattr(investigation, "get_settings", lambda: SimpleNamespace(
        groq_api_key=SecretStr("not-a-real-key"), groq_base_url="https://example.invalid"))
    state = _state()
    state["facts"]["evidence"].append({
        "id": "evidence-2", "authority": "authoritative", "source_kind": "provider",
        "observed_at": state["facts"]["knowledge_time"], "verified_at": state["facts"]["knowledge_time"],
        "organization_id": "org", "project_id": "project", "component_id": "component",
        "incident_id": None, "environment": "development", "region": None, "source_ref": "source-1",
    })
    outputs = [
        {"assessment": "Independent review.", "alternative_hypothesis": {
            "claim": "DNS resolver latency", "explanation": "Two records same source.",
            "supporting_evidence_ids": ["evidence-1", "evidence-2"], "contradicting_evidence_ids": []}},
        {"summary": "Alternative remains plausible.", "unsupported_claims": [], "contradictions": [],
         "missing_critical_evidence": [], "alternative_survives": True,
         "alternative_evidence_ids": ["evidence-1", "evidence-2"]},
    ]
    monkeypatch.setattr(investigation.httpx, "post",
                        lambda *args, **kwargs: _Response(outputs.pop(0)))
    result = investigation._challenger_stage(state)
    assert result["report"]["arbitration"]["outcome"] == "lead_supported"


def test_groq_timeout_and_malformed_output_abstain(monkeypatch):
    import httpx

    monkeypatch.setattr(investigation, "get_settings", lambda: SimpleNamespace(
        groq_api_key=SecretStr("not-a-real-key"), groq_base_url="https://example.invalid"))
    monkeypatch.setattr(investigation.httpx, "post",
                        lambda *args, **kwargs: (_ for _ in ()).throw(httpx.ReadTimeout("timeout")))
    result = investigation._challenger_stage(_state())
    assert result["challenger_blind"]["status"] == "unavailable"
    assert result["challenger_falsification"]["status"] == "unavailable"
    assert result["report"]["arbitration"]["outcome"] == "abstain_human_triage"


def test_unsupported_model_label_does_not_create_confident_contradiction(monkeypatch):
    monkeypatch.setattr(investigation, "get_settings", lambda: SimpleNamespace(
        groq_api_key=SecretStr("not-a-real-key"), groq_base_url="https://example.invalid"))
    outputs = [
        {"assessment": "Independent review.", "alternative_hypothesis": None},
        {"summary": "Claim needs more scrutiny.", "unsupported_claims": [{
            "claim_index": 0, "subject": "Lead claim", "explanation": "Model assessment only.",
            "evidence_ids": ["evidence-1"], "severity": "hard"}],
         "contradictions": [], "missing_critical_evidence": [],
         "alternative_survives": False, "alternative_evidence_ids": []},
    ]
    monkeypatch.setattr(investigation.httpx, "post",
                        lambda *args, **kwargs: _Response(outputs.pop(0)))
    result = investigation._challenger_stage(_state())
    assert result["report"]["arbitration"]["outcome"] == "abstain_human_triage"
