"""Reproducible evaluation comparing Baseline RAG vs. DocSentinel Verified RAG."""
from __future__ import annotations

import json
from pathlib import Path

from docsentinel.config import Settings
from docsentinel.generator import LLMGenerator
from docsentinel.pipeline import run_baseline_qa, run_verified_qa


def load_dataset(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def main() -> int:
    settings = Settings.from_env()
    dataset_path = Path(__file__).parent / "dataset.jsonl"
    cases = load_dataset(dataset_path)
    generator = LLMGenerator(
        api_key=settings.openai_api_key,
        model=settings.llm_model,
        base_url=settings.openai_base_url,
    )

    if not generator.is_configured:
        print("OPENAI_API_KEY is not set. Skipping live LLM evaluation.")
        print(f"Loaded {len(cases)} frozen evaluation cases from {dataset_path}.")
        print("Set OPENAI_API_KEY and re-run `python eval/run_eval.py` to measure live Baseline vs. Verified RAG.")
        return 0

    baseline_latencies: list[float] = []
    verified_latencies: list[float] = []
    verified_abstained = 0
    verified_supported_claims = 0
    verified_total_claims = 0
    total_cost = 0.0

    for case in cases:
        b_res = run_baseline_qa(case["question"], case["chunks"], generator)
        v_res = run_verified_qa(case["question"], case["chunks"], generator, settings=settings)

        baseline_latencies.append(b_res["metrics"]["latency_ms"])
        verified_latencies.append(v_res["metrics"]["latency_ms"])
        total_cost += b_res["metrics"]["estimated_cost_usd"] + v_res["metrics"]["estimated_cost_usd"]

        if v_res["abstained"]:
            verified_abstained += 1
        verified_supported_claims += v_res["supported_claim_count"]
        verified_total_claims += v_res["claim_count"]

    n = len(cases)
    summary = {
        "dataset_size": n,
        "model": settings.llm_model,
        "baseline_avg_latency_ms": round(sum(baseline_latencies) / n, 2),
        "verified_avg_latency_ms": round(sum(verified_latencies) / n, 2),
        "verified_abstention_rate": round(verified_abstained / n, 3),
        "verified_answer_coverage": round((n - verified_abstained) / n, 3),
        "verified_claim_precision": round(
            verified_supported_claims / verified_total_claims, 3
        ) if verified_total_claims else 0.0,
        "total_estimated_cost_usd": round(total_cost, 6),
    }
    out_path = Path(__file__).parent / "results.json"
    out_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
