"""
Hybrid RAG Pipeline — Phase 3.5

Master orchestrator that runs the full 4-stage retrieval pipeline:
  1. Dense search   — ChromaDB + OpenAI embeddings (semantic meaning)
  2. Sparse search  — BM25 (exact keyword match)
  3. RRF fusion     — mathematically merges the two ranked lists
  4. Cross-encoder reranking — scores query-chunk pairs jointly (not independently)
     to guarantee the correct runbook lands in Top-3.

The cross-encoder is the quality gate: it reads both the query and the chunk
together and produces a relevance score, unlike bi-encoders which score each
independently. This catches subtle distinctions (e.g., RB-001 vs RB-002 when
both mention "payment-gateway").
"""

from sentence_transformers import CrossEncoder  # type: ignore[import-untyped]

from rag.bm25_index import KeywordSearch
from rag.chunker import get_markdown_chunks
from rag.embedder import DenseSearch
from rag.rrf import combine_results_rrf


class HybridRAGPipeline:
    """
    End-to-end Hybrid RAG pipeline:
    Dense + Sparse → RRF → Cross-Encoder Reranker → Top-K results.
    """

    def __init__(self) -> None:
        self.dense_db = DenseSearch()
        self.keyword_db = KeywordSearch()
        # Lightweight cross-encoder — accurate reranker, fast on CPU
        self.reranker = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")

    def build_all_indexes(self) -> None:
        """
        Loads all runbooks, builds both indexes, and readies the pipeline.
        Call once at startup before serving search queries.
        """
        print("1. Slicing markdown runbooks...")
        all_chunks = get_markdown_chunks()
        print(
            f"   -> {len(all_chunks)} chunks from {len({c['source'] for c in all_chunks})} runbooks"
        )

        print("2. Building dense vector index (OpenAI + ChromaDB)...")
        self.dense_db.add_chunks(all_chunks)
        print(f"   -> {len(all_chunks)} vectors indexed")

        print("3. Building sparse keyword index (BM25)...")
        self.keyword_db.build_index(all_chunks)
        print(f"   -> BM25 index ready ({len(all_chunks)} documents)")

        print("Hybrid RAG Pipeline ready.")

    def search_runbooks(self, query: str, final_top_k: int = 3) -> list[dict]:
        """
        Runs the full 4-stage pipeline for a given incident query.

        Args:
            query: Free-text incident description from the agent.
            final_top_k: Number of results to return after reranking.

        Returns:
            Top-K chunks sorted by cross-encoder rerank_score (descending).
            Each chunk dict includes: id, text, source, rerank_score.
        """
        # Stage 1: Parallel retrieval from both indexes
        dense_hits = self.dense_db.search(query, top_k=10)
        sparse_hits = self.keyword_db.search(query, top_k=10)

        # Stage 2: RRF fusion — merges and re-ranks by combined score
        fused_results = combine_results_rrf(dense_hits, sparse_hits)

        if not fused_results:
            return []

        # Stage 3: Cross-encoder reranking
        # The model reads (query, chunk) jointly — far more accurate than
        # bi-encoder scoring which scores each side independently
        pairs = [[query, chunk["text"]] for chunk in fused_results]
        rerank_scores = self.reranker.predict(pairs)

        # Inject rerank scores into result dicts
        for i, chunk in enumerate(fused_results):
            chunk["rerank_score"] = float(rerank_scores[i])

        # Stage 4: Final sort by rerank score
        best_results = sorted(
            fused_results,
            key=lambda x: x["rerank_score"],
            reverse=True,
        )
        return best_results[:final_top_k]
