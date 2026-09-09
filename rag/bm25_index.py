"""
Sparse Keyword Index — Phase 3.3

BM25 (Best Match 25) sparse retrieval for exact keyword matching.
Catches error codes, service names, and technical terms that embedding models
routinely miss (e.g., "503", "ERR_TIMEOUT", "checkout-service").

Uses rank-bm25 (BM25Okapi variant — standard TF-IDF with length normalisation).
"""

from rank_bm25 import BM25Okapi  # type: ignore[import-untyped]


class KeywordSearch:
    """BM25 sparse index for exact-match keyword retrieval."""

    def __init__(self) -> None:
        self.bm25: BM25Okapi | None = None
        self.chunks: list[dict] = []

    def build_index(self, chunks: list[dict]) -> None:
        """
        Tokenises all chunks and builds the BM25 index.

        Args:
            chunks: List of dicts with keys: id, text, source.
        """
        self.chunks = chunks
        # Simple whitespace tokenisation after lowercasing
        # Sufficient for SRE error codes and service names
        tokenized_texts = [c["text"].lower().split() for c in chunks]
        self.bm25 = BM25Okapi(tokenized_texts)

    def search(self, query: str, top_k: int = 10) -> list[dict]:
        """
        Scores all chunks against the query and returns top-k matches.

        Only chunks with a positive BM25 score (actual keyword overlap) are
        returned — avoids polluting the RRF merge with zero-signal results.

        Args:
            query: Free-text incident description.
            top_k: Maximum number of results to return.

        Returns:
            List of dicts with keys: id, text, source.
        """
        if not self.bm25:
            return []

        tokenized_query = query.lower().split()
        scores = self.bm25.get_scores(tokenized_query)

        # Sort by descending BM25 score
        best_indices = sorted(
            range(len(scores)),
            key=lambda i: scores[i],
            reverse=True,
        )[:top_k]

        search_results = []
        for idx in best_indices:
            if scores[idx] > 0:  # Only include chunks with genuine keyword overlap
                search_results.append(self.chunks[idx])

        return search_results
