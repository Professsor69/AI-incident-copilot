"""
Cross-Encoder Reranker — Phase 3.5

Takes the Top-N RRF results and reranks them using a cross-encoder model.
Unlike bi-encoder embeddings, a cross-encoder scores the exact query-chunk
pair jointly, producing higher precision for the final Top-K.
"""

from sentence_transformers import CrossEncoder  # type: ignore[import-untyped]

DEFAULT_RERANKER_MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"


class CrossEncoderReranker:
    """Cross-encoder reranker backed by sentence-transformers CrossEncoder."""

    def __init__(self, model_name: str = DEFAULT_RERANKER_MODEL) -> None:
        self.model_name = model_name
        self._model: CrossEncoder | None = None

    def load(self) -> CrossEncoder:
        """Lazily load the cross-encoder model once and cache it."""
        if self._model is None:
            self._model = CrossEncoder(self.model_name)
        return self._model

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
            max_candidates: Maximum number of RRF candidates to pass to the cross-encoder.

        Returns:
            Top-k shallow-copied chunk dicts with 'rerank_score' sorted descending.
        """
        if not candidates or top_k <= 0:
            return []

        pool = candidates[:max_candidates]
        model = self.load()
        pairs = [[query, chunk["text"]] for chunk in pool]
        scores = model.predict(pairs)

        scored = [
            {**chunk, "rerank_score": float(score)}
            for chunk, score in zip(pool, scores, strict=True)
        ]
        scored.sort(key=lambda item: item["rerank_score"], reverse=True)
        return scored[:top_k]
