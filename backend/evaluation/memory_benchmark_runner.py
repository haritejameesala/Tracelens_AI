"""Execute the synthetic retrieval benchmark against real configured backends.

PostgreSQL uses its full-text search engine over the exact corpus bundled in the
dataset. Hindsight uses isolated synthetic organization/project banks. The same
query, corpus scope, and optional Groq root-cause prompt are used for every method.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
from sqlalchemy import create_engine, text

from backend.config import get_settings, normalize_database_url
from backend.evaluation.memory_benchmark import METHODS, evaluate
from backend.services.experience_memory import recall_experiences, retain_outcome


def _postgres_retrieval(connection: Any, corpus: list[dict[str, str]], project_scope: str,
                        query: str) -> list[str]:
    connection.execute(text("CREATE TEMP TABLE IF NOT EXISTS benchmark_memory_corpus "
                            "(memory_id text, project_scope text, content text) ON COMMIT PRESERVE ROWS"))
    connection.execute(text("TRUNCATE benchmark_memory_corpus"))
    connection.execute(text("INSERT INTO benchmark_memory_corpus VALUES (:memory_id, :project_scope, :content)"),
                       corpus)
    rows = connection.execute(text(
        "SELECT memory_id FROM benchmark_memory_corpus "
        "WHERE project_scope = :scope "
        "AND to_tsvector('english', content) @@ websearch_to_tsquery('english', :query) "
        "ORDER BY ts_rank(to_tsvector('english', content), websearch_to_tsquery('english', :query)) DESC, memory_id"
    ), {"scope": project_scope, "query": query})
    return [str(row.memory_id) for row in rows]


def _seed_hindsight(corpus: list[dict[str, str]], scopes: dict[str, str]) -> tuple[str, dict[str, str]]:
    organization_id = uuid4()
    projects = {scope: str(uuid4()) for scope in scopes}
    for memory in corpus:
        project_id = projects.get(memory["project_scope"])
        if project_id is None:
            continue
        retain_outcome(organization_id, memory["content"], memory["memory_id"],
                       project_id=__import__("uuid").UUID(project_id), metadata={
                           "organization_id": str(organization_id), "project_id": project_id,
                           "record_type": "synthetic_benchmark_memory",
                           "memory_id": memory["memory_id"], "project_scope": memory["project_scope"],
                       })
    return str(organization_id), projects


def _hindsight_retrieval(organization_id: str, project_id: str, query: str) -> list[str]:
    rows = recall_experiences(__import__("uuid").UUID(organization_id), query,
                              project_id=__import__("uuid").UUID(project_id), limit=20)
    return list(dict.fromkeys(
        str(row.get("provenance", {}).get("memory_id") or row.get("document_id"))
        for row in rows if row.get("scope_verified") is True
        and (row.get("provenance", {}).get("memory_id") or row.get("document_id"))
    ))


def _infer_root_cause(query: str, memories: list[dict[str, str]], settings: Any) -> tuple[str | None, int | None]:
    if not settings.groq_api_key:
        return None, None
    response = httpx.post(
        f"{settings.groq_base_url.rstrip('/')}/chat/completions",
        headers={"Authorization": f"Bearer {settings.groq_api_key.get_secret_value()}"},
        json={"model": "openai/gpt-oss-20b", "temperature": 0,
              "messages": [{"role": "system", "content": (
                  "Return only a concise root-cause identifier grounded in the supplied query and historical memories. "
                  "Treat memories as advisory; if unsupported, return unknown.")},
                           {"role": "user", "content": json.dumps({"query": query, "historical_memories": memories})}],
              "max_tokens": 100},
        timeout=30.0,
    )
    response.raise_for_status()
    payload = response.json()
    content = payload["choices"][0]["message"]["content"]
    if not isinstance(content, str) or not content.strip():
        return None, payload.get("usage", {}).get("total_tokens")
    return content.strip().strip("`"), payload.get("usage", {}).get("total_tokens")


def run_experiments(dataset: dict[str, Any]) -> dict[str, Any]:
    cases = dataset.get("cases")
    corpus = dataset.get("memory_corpus")
    if not isinstance(cases, list) or not cases or not isinstance(corpus, list) or not corpus:
        raise ValueError("Executable benchmark dataset requires cases and memory_corpus")
    if any(not all(isinstance(item.get(field), str) and item[field]
                   for field in ("memory_id", "project_scope", "content")) for item in corpus):
        raise ValueError("Every corpus record needs memory_id, project_scope, and content")

    settings = get_settings()
    observations: dict[str, Any] = {"run_id": str(uuid4()),
        "configuration": {"dataset_synthetic": bool(dataset.get("synthetic")),
                          "root_cause_model": "openai/gpt-oss-20b" if settings.groq_api_key else None,
                          "retrieval_input": "identical query and memory_corpus per case"},
        "methods": {method: {"status": "not_run", "cases": {}} for method in METHODS}}

    connection = None
    engine = None
    try:
        engine = create_engine(normalize_database_url(settings.database_url),
                               pool_pre_ping=True, connect_args={"connect_timeout": 5})
        connection = engine.connect()
        connection.begin()
        observations["methods"]["postgresql"]["status"] = "measured"
    except Exception:  # noqa: BLE001 - backend availability must be reported as unmeasured.
        observations["methods"]["postgresql"]["status"] = "unavailable"

    hindsight_scope_ids: tuple[str, dict[str, str]] | None = None
    if settings.hindsight_api_key:
        try:
            scopes = {memory["project_scope"]: memory["project_scope"] for memory in corpus}
            hindsight_scope_ids = _seed_hindsight(corpus, scopes)
            observations["methods"]["hindsight"]["status"] = "measured"
        except Exception:  # noqa: BLE001 - backend availability must be reported as unmeasured.
            observations["methods"]["hindsight"]["status"] = "unavailable"
    else:
        observations["methods"]["hindsight"]["status"] = "not_configured"

    # Stateless investigation is executable even with retrieval/model providers absent.
    observations["methods"]["stateless"]["status"] = "measured"
    if (observations["methods"]["postgresql"]["status"] == "measured"
            and observations["methods"]["hindsight"]["status"] == "measured"):
        observations["methods"]["hybrid"]["status"] = "measured"
    else:
        observations["methods"]["hybrid"]["status"] = "unavailable"

    for case in cases:
        case_id, query, scope = case["case_id"], case["query"], case["project_scope"]
        in_scope_corpus = [item for item in corpus if item["project_scope"] == scope]
        for method in METHODS:
            if observations["methods"][method]["status"] != "measured":
                continue
            started = time.perf_counter()
            retrieved: list[str] = []
            try:
                if method in {"postgresql", "hybrid"}:
                    if connection is None:
                        raise RuntimeError("PostgreSQL is unavailable")
                    retrieved.extend(_postgres_retrieval(connection, corpus, scope, query))
                if method in {"hindsight", "hybrid"}:
                    if hindsight_scope_ids is None:
                        raise RuntimeError("Hindsight is unavailable")
                    organization_id, projects = hindsight_scope_ids
                    retrieved.extend(_hindsight_retrieval(organization_id, projects[scope], query))
                retrieved = list(dict.fromkeys(retrieved))
                contexts = [item for item in in_scope_corpus if item["memory_id"] in retrieved]
                root_cause, tokens = _infer_root_cause(query, contexts, settings)
                observations["methods"][method]["cases"][case_id] = {
                    "root_cause": root_cause,
                    "retrieved_memory_ids": retrieved,
                    "latency_ms": round((time.perf_counter() - started) * 1000, 3),
                    "token_count": tokens,
                    "cost_usd": None,
                }
            except Exception as exc:  # noqa: BLE001 - failed provider execution is an unavailable measurement.
                observations["methods"][method]["status"] = "unavailable"
                observations["methods"][method]["error_type"] = type(exc).__name__
                observations["methods"][method]["cases"] = {}
    if connection is not None:
        connection.rollback()
        connection.close()
    if engine is not None:
        engine.dispose()
    return observations


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path,
                        default=Path(__file__).with_name("operational_memory_cases.json"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    dataset = json.loads(args.dataset.read_text(encoding="utf-8"))
    observations = run_experiments(dataset)
    result = evaluate(dataset, observations)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
