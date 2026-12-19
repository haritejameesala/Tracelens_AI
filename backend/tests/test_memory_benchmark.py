import json
from pathlib import Path

from backend.evaluation.memory_benchmark import evaluate


def test_benchmark_scores_only_observed_results_and_keeps_missing_methods_unmeasured():
    dataset_path = Path(__file__).parents[1] / "evaluation" / "operational_memory_cases.json"
    dataset = json.loads(dataset_path.read_text(encoding="utf-8"))
    case = dataset["cases"][0]
    observations = {"run_id": "test-run", "configuration": {"model": "test-fixture"},
                    "methods": {"postgresql": {"status": "measured", "cases": {
                        case["case_id"]: {
                            "root_cause": case["ground_truth_root_cause"],
                            "retrieved_memory_ids": [case["relevant_memory_ids"][0],
                                                     case["foreign_memory_ids"][0]],
                            "latency_ms": 12.5, "token_count": 30, "cost_usd": 0.001,
                        },
                    }}}}
    result = evaluate(dataset, observations)
    measured = result["methods"]["postgresql"]
    assert measured["status"] == "measured"
    assert measured["root_cause_accuracy"] == 1
    assert measured["retrieval_precision"] == 0.5
    assert measured["cross_tenant_leakage_rate"] == 0.5
    assert measured["mean_latency_ms"] == 12.5
    assert result["methods"]["hindsight"]["status"] == "not_run"
    assert result["methods"]["hindsight"]["root_cause_accuracy"] is None
