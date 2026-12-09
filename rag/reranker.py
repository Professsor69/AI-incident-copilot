"""
Cross-Encoder Reranker — Phase 3.5

Takes the Top-N RRF results and reranks them using a cross-encoder model.
Falls back cleanly to a zero-PyTorch lexical + phrase-overlap scorer when
running in lightweight 512 MB cloud environments (`RAG_LIGHTWEIGHT=1` or
when `sentence_transformers` is not installed).
"""

import os
import re
from typing import Any

DEFAULT_RERANKER_MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"


def _use_lightweight_mode() -> bool:
    return os.getenv("RAG_LIGHTWEIGHT", "").strip().lower() in {"1", "true", "yes"}


def _lexical_joint_score(query: str, text: str, rrf_rank: int) -> float:
    """Lightweight joint query-chunk score using exact token, error-code, and bigram overlap."""
    q_tokens = re.findall(r"[a-z0-9_]+", query.lower())
    doc_lower = text.lower()
    doc_tokens = set(re.findall(r"[a-z0-9_]+", doc_lower))
    title_line = doc_lower.splitlines()[0] if doc_lower else ""

    if not q_tokens:
        return 0.0

    # Unique query token hits (reward rare/error tokens & title hits)
    token_hits = sum(1.0 for tok in set(q_tokens) if tok in doc_tokens)
    title_hits = sum(0.8 for tok in set(q_tokens) if tok in title_line)
    code_hits = sum(
        1.5 for tok in set(q_tokens) if ("_" in tok or tok.isdigit()) and tok in doc_tokens
    )
    bigram_hits = 0.0
    for i in range(len(q_tokens) - 1):
        bigram = f"{q_tokens[i]} {q_tokens[i + 1]}"
        if bigram in doc_lower:
            bigram_hits += 1.2

    coverage = token_hits / len(set(q_tokens))
    rrf_prior = 1.0 / (rrf_rank + 1)
    return round(coverage * 4.0 + title_hits + code_hits + bigram_hits + rrf_prior, 4)


class CrossEncoderReranker:
    """Cross-encoder reranker with automatic zero-PyTorch lightweight fallback."""

    def __init__(self, model_name: str = DEFAULT_RERANKER_MODEL) -> None:
        self.model_name = model_name
        self._model: Any = None
        self._lightweight = _use_lightweight_mode()

    def load(self) -> Any | None:
        """Lazily load the cross-encoder model if available and not in lightweight mode."""
        if self._lightweight:
            return None
        if self._model is not None:
            return self._model

        try:
            from sentence_transformers import CrossEncoder  # type: ignore[import-untyped]

            self._model = CrossEncoder(self.model_name)
            return self._model
        except ImportError:
            self._lightweight = True
            return None

    def rerank(
        self,
        query: str,
        candidates: list[dict],
        top_k: int = 3,
        max_candidates: int = 15,
    ) -> list[dict]:
        """Rerank candidate chunks by exact query-chunk relevance.

        Args:
            query: The diagnostic query string.
            candidates: Ranked chunks from RRF (each with a 'text' key).
            top_k: Number of final results to return.
            max_candidates: Maximum number of RRF candidates to score.

        Returns:
            Top-k shallow-copied chunk dicts with 'rerank_score' sorted descending.
        """
        if not candidates or top_k <= 0:
            return []

        pool = candidates[:max_candidates]
        model = self.load()
        if model is None:
            scored = [
                {**chunk, "rerank_score": _lexical_joint_score(query, chunk["text"], idx)}
                for idx, chunk in enumerate(pool)
            ]
        else:
            pairs = [[query, chunk["text"]] for chunk in pool]
            scores = model.predict(pairs)
            scored = [
                {**chunk, "rerank_score": float(score)}
                for chunk, score in zip(pool, scores, strict=True)
            ]

        scored.sort(key=lambda item: item["rerank_score"], reverse=True)
        return scored[:top_k]
