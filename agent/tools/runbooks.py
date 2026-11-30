"""
Runbook Search Tool — Phase 4.4

Wraps the Phase 3 `HybridRAGPipeline` (ChromaDB + BM25 + RRF + Cross-Encoder)
behind a lazily-cached process singleton so embedding and reranker weights
load only once per process.
"""

from agent.tools.schemas import SearchRunbooksInput
from rag.pipeline import HybridRAGPipeline

_PIPELINE_INSTANCE: HybridRAGPipeline | None = None


def get_rag_pipeline() -> HybridRAGPipeline:
    """Return the cached HybridRAGPipeline singleton, initializing on first call."""
    global _PIPELINE_INSTANCE
    if _PIPELINE_INSTANCE is None:
        _PIPELINE_INSTANCE = HybridRAGPipeline()
        _PIPELINE_INSTANCE.ensure_ready()
    return _PIPELINE_INSTANCE


def reset_rag_pipeline_cache() -> None:
    """Clear the cached HybridRAGPipeline singleton (primarily for tests)."""
    global _PIPELINE_INSTANCE
    _PIPELINE_INSTANCE = None


def search_runbooks(
    params: SearchRunbooksInput,
    pipeline: HybridRAGPipeline | None = None,
) -> dict:  # type: ignore[type-arg]
    """Search Markdown incident runbooks using the 4-stage Hybrid RAG pipeline."""
    rag = pipeline or get_rag_pipeline()
    hits = rag.search_runbooks(params.query, final_top_k=params.top_k)

    return {
        "query": params.query,
        "result_count": len(hits),
        "results": [
            {
                "id": hit["id"],
                "source": hit["source"],
                "rerank_score": round(float(hit["rerank_score"]), 4),
                "text": hit["text"],
            }
            for hit in hits
        ],
    }
