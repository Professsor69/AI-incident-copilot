"""
Reciprocal Rank Fusion — Phase 3.4

Pure-math function to merge dense and sparse ranked lists.
No model required — the math handles cross-system score normalisation.

Formula:  RRF(d) = sum( 1 / (k + rank(d)) )
          where k=60 is the standard smoothing constant (from the original 2009 paper).

Why RRF works:
  - Dense scores and BM25 scores live on completely different scales.
  - RRF is rank-based, so it's immune to this mismatch.
  - A chunk ranked #1 in both lists gets ~2/(60+1) ≈ 0.033 — a strong signal.
  - A chunk ranked #1 in only one list gets ~1/(60+1) ≈ 0.016.
"""


def combine_results_rrf(
    dense_results: list[dict],
    sparse_results: list[dict],
    k: int = 60,
) -> list[dict]:
    """
    Merges dense and sparse result lists using Reciprocal Rank Fusion.

    Args:
        dense_results: Ordered list from ChromaDB (best first).
        sparse_results: Ordered list from BM25 (best first).
        k: RRF smoothing constant (default 60 per original paper).

    Returns:
        Merged list sorted by descending RRF score.
        Chunks appearing in both lists receive combined scores.
    """
    scores: dict[str, float] = {}
    chunk_map: dict[str, dict] = {}

    # Score dense results
    for rank, chunk in enumerate(dense_results):
        chunk_id = chunk["id"]
        chunk_map[chunk_id] = chunk
        scores[chunk_id] = 1.0 / (k + rank + 1)

    # Score sparse results — add to existing score if chunk appears in both
    for rank, chunk in enumerate(sparse_results):
        chunk_id = chunk["id"]
        chunk_map[chunk_id] = chunk
        rrf_score = 1.0 / (k + rank + 1)

        if chunk_id in scores:
            scores[chunk_id] += rrf_score  # Reward appearing in both lists
        else:
            scores[chunk_id] = rrf_score

    # Sort by final combined RRF score (descending)
    sorted_ids = sorted(scores.keys(), key=lambda x: scores[x], reverse=True)
    return [chunk_map[cid] for cid in sorted_ids]
