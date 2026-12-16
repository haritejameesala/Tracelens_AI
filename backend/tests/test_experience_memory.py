from types import SimpleNamespace
from uuid import uuid4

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
