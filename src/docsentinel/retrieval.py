"""Hybrid retrieval (BM25 + optional dense embeddings with Reciprocal Rank Fusion)."""
from __future__ import annotations

import math
import re
from typing import Any, Callable

import numpy as np
from rank_bm25 import BM25Okapi


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.casefold())


def reciprocal_rank_fusion(
    ranked_lists: list[list[str]],
    k: int = 60,
) -> dict[str, float]:
    """Combine multiple ranked chunk_id lists using Reciprocal Rank Fusion (RRF)."""
    scores: dict[str, float] = {}
    for ranked in ranked_lists:
        for rank, chunk_id in enumerate(ranked, start=1):
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (k + rank)
    return scores


class HybridRetriever:
    """Retrieves relevant chunks using BM25 and optional dense embeddings."""

    def __init__(
        self,
        chunks: list[dict[str, Any]],
        embed_fn: Callable[[list[str]], list[list[float]]] | None = None,
    ) -> None:
        if not chunks:
            raise ValueError("Cannot build retriever with an empty chunk list.")
        self.chunks = chunks
        self.chunk_by_id = {c["chunk_id"]: c for c in chunks}
        self._tokenized_corpus = [_tokenize(c["text"]) for c in chunks]
        self._bm25 = BM25Okapi(self._tokenized_corpus)
        self._embed_fn = embed_fn
        self._chunk_embeddings: np.ndarray | None = None

        if self._embed_fn is not None:
            vectors = self._embed_fn([c["text"] for c in chunks])
            self._chunk_embeddings = np.asarray(vectors, dtype=np.float32)

    def retrieve(self, query: str, top_k: int = 5) -> list[dict[str, Any]]:
        """Return top-k chunks ranked by BM25 or Hybrid RRF."""
        if not query or not query.strip():
            return []

        tokens = _tokenize(query)
        bm25_scores = self._bm25.get_scores(tokens)
        bm25_order = [
            self.chunks[i]["chunk_id"]
            for i in np.argsort(bm25_scores)[::-1]
            if bm25_scores[i] > 0
        ]

        # If no lexical match at all, fall back to top BM25 indices so caller still gets context
        if not bm25_order:
            bm25_order = [self.chunks[i]["chunk_id"] for i in np.argsort(bm25_scores)[::-1]]

        ranked_lists = [bm25_order]

        if self._embed_fn is not None and self._chunk_embeddings is not None:
            q_vec = np.asarray(self._embed_fn([query])[0], dtype=np.float32)
            q_norm = np.linalg.norm(q_vec) or 1.0
            c_norms = np.linalg.norm(self._chunk_embeddings, axis=1)
            c_norms = np.where(c_norms == 0, 1.0, c_norms)
            sims = (self._chunk_embeddings @ q_vec) / (c_norms * q_norm)
            dense_order = [self.chunks[i]["chunk_id"] for i in np.argsort(sims)[::-1]]
            ranked_lists.append(dense_order)

        fused = reciprocal_rank_fusion(ranked_lists)
        sorted_ids = sorted(fused.keys(), key=lambda cid: fused[cid], reverse=True)[:top_k]

        results: list[dict[str, Any]] = []
        for cid in sorted_ids:
            chunk = dict(self.chunk_by_id[cid])
            chunk["retrieval_score"] = round(fused[cid], 6)
            results.append(chunk)
        return results
