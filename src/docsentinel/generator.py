"""LLM answer generation for Baseline RAG and Structured Claim+Quote RAG."""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from openai import OpenAI, OpenAIError


@dataclass
class GenerationResult:
    """Output from an LLM generation call including usage metadata."""

    raw_text: str
    claims: list[dict[str, Any]]
    abstain_reason: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    error: str | None = None


def _format_context(chunks: list[dict[str, Any]]) -> str:
    lines = []
    for c in chunks:
        meta = f"(doc={c.get('doc_id', '?')}, page={c.get('page', '?')})"
        lines.append(f"[{c['chunk_id']}] {meta}\n{c['text']}")
    return "\n\n".join(lines)


def _estimate_cost_usd(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    # Approximate pricing for gpt-4o-mini ($0.15/1M in, $0.60/1M out)
    if "4o-mini" in model:
        return (prompt_tokens * 0.15 + completion_tokens * 0.60) / 1_000_000
    return (prompt_tokens * 0.50 + completion_tokens * 1.50) / 1_000_000


class LLMGenerator:
    """Generates baseline or structured claim-level answers from retrieved chunks."""

    def __init__(
        self,
        api_key: str | None,
        model: str = "gpt-4o-mini",
        base_url: str | None = None,
        client: Any | None = None,
    ) -> None:
        self.model = model
        if client is not None:
            self.client = client
        elif api_key:
            self.client = OpenAI(api_key=api_key, base_url=base_url)
        else:
            self.client = None

    @property
    def is_configured(self) -> bool:
        return self.client is not None

    def generate_baseline(self, question: str, chunks: list[dict[str, Any]]) -> GenerationResult:
        """Standard RAG: generate a prose answer with inline [chunk_id] citations."""
        if not self.client:
            return GenerationResult(
                raw_text="",
                claims=[],
                error="OPENAI_API_KEY is not configured.",
            )
        context = _format_context(chunks)
        prompt = (
            "Answer the question using ONLY the provided context. "
            "Cite sources using [chunk_id]. If the context does not contain the answer, say so.\n\n"
            f"Context:\n{context}\n\nQuestion: {question}"
        )
        try:
            resp = self.client.chat.completions.create(
                model=self.model,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.0,
                timeout=30.0,
            )
            text = resp.choices[0].message.content or ""
            usage = getattr(resp, "usage", None)
            return GenerationResult(
                raw_text=text,
                claims=[],
                prompt_tokens=getattr(usage, "prompt_tokens", 0) or 0,
                completion_tokens=getattr(usage, "completion_tokens", 0) or 0,
                total_tokens=getattr(usage, "total_tokens", 0) or 0,
            )
        except (OpenAIError, Exception) as exc:
            return GenerationResult(raw_text="", claims=[], error=f"LLM API error: {exc}")

    def generate_structured(self, question: str, chunks: list[dict[str, Any]]) -> GenerationResult:
        """Structured RAG: return JSON with individual claims, exact quotes, and chunk_ids."""
        if not self.client:
            return GenerationResult(
                raw_text="",
                claims=[],
                error="OPENAI_API_KEY is not configured.",
            )
        context = _format_context(chunks)
        system_msg = (
            "You are an evidence-first document QA assistant. "
            "Break your answer into atomic factual claims. For each claim, provide:\n"
            '- "text": the factual claim\n'
            '- "chunk_id": the exact chunk_id from the context\n'
            '- "quote": a verbatim quote (at least 4 words / 20 characters) copied directly from that chunk\n'
            "Never invent chunk_ids or quotes. If the context is insufficient, return an empty claims list "
            'and set "abstain_reason". Respond ONLY with valid JSON: '
            '{"claims": [...], "abstain_reason": null | "..."}'
        )
        user_msg = f"Context:\n{context}\n\nQuestion: {question}"
        try:
            resp = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": system_msg},
                    {"role": "user", "content": user_msg},
                ],
                response_format={"type": "json_object"},
                temperature=0.0,
                timeout=30.0,
            )
            raw = resp.choices[0].message.content or "{}"
            usage = getattr(resp, "usage", None)
            parsed = json.loads(raw)
            claims = parsed.get("claims", [])
            if not isinstance(claims, list):
                claims = []
            return GenerationResult(
                raw_text=raw,
                claims=claims,
                abstain_reason=parsed.get("abstain_reason"),
                prompt_tokens=getattr(usage, "prompt_tokens", 0) or 0,
                completion_tokens=getattr(usage, "completion_tokens", 0) or 0,
                total_tokens=getattr(usage, "total_tokens", 0) or 0,
            )
        except json.JSONDecodeError as exc:
            return GenerationResult(raw_text="", claims=[], error=f"Malformed JSON from LLM: {exc}")
        except (OpenAIError, Exception) as exc:
            return GenerationResult(raw_text="", claims=[], error=f"LLM API error: {exc}")
