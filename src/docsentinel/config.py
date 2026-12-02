"""Configuration management for DocSentinel."""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    """Runtime settings loaded from environment variables."""

    openai_api_key: str | None = None
    openai_base_url: str | None = None
    llm_model: str = "gpt-4o-mini"
    embedding_model: str = "text-embedding-3-small"
    chunk_size: int = 800
    chunk_overlap: int = 150
    top_k_retrieval: int = 5
    min_quote_chars: int = 20
    min_quote_words: int = 4
    l2_enabled: bool = True

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            openai_api_key=os.getenv("OPENAI_API_KEY") or None,
            openai_base_url=os.getenv("OPENAI_BASE_URL") or None,
            llm_model=os.getenv("DOCSENTINEL_MODEL", "gpt-4o-mini"),
            embedding_model=os.getenv("DOCSENTINEL_EMBEDDING_MODEL", "text-embedding-3-small"),
            chunk_size=int(os.getenv("DOCSENTINEL_CHUNK_SIZE", "800")),
            chunk_overlap=int(os.getenv("DOCSENTINEL_CHUNK_OVERLAP", "150")),
            top_k_retrieval=int(os.getenv("DOCSENTINEL_TOP_K", "5")),
            min_quote_chars=int(os.getenv("DOCSENTINEL_MIN_QUOTE_CHARS", "20")),
            min_quote_words=int(os.getenv("DOCSENTINEL_MIN_QUOTE_WORDS", "4")),
            l2_enabled=os.getenv("DOCSENTINEL_L2_ENABLED", "true").lower() in ("1", "true", "yes"),
        )
