"""Score recorded operational-memory comparisons without inventing measurements.

The evaluator consumes outputs collected by real stateless, PostgreSQL, Hindsight,
and hybrid adapters. It only scores supplied observations; missing measurements stay
null and never get replaced by estimated values.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

METHODS = ("stateless", "postgresql", "hindsight", "hybrid")


def _normalize(value: Any) -> str:
    return " ".join(str(value or "").casefold().split())


def evaluate(dataset: dict[str, Any], observations: dict[str, Any]) -> dict[str, Any]:
    cases = dataset.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ValueError("Evaluation dataset must contain cases")
    methods = observations.get("methods", {})
    results: dict[str, Any] = {}
    for method in METHODS:
        method_data = methods.get(method)
        if not isinstance(method_data, dict) or method_data.get("status") != "measured":
            status = method_data.get("status", "not_run") if isinstance(method_data, dict) else "not_run"
            results[method] = {"status": status, "case_count": 0,
                               "root_cause_accuracy": None, "root_cause_observed_cases": 0,
                               "retrieval_precision": None,
                               "retrieval_recall": None, "cross_tenant_leakage_rate": None,
                               "mean_latency_ms": None, "token_count": None, "cost_usd": None}
            continue
        predictions = method_data.get("cases", {})
        measured = [case for case in cases if isinstance(predictions.get(case["case_id"]), dict)]
        if not measured:
            results[method] = {"status": "no_observations", "case_count": 0,
                               "root_cause_accuracy": None, "root_cause_observed_cases": 0,
                               "retrieval_precision": None,
                               "retrieval_recall": None, "cross_tenant_leakage_rate": None,
                               "mean_latency_ms": None, "token_count": None, "cost_usd": None}
            continue
        cause_correct = 0
        cause_observed = 0
        relevant_retrieved = 0
        retrieval_count = 0
        relevant_total = 0
        leaked = 0
        retrieved_total = 0
        latencies: list[float] = []
        token_counts: list[int] = []
        costs: list[float] = []
        tokens_complete = costs_complete = True
        for case in measured:
            prediction = predictions[case["case_id"]]
            if prediction.get("root_cause") is not None:
                cause_observed += 1
                cause_correct += _normalize(prediction.get("root_cause")) == _normalize(case.get("ground_truth_root_cause"))
            returned = [str(value) for value in prediction.get("retrieved_memory_ids", [])]
            relevant = set(map(str, case.get("relevant_memory_ids", [])))
            in_scope = set(map(str, case.get("in_scope_memory_ids", [])))
            foreign = set(map(str, case.get("foreign_memory_ids", [])))
            relevant_retrieved += len(set(returned) & relevant)
            retrieval_count += len(returned)
            relevant_total += len(relevant)
            leaked += len(set(returned) & foreign)
            retrieved_total += len(returned)
            if isinstance(prediction.get("latency_ms"), (int, float)):
                latencies.append(float(prediction["latency_ms"]))
            if isinstance(prediction.get("token_count"), int):
                token_counts.append(prediction["token_count"])
            else:
                tokens_complete = False
            if isinstance(prediction.get("cost_usd"), (int, float)):
                costs.append(float(prediction["cost_usd"]))
            else:
                costs_complete = False
            # Returned identifiers absent from the declared in-scope set are also leaks.
            leaked += len(set(returned) - in_scope - foreign)
        results[method] = {
            "status": "measured",
            "case_count": len(measured),
            "root_cause_accuracy": cause_correct / cause_observed if cause_observed else None,
            "root_cause_observed_cases": cause_observed,
            "retrieval_precision": relevant_retrieved / retrieval_count if retrieval_count else None,
            "retrieval_recall": relevant_retrieved / relevant_total if relevant_total else None,
            "cross_tenant_leakage_rate": leaked / retrieved_total if retrieved_total else 0.0,
            "mean_latency_ms": statistics.fmean(latencies) if latencies else None,
            "token_count": sum(token_counts) if tokens_complete else None,
            "cost_usd": sum(costs) if costs_complete else None,
        }
    dataset_bytes = json.dumps(dataset, sort_keys=True, separators=(",", ":")).encode()
    return {
        "benchmark_version": "operational-memory-benchmark/v1",
        "run_id": observations.get("run_id"),
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "dataset_sha256": hashlib.sha256(dataset_bytes).hexdigest(),
        "synthetic_dataset": bool(dataset.get("synthetic", False)),
        "configuration": observations.get("configuration", {}),
        "methods": results,
        "limitations": [
            "Scores describe only the supplied run observations.",
            "Root-cause scoring uses normalized exact match; human semantic review is not inferred.",
            "Cost and token totals are null unless every measured case supplies them.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path,
                        default=Path(__file__).with_name("operational_memory_cases.json"))
    parser.add_argument("--observations", type=Path, required=True,
                        help="JSON from actual method adapters; no predictions are generated here")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    dataset = json.loads(args.dataset.read_text(encoding="utf-8"))
    observations = json.loads(args.observations.read_text(encoding="utf-8"))
    result = evaluate(dataset, observations)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
