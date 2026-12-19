import json
from pathlib import Path

from backend.config import get_settings
from backend.evaluation import memory_benchmark_runner


def test_experiment_runner_uses_real_postgres_and_preserves_unavailable_methods(monkeypatch):
    dataset = json.loads((Path(__file__).parents[1] / "evaluation" /
                          "operational_memory_cases.json").read_text(encoding="utf-8"))
    monkeypatch.setattr(memory_benchmark_runner, "get_settings", lambda: get_settings().model_copy(
        update={"hindsight_api_key": None, "groq_api_key": None}))
    observations = memory_benchmark_runner.run_experiments(dataset)
    assert observations["configuration"]["dataset_synthetic"] is True
    assert observations["methods"]["stateless"]["status"] == "measured"
    assert observations["methods"]["postgresql"]["status"] == "measured"
    assert observations["methods"]["hindsight"]["status"] == "not_configured"
    assert observations["methods"]["hybrid"]["status"] == "unavailable"
    assert set(observations["methods"]["postgresql"]["cases"]) == {
        case["case_id"] for case in dataset["cases"]
    }
    for method in ("stateless", "postgresql"):
        for case in observations["methods"][method]["cases"].values():
            assert case["root_cause"] is None
            assert isinstance(case["latency_ms"], (int, float))
