"""L2 Semantic Entailment Verification.

Assesses whether a verified quote actually supports the associated claim,
rather than merely whether the words match.
"""
from __future__ import annotations

import json
import re
from typing import Any


def _lexical_overlap_entailment(claim: str, quote: str) -> dict[str, Any]:
    """Deterministic fallback when no LLM/NLI client is available."""
    c_tokens = set(re.findall(r"[a-z0-9]+", claim.casefold()))
    q_tokens = set(re.findall(r"[a-z0-9]+", quote.casefold()))
    if not c_tokens:
        return {"l2_verdict": "INSUFFICIENT", "l2_confidence": 0.0, "l2_method": "lexical_fallback"}
    overlap = len(c_tokens & q_tokens) / len(c_tokens)
    if overlap >= 0.5:
        verdict = "SUPPORTED"
    elif overlap >= 0.25:
        verdict = "INSUFFICIENT"
    else:
        verdict = "INSUFFICIENT"
    return {
        "l2_verdict": verdict,
        "l2_confidence": round(overlap, 3),
        "l2_method": "lexical_fallback",
        "l2_note": "Offline lexical-overlap heuristic; not a full semantic NLI judgment.",
    }


def verify_entailment(
    claim_text: str,
    quote_text: str,
    client: Any | None = None,
    model: str = "gpt-4o-mini",
) -> dict[str, Any]:
    """Evaluate whether `quote_text` semantically supports `claim_text`.

    Returns one of: SUPPORTED, CONTRADICTED, INSUFFICIENT.
    """
    if not client:
        return _lexical_overlap_entailment(claim_text, quote_text)

    prompt = (
        "Determine whether the Evidence Quote semantically supports the Claim.\n"
        'Respond ONLY with JSON: {"verdict": "SUPPORTED" | "CONTRADICTED" | "INSUFFICIENT", "reason": "..."}\n\n'
        f"Claim: {claim_text}\n"
        f"Evidence Quote: {quote_text}"
    )
    try:
        resp = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
            temperature=0.0,
            timeout=20.0,
        )
        data = json.loads(resp.choices[0].message.content or "{}")
        verdict = data.get("verdict", "INSUFFICIENT")
        if verdict not in {"SUPPORTED", "CONTRADICTED", "INSUFFICIENT"}:
            verdict = "INSUFFICIENT"
        return {
            "l2_verdict": verdict,
            "l2_confidence": 1.0 if verdict == "SUPPORTED" else 0.0,
            "l2_method": "llm_nli",
            "l2_note": data.get("reason", ""),
        }
    except Exception as exc:
        fallback = _lexical_overlap_entailment(claim_text, quote_text)
        fallback["l2_note"] = f"LLM NLI failed ({exc}); fell back to lexical heuristic."
        return fallback
