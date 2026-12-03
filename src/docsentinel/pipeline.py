"""End-to-end Document QA and Evidence Verification pipeline."""
from __future__ import annotations

from typing import Any

from .config import Settings
from .entailment import verify_entailment
from .generator import LLMGenerator, _estimate_cost_usd
from .logging_utils import RunMetrics, get_logger, log_event, track_latency
from .retrieval import HybridRetriever
from .verifier import verify_payload

_logger = get_logger("docsentinel.pipeline")


def run_baseline_qa(
    question: str,
    chunks: list[dict[str, Any]],
    generator: LLMGenerator,
    top_k: int = 5,
) -> dict[str, Any]:
    """Baseline RAG: retrieve top-k chunks and generate a standard prose answer."""
    with track_latency() as timer:
        retriever = HybridRetriever(chunks)
        retrieved = retriever.retrieve(question, top_k=top_k)
        gen = generator.generate_baseline(question, retrieved)

    metrics = RunMetrics(
        latency_ms=timer["elapsed_ms"],
        prompt_tokens=gen.prompt_tokens,
        completion_tokens=gen.completion_tokens,
        total_tokens=gen.total_tokens,
        estimated_cost_usd=_estimate_cost_usd(
            generator.model, gen.prompt_tokens, gen.completion_tokens
        ),
    )
    log_event(_logger, "baseline_qa", question=question, error=gen.error, **metrics.to_dict())
    return {
        "mode": "baseline_rag",
        "question": question,
        "answer": gen.raw_text,
        "error": gen.error,
        "retrieved_chunks": retrieved,
        "metrics": metrics.to_dict(),
    }


def run_verified_qa(
    question: str,
    chunks: list[dict[str, Any]],
    generator: LLMGenerator,
    settings: Settings | None = None,
    top_k: int = 5,
) -> dict[str, Any]:
    """DocSentinel Verified RAG: retrieve, generate structured claims, run L1 + L2, and filter/abstain."""
    cfg = settings or Settings.from_env()
    with track_latency() as timer:
        retriever = HybridRetriever(chunks)
        retrieved = retriever.retrieve(question, top_k=top_k)
        gen = generator.generate_structured(question, retrieved)

        if gen.error:
            report: dict[str, Any] = {
                "question": question,
                "decision": "ABSTAIN",
                "abstained": True,
                "abstain_reason": gen.error,
                "claim_count": 0,
                "verified_claim_count": 0,
                "supported_claim_count": 0,
                "claims": [],
            }
        else:
            l1_report = verify_payload(
                {"question": question, "chunks": retrieved, "claims": gen.claims},
                min_quote_chars=cfg.min_quote_chars,
                min_quote_words=cfg.min_quote_words,
            )
            enriched_claims: list[dict[str, Any]] = []
            for claim_res in l1_report["claims"]:
                if claim_res["l1_pass"] and cfg.l2_enabled:
                    l2 = verify_entailment(
                        claim_text=claim_res["claim"],
                        quote_text=claim_res["quote"],
                        client=generator.client,
                        model=generator.model,
                    )
                    claim_res = {**claim_res, **l2}
                    claim_res["verified"] = l2["l2_verdict"] == "SUPPORTED"
                else:
                    claim_res = {
                        **claim_res,
                        "l2_verdict": "SKIPPED",
                        "l2_confidence": 0.0,
                        "l2_method": "skipped",
                        "verified": claim_res["l1_pass"] and not cfg.l2_enabled,
                    }
                enriched_claims.append(claim_res)

            supported_claims = [c for c in enriched_claims if c["verified"]]
            abstained = len(supported_claims) == 0
            abstain_reason = gen.abstain_reason if abstained and gen.abstain_reason else (
                "No claims passed L1 provenance and L2 semantic support verification."
                if abstained
                else None
            )

            report = {
                "question": question,
                "decision": "ABSTAIN" if abstained else "RETURN_VERIFIED",
                "abstained": abstained,
                "abstain_reason": abstain_reason,
                "claim_count": len(enriched_claims),
                "verified_claim_count": l1_report["verified_claim_count"],
                "supported_claim_count": len(supported_claims),
                "claims": enriched_claims,
                "supported_claims": supported_claims,
            }

    metrics = RunMetrics(
        latency_ms=timer["elapsed_ms"],
        prompt_tokens=gen.prompt_tokens,
        completion_tokens=gen.completion_tokens,
        total_tokens=gen.total_tokens,
        estimated_cost_usd=_estimate_cost_usd(
            generator.model, gen.prompt_tokens, gen.completion_tokens
        ),
    )
    log_event(
        _logger,
        "verified_qa",
        question=question,
        decision=report["decision"],
        claim_count=report["claim_count"],
        supported_claim_count=report["supported_claim_count"],
        **metrics.to_dict(),
    )
    return {
        "mode": "docsentinel_verified",
        **report,
        "retrieved_chunks": retrieved,
        "metrics": metrics.to_dict(),
    }
