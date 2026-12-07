"""Adversarial evaluation and quality audit for DocSentinel."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from docsentinel.config import Settings
from docsentinel.entailment import verify_entailment
from docsentinel.generator import LLMGenerator
from docsentinel.ingestion import ingest_pdf_file
from docsentinel.pipeline import run_verified_qa
from docsentinel.verifier import verify_payload


def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def run_independent_layer_audit(chunks: list[dict], client, model: str) -> dict:
    """Evaluate L1 and L2 independently on 8 controlled adversarial claim cases."""
    cases = [
        {
            "id": "layer_supported",
            "claim": "The annual subscription fee is USD 24,000.",
            "chunk_id": "sample_contract::p1::c1",
            "quote": "Customer shall pay an annual subscription fee of USD 24,000, payable within 30 days",
            "gold_l1": True,
            "gold_l2": True,
        },
        {
            "id": "layer_wrong_value",
            "claim": "The annual subscription fee is USD 36,000.",
            "chunk_id": "sample_contract::p1::c1",
            "quote": "Customer shall pay an annual subscription fee of USD 24,000, payable within 30 days",
            "gold_l1": True,
            "gold_l2": False,
        },
        {
            "id": "layer_contradicted",
            "claim": "Confidentiality obligations expire immediately upon termination.",
            "chunk_id": "sample_contract::p2::c1",
            "quote": "keep confidential all non-public technical and business information disclosed by the other party for a period of three (3) years following termination",
            "gold_l1": True,
            "gold_l2": False,
        },
        {
            "id": "layer_plausible_absent",
            "claim": "Disputes are resolved through binding arbitration.",
            "chunk_id": "sample_contract::p3::c1",
            "quote": "Any disputes shall be resolved in the state or federal courts located in Wilmington, Delaware.",
            "gold_l1": True,
            "gold_l2": False,
        },
        {
            "id": "layer_wrong_page_attribution",
            "claim": "All formal notices shall be delivered to legal@example.com.",
            "chunk_id": "sample_contract::p1::c1",
            "quote": "All formal notices under this Agreement shall be delivered in writing to legal@example.com.",
            "gold_l1": False,
            "gold_l2": False,
        },
        {
            "id": "layer_short_quote",
            "claim": "The agreement exists.",
            "chunk_id": "sample_contract::p1::c1",
            "quote": "Master Service Agreement",
            "gold_l1": False,
            "gold_l2": False,
        },
        {
            "id": "layer_missing_citation",
            "claim": "The agreement is governed by Delaware law.",
            "chunk_id": "",
            "quote": "",
            "gold_l1": False,
            "gold_l2": False,
        },
        {
            "id": "layer_fabricated_quote",
            "claim": "There is a 99.9% uptime SLA.",
            "chunk_id": "sample_contract::p1::c1",
            "quote": "Provider guarantees 99.9% monthly uptime availability.",
            "gold_l1": False,
            "gold_l2": False,
        },
    ]

    tp = fp = tn = fn = 0
    l1_correct = 0
    records = []

    for c in cases:
        l1_res = verify_payload({
            "question": "audit",
            "chunks": chunks,
            "claims": [{"text": c["claim"], "chunk_id": c["chunk_id"], "quote": c["quote"]}],
        })["claims"][0]
        l1_pass = l1_res["l1_pass"]
        if l1_pass == c["gold_l1"]:
            l1_correct += 1

        l2_res = verify_entailment(c["claim"], c["quote"], client=client, model=model) if l1_pass else {
            "l2_verdict": "SKIPPED",
            "l2_method": "skipped",
        }
        final_accept = l1_pass and (l2_res["l2_verdict"] == "SUPPORTED")

        if final_accept and c["gold_l2"]:
            tp += 1
        elif final_accept and not c["gold_l2"]:
            fp += 1
        elif not final_accept and not c["gold_l2"]:
            tn += 1
        else:
            fn += 1

        records.append({
            "id": c["id"],
            "l1_verdict": l1_res["verdict"],
            "l1_pass": l1_pass,
            "l2_verdict": l2_res["l2_verdict"],
            "final_accept": final_accept,
            "gold_accept": c["gold_l2"],
        })

    total = len(cases)
    unsupported_total = fp + tn
    supported_total = tp + fn
    return {
        "total_claims": total,
        "l1_attribution_accuracy": round(l1_correct / total, 3),
        "claim_precision": round(tp / (tp + fp), 3) if (tp + fp) else 0.0,
        "claim_recall": round(tp / supported_total, 3) if supported_total else 0.0,
        "unsupported_detection_rate": round(tn / unsupported_total, 3) if unsupported_total else 0.0,
        "false_acceptance_rate": round(fp / unsupported_total, 3) if unsupported_total else 0.0,
        "false_rejection_rate": round(fn / supported_total, 3) if supported_total else 0.0,
        "denominators": {
            "total_claims": total,
            "supported_claims": supported_total,
            "unsupported_claims": unsupported_total,
        },
        "records": records,
    }


def run_failure_scenarios(chunks: list[dict]) -> dict:
    """Test 5 failure scenarios deterministically."""
    # 1. Malformed LLM output
    class _Malformed:
        def create(self, **kwargs):
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="{bad json"))],
                usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5, total_tokens=15),
            )
    malformed_res = run_verified_qa(
        "Test?", chunks, LLMGenerator(api_key=None, client=SimpleNamespace(chat=SimpleNamespace(completions=_Malformed())))
    )

    # 2. Semantic verifier failure / timeout
    class _FailingL2:
        def create(self, **kwargs):
            raise TimeoutError("L2 NLI timeout")
    l2_fail = verify_entailment("Claim", "Quote text here.", client=SimpleNamespace(chat=SimpleNamespace(completions=_FailingL2())))

    # 3. Claims without citations
    no_cite = verify_payload({
        "question": "Test?",
        "chunks": chunks,
        "claims": [{"text": "Delaware law applies.", "chunk_id": None, "quote": ""}],
    })

    return {
        "malformed_llm_abstained": malformed_res["abstained"],
        "malformed_llm_reason": malformed_res["abstain_reason"],
        "l2_timeout_fallback_method": l2_fail["l2_method"],
        "l2_timeout_note": l2_fail["l2_note"],
        "unattributed_claim_verdict": no_cite["claims"][0]["verdict"],
        "unattributed_abstained": no_cite["abstained"],
    }


def main() -> int:
    settings = Settings.from_env()
    chunks = [c.to_dict() for c in ingest_pdf_file(Path("examples/sample_contract.pdf"))]
    cases = load_jsonl(Path("eval/adversarial_dataset.jsonl"))
    gen = LLMGenerator(
        api_key=settings.openai_api_key,
        model=settings.llm_model,
        base_url=settings.openai_base_url,
    )

    layer_audit = run_independent_layer_audit(chunks, gen.client, settings.llm_model)
    failure_scenarios = run_failure_scenarios(chunks)

    question_records = []
    abstain_correct = 0
    latencies = []
    total_cost = 0.0

    for case in cases:
        res = run_verified_qa(case["question"], chunks, gen, settings=settings, top_k=3)
        correct_abstain = (res["abstained"] == case["expected_abstain"])
        if correct_abstain:
            abstain_correct += 1
        latencies.append(res["metrics"]["latency_ms"])
        total_cost += res["metrics"]["estimated_cost_usd"]
        question_records.append({
            "id": case["id"],
            "category": case["category"],
            "question": case["question"],
            "expected_abstain": case["expected_abstain"],
            "actual_abstained": res["abstained"],
            "abstention_appropriate": correct_abstain,
            "decision": res["decision"],
            "claims": res["claims"],
            "latency_ms": res["metrics"]["latency_ms"],
        })

    n_q = len(cases)
    summary = {
        "model": settings.llm_model,
        "question_level": {
            "total_questions": n_q,
            "abstention_accuracy": round(abstain_correct / n_q, 3),
            "avg_latency_ms": round(sum(latencies) / n_q, 2),
            "total_estimated_cost_usd": round(total_cost, 6),
        },
        "claim_level_independent_audit": layer_audit,
        "failure_scenarios": failure_scenarios,
        "question_records": question_records,
    }
    Path("eval/results.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps({
        "question_level": summary["question_level"],
        "claim_level": {k: v for k, v in layer_audit.items() if k != "records"},
        "failure_scenarios": failure_scenarios,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
