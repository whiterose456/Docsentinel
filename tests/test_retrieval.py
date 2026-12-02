from docsentinel.retrieval import HybridRetriever


def test_bm25_retrieval_ranks_relevant_chunk_first():
    chunks = [
        {"chunk_id": "c1", "text": "The sky is blue and clouds are white."},
        {"chunk_id": "c2", "text": "The agreement terminates on 31 December 2027 unless renewed."},
        {"chunk_id": "c3", "text": "Payment is due within 30 days of invoice."},
    ]
    retriever = HybridRetriever(chunks)
    results = retriever.retrieve("When does the agreement terminate?", top_k=2)
    assert len(results) == 2
    assert results[0]["chunk_id"] == "c2"


def test_hybrid_retrieval_with_dense_embeddings():
    chunks = [
        {"chunk_id": "c1", "text": "alpha beta"},
        {"chunk_id": "c2", "text": "gamma delta"},
    ]

    def fake_embed(texts: list[str]) -> list[list[float]]:
        return [[0.0, 1.0] if "gamma" in t or "delta" in t else [1.0, 0.0] for t in texts]

    retriever = HybridRetriever(chunks, embed_fn=fake_embed)
    results = retriever.retrieve("delta", top_k=1)
    assert results[0]["chunk_id"] == "c2"
