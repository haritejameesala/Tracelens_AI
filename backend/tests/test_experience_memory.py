from types import SimpleNamespace
from uuid import uuid4

import httpx
from pydantic import SecretStr

from backend.services import experience_memory


def test_hindsight_retention_uses_stable_document_id_for_retry(monkeypatch) -> None:
    organization_id = uuid4()
    outcome_id = uuid4()
    requests = []

    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {"items": [{"id": "memory-id"}]}

    class Client:
        def __init__(self, timeout):
            assert timeout == 8.0

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def put(self, url, **kwargs):
            requests.append(("put", url, kwargs))
            return Response()

        def post(self, url, **kwargs):
            requests.append(("post", url, kwargs))
            return Response()

    monkeypatch.setattr(experience_memory, "get_settings", lambda: SimpleNamespace(
        hindsight_api_key=SecretStr("hsk-test-only"), hindsight_base_url="https://memory.example/"))
    monkeypatch.setattr(experience_memory.httpx, "Client", Client)

    assert experience_memory.retain_outcome(organization_id, "confirmed outcome", outcome_id) == "memory-id"
    retain_call = requests[-1]
    assert retain_call[1].endswith(f"org-{organization_id}/memories")
    assert retain_call[2]["json"]["items"][0] == {
        "content": "confirmed outcome", "document_id": str(outcome_id),
    }


def test_hindsight_retention_refuses_missing_credential(monkeypatch) -> None:
    monkeypatch.setattr(experience_memory, "get_settings", lambda: SimpleNamespace(
        hindsight_api_key=None, hindsight_base_url="https://memory.example"))
    try:
        experience_memory.retain_outcome(uuid4(), "confirmed outcome")
    except RuntimeError as exc:
        assert "not configured" in str(exc)
    else:
        raise AssertionError("retention must fail explicitly without credentials")


def test_hindsight_retention_timeout_and_provider_error_are_visible(monkeypatch) -> None:
    monkeypatch.setattr(experience_memory, "get_settings", lambda: SimpleNamespace(
        hindsight_api_key=SecretStr("hsk-test-only"), hindsight_base_url="https://memory.example"))

    class Client:
        def __init__(self, timeout):
            self.timeout = timeout
        def __enter__(self): return self
        def __exit__(self, *args): return None
        def put(self, *args, **kwargs): raise httpx.TimeoutException("timed out")

    monkeypatch.setattr(experience_memory.httpx, "Client", Client)
    try:
        experience_memory.retain_outcome(uuid4(), "confirmed", uuid4())
    except httpx.TimeoutException:
        pass
    else:
        raise AssertionError("timeout must remain visible and retryable")


def test_recall_filters_structured_scope_and_keeps_provenance(monkeypatch) -> None:
    organization_id, wrong_organization = uuid4(), uuid4()
    wanted_project, wrong_project = uuid4(), uuid4()
    monkeypatch.setattr(experience_memory, "get_settings", lambda: SimpleNamespace(
        hindsight_api_key=SecretStr("hsk-test-only"), hindsight_base_url="https://memory.example"))

    class Response:
        def raise_for_status(self): pass
        def json(self):
            return {"results": [
                {"id": "wrong-project", "text": "wrong project", "metadata":
                 {"project_id": str(wrong_project), "component_id": "orders", "environment": "prod"}},
                {"id": "wrong-organization", "text": "wrong organization", "metadata":
                 {"organization_id": str(wrong_organization), "project_id": str(wanted_project),
                  "component_id": "orders", "environment": "prod"}},
                {"id": "wrong-component", "text": "wrong component", "metadata":
                 {"project_id": str(wanted_project), "component_id": "payments", "environment": "prod"}},
                {"id": "wrong-environment", "text": "wrong environment", "metadata":
                 {"project_id": str(wanted_project), "component_id": "orders", "environment": "dev"}},
                {"id": "candidate", "text": "historical pool fix", "score": 0.91, "metadata":
                 {"project_id": str(wanted_project), "component_id": "orders", "environment": "prod",
                  "incident_id": "inc-1", "confirmed_at": "2026-01-01T00:00:00Z"}},
            ]}
    class Client:
        def __init__(self, timeout): pass
        def __enter__(self): return self
        def __exit__(self, *args): return None
        def put(self, *args, **kwargs): return Response()
        def post(self, *args, **kwargs): return Response()
    monkeypatch.setattr(experience_memory.httpx, "Client", Client)
    memories = experience_memory.recall_experiences(
        organization_id, "pool", project_id=wanted_project, component_id="orders", environment="prod")
    assert [memory["id"] for memory in memories] == ["candidate"]
    assert memories[0]["source"] == "hindsight_cloud"
    assert memories[0]["incident_id"] == "inc-1"
    assert memories[0]["relevance"] == 0.91
    assert memories[0]["scope_verified"] is True


def test_project_banks_are_isolated_within_an_organization() -> None:
    organization_id, project_a, project_b = uuid4(), uuid4(), uuid4()
    assert experience_memory._bank_id(organization_id, project_a) != experience_memory._bank_id(
        organization_id, project_b)
    assert experience_memory._bank_id(organization_id, project_a).startswith(f"org-{organization_id}-project-")



def test_recall_marks_missing_scope_unverified_and_does_not_drop_provenance(monkeypatch) -> None:
    organization_id, project_id, component_id = uuid4(), uuid4(), uuid4()
    monkeypatch.setattr(experience_memory, "get_settings", lambda: SimpleNamespace(
        hindsight_api_key=SecretStr("hsk-test-only"), hindsight_base_url="https://memory.example"))

    class Response:
        def raise_for_status(self): pass
        def json(self):
            return {"results": [
                {"id": "legacy-unscoped", "text": "old memory without scope"},
                {"id": "structured", "text": __import__("json").dumps({
                    "record_type": "confirmed_incident_experience",
                    "organization_id": str(organization_id),
                    "project_id": str(project_id),
                    "component_id": str(component_id),
                    "environment": "production",
                    "incident_id": "inc-2",
                    "confirmed_at": "2026-12-18T10:00:00Z",
                })},
            ]}
    class Client:
        def __init__(self, timeout): pass
        def __enter__(self): return self
        def __exit__(self, *args): return None
        def put(self, *args, **kwargs): return Response()
        def post(self, *args, **kwargs): return Response()

    monkeypatch.setattr(experience_memory.httpx, "Client", Client)
    memories = experience_memory.recall_experiences(
        organization_id, "connection pool", project_id=project_id,
        component_id=component_id, environment="production")
    assert [item["id"] for item in memories] == ["legacy-unscoped", "structured"]
    assert memories[0]["scope_verified"] is False
    assert memories[1]["scope_verified"] is True
    assert memories[1]["incident_id"] == "inc-2"
