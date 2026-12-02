"""Structured logging and latency/usage tracking for DocSentinel."""
from __future__ import annotations

import json
import logging
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Iterator


def get_logger(name: str = "docsentinel") -> logging.Logger:
    """Return a configured logger."""
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler()
        formatter = logging.Formatter(
            "%(asctime)s | %(levelname)s | %(name)s | %(message)s"
        )
        handler.setFormatter(formatter)
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
    return logger


@dataclass
class RunMetrics:
    """Tracks latency, token usage, and estimated cost for a single QA run."""

    latency_ms: float = 0.0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float = 0.0
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "latency_ms": round(self.latency_ms, 2),
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
            "estimated_cost_usd": round(self.estimated_cost_usd, 6),
            **self.extra,
        }


@contextmanager
def track_latency() -> Iterator[dict[str, float]]:
    """Context manager that records elapsed milliseconds."""
    state = {"elapsed_ms": 0.0}
    start = time.perf_counter()
    try:
        yield state
    finally:
        state["elapsed_ms"] = (time.perf_counter() - start) * 1000.0


def log_event(logger: logging.Logger, event: str, **fields: Any) -> None:
    """Emit a structured JSON log line."""
    payload = {"event": event, **fields}
    logger.info(json.dumps(payload, default=str))
