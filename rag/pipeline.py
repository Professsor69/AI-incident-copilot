"""
Hybrid RAG Pipeline — Phase 3.5

Master orchestrator that runs the full 4-stage retrieval pipeline:
  1. Dense search   — ChromaDB + local SentenceTransformer embeddings (semantic meaning)
  2. Sparse search  — BM25 (exact keyword match)
  3. RRF fusion     — mathematically merges the two ranked lists
  4. Cross-encoder reranking — scores query-chunk pairs jointly (not independently)
     to guarantee the correct runbook lands in Top-K.

CLI usage:
    poetry run python -m rag.pipeline --index
    poetry run python -m rag.pipeline --query "503 errors and connection pool exhaustion"
"""

import argparse
import os
import sys

from rag.bm25_index import KeywordSearch
from rag.chunker import get_markdown_chunks
from rag.embedder import DenseSearch
from rag.reranker import CrossEncoderReranker
from rag.rrf import combine_results_rrf


class HybridRAGPipeline:
    """
    End-to-end Hybrid RAG pipeline:
    Dense + Sparse → RRF → Cross-Encoder Reranker → Top-K results.
    """

    def __init__(
        self,
        db_folder: str | None = None,
        runbooks_folder: str = "data/runbooks",
        dense_db: DenseSearch | None = None,
        keyword_db: KeywordSearch | None = None,
        reranker: CrossEncoderReranker | None = None,
    ) -> None:
        self.runbooks_folder = runbooks_folder
        self.dense_db = dense_db or DenseSearch(db_folder=db_folder)
        self.keyword_db = keyword_db or KeywordSearch()
        self.reranker = reranker or CrossEncoderReranker()

    def build_all_indexes(self) -> None:
        """
        Loads all runbooks, rebuilds both ChromaDB and BM25 indexes,
        and preloads the cross-encoder reranker.
        """
        print("1. Slicing markdown runbooks...")
        all_chunks = get_markdown_chunks(self.runbooks_folder)
        print(
            f"   -> {len(all_chunks)} chunks from {len({c['source'] for c in all_chunks})} runbooks"
        )

        print("2. Building dense vector index (SentenceTransformers + ChromaDB)...")
        self.dense_db.reset_collection()
        self.dense_db.add_chunks(all_chunks)
        print(f"   -> {len(all_chunks)} vectors indexed")

        print("3. Building sparse keyword index (BM25)...")
        self.keyword_db.build_index(all_chunks)
        print(f"   -> BM25 index ready ({len(all_chunks)} documents)")

        self.reranker.load()
        print("Hybrid RAG Pipeline ready.")

    def ensure_ready(self) -> None:
        """
        Ensures both dense and sparse indexes are populated without unnecessarily
        re-embedding if ChromaDB already holds persisted vectors.
        """
        if self.dense_db.count() == 0:
            self.build_all_indexes()
            return

        if not self.keyword_db.bm25:
            stored_chunks = self.dense_db.get_all_chunks()
            if stored_chunks:
                self.keyword_db.build_index(stored_chunks)
            else:
                self.keyword_db.build_index(get_markdown_chunks(self.runbooks_folder))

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
        if not query.strip() or final_top_k <= 0:
            return []

        self.ensure_ready()

        # Stage 1: Parallel retrieval from both indexes
        dense_hits = self.dense_db.search(query, top_k=10)
        sparse_hits = self.keyword_db.search(query, top_k=10)

        # Stage 2: RRF fusion — merges and re-ranks by combined score
        fused_results = combine_results_rrf(dense_hits, sparse_hits)
        if not fused_results:
            return []

        # Stage 3 & 4: Cross-encoder reranking of Top-15 RRF candidates -> Top-K
        return self.reranker.rerank(query, fused_results, top_k=final_top_k, max_candidates=15)


def main() -> None:
    """CLI entrypoint for indexing runbooks and running ad-hoc search queries."""
    parser = argparse.ArgumentParser(description="Hybrid RAG Pipeline CLI")
    parser.add_argument(
        "--index",
        action="store_true",
        help="Rebuild ChromaDB and BM25 indexes from data/runbooks.",
    )
    parser.add_argument(
        "--query",
        type=str,
        default=None,
        help="Run a retrieval query against the Hybrid RAG pipeline.",
    )
    parser.add_argument(
        "--top-k",
        type=int,
        default=3,
        help="Number of top chunks to return (default: 3).",
    )
    args = parser.parse_args()

    if not args.index and not args.query:
        parser.print_help()
        sys.exit(0)

    pipeline = HybridRAGPipeline()
    if args.index:
        pipeline.build_all_indexes()

    if args.query:
        hits = pipeline.search_runbooks(args.query, final_top_k=args.top_k)
        for idx, hit in enumerate(hits, start=1):
            print(f"\n[{idx}] {hit['source']} (score: {hit['rerank_score']:+.3f})")
            print(hit["text"])


if __name__ == "__main__":
    # Support direct `python rag/pipeline.py` execution as well as `python -m rag.pipeline`
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if project_root not in sys.path:
        sys.path.insert(0, project_root)
    main()
