"""
Unit tests for the Phase 3 Hybrid RAG pipeline.

Exercises chunker, BM25 sparse index, RRF fusion, CrossEncoderReranker,
and HybridRAGPipeline orchestration without requiring network access or
downloading HuggingFace weights in CI.
"""

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from rag.bm25_index import KeywordSearch
from rag.chunker import get_markdown_chunks
from rag.embedder import (
    EMBED_MODEL,
    LIGHTWEIGHT_DIM,
    DenseSearch,
    _lightweight_embed,
    _resolve_local_model,
)
from rag.pipeline import HybridRAGPipeline
from rag.reranker import CrossEncoderReranker, _lexical_joint_score
from rag.rrf import combine_results_rrf


class TestMarkdownChunker:
    """Tests for header-based markdown chunking."""

    def test_chunks_all_runbooks_with_unique_ids(self) -> None:
        chunks = get_markdown_chunks("data/runbooks")
        sources = {c["source"] for c in chunks}
        ids = [c["id"] for c in chunks]

        assert len(sources) == 20
        assert len(chunks) == 80
        assert len(set(ids)) == len(ids)

    def test_each_chunk_preserves_parent_title_and_section(self) -> None:
        chunks = get_markdown_chunks("data/runbooks")
        rb1_chunks = [c for c in chunks if c["source"].startswith("RB-001")]

        assert len(rb1_chunks) == 4
        for chunk in rb1_chunks:
            assert chunk["text"].startswith("# RB-001:")
            assert "\n\n## " in chunk["text"]

    def test_handles_custom_temp_directory(self, tmp_path: Path) -> None:
        (tmp_path / "ignore.txt").write_text("not markdown", encoding="utf-8")
        (tmp_path / "RB-999-test.md").write_text(
            "# RB-999: Sample\n\n## Symptoms\n- Error 500\n\n## Fix\n- Restart\n",
            encoding="utf-8",
        )

        chunks = get_markdown_chunks(str(tmp_path))
        assert len(chunks) == 2
        assert chunks[0]["source"] == "RB-999-test.md"
        assert "## Symptoms" in chunks[0]["text"]
        assert "## Fix" in chunks[1]["text"]


class TestBM25KeywordSearch:
    """Tests for BM25 sparse keyword retrieval."""

    def test_returns_empty_before_index_built(self) -> None:
        index = KeywordSearch()
        assert index.search("503") == []

    def test_matches_exact_error_codes_and_filters_zero_scores(self) -> None:
        chunks = [
            {"id": "1", "text": "Service returns ERR_CIRCUIT_OPEN on catalog", "source": "a.md"},
            {"id": "2", "text": "Normal healthy traffic latency 20ms", "source": "b.md"},
            {"id": "3", "text": "Stripe 429 rate limit exceeded", "source": "c.md"},
        ]
        index = KeywordSearch()
        index.build_index(chunks)

        hits = index.search("ERR_CIRCUIT_OPEN", top_k=5)
        assert [h["id"] for h in hits] == ["1"]

        assert index.search("nonexistent_token_xyz", top_k=5) == []


class TestReciprocalRankFusion:
    """Tests for RRF merging of dense and sparse ranked lists."""

    def test_rewards_overlap_across_both_lists(self) -> None:
        dense = [
            {"id": "A", "text": "chunk A", "source": "a.md"},
            {"id": "B", "text": "chunk B", "source": "b.md"},
        ]
        sparse = [
            {"id": "C", "text": "chunk C", "source": "c.md"},
            {"id": "B", "text": "chunk B", "source": "b.md"},
        ]

        fused = combine_results_rrf(dense, sparse, k=60)
        assert fused[0]["id"] == "B"
        assert {c["id"] for c in fused} == {"A", "B", "C"}

    def test_handles_empty_inputs(self) -> None:
        assert combine_results_rrf([], []) == []


class TestCrossEncoderReranker:
    """Tests for CrossEncoderReranker without loading real model weights."""

    def test_rerank_sorts_slices_pool_and_avoids_mutation(self) -> None:
        fake_model = MagicMock()
        fake_model.predict.return_value = [0.1, 0.9, 0.4]

        reranker = CrossEncoderReranker()
        reranker._model = fake_model

        candidates = [
            {"id": "1", "text": "low", "source": "1.md"},
            {"id": "2", "text": "best", "source": "2.md"},
            {"id": "3", "text": "mid", "source": "3.md"},
            {"id": "4", "text": "excluded_by_pool", "source": "4.md"},
        ]

        top = reranker.rerank("query", candidates, top_k=2, max_candidates=3)

        assert [c["id"] for c in top] == ["2", "3"]
        assert top[0]["rerank_score"] == 0.9
        assert "rerank_score" not in candidates[0]
        fake_model.predict.assert_called_once_with(
            [["query", "low"], ["query", "best"], ["query", "mid"]]
        )


class TestHybridRAGPipelineOrchestration:
    """Tests pipeline wiring and persisted-index hydration."""

    def test_hydrates_bm25_from_persisted_dense_index(self) -> None:
        persisted_chunks = [
            {"id": "rb1", "text": "503 DB pool exhausted", "source": "RB-001.md"},
            {"id": "rb2", "text": "429 Stripe rate limit", "source": "RB-002.md"},
        ]
        fake_dense = MagicMock()
        fake_dense.count.return_value = 2
        fake_dense.get_all_chunks.return_value = persisted_chunks
        fake_dense.search.return_value = [persisted_chunks[0]]

        fake_reranker = MagicMock()
        fake_reranker.rerank.return_value = [{**persisted_chunks[0], "rerank_score": 5.0}]

        pipeline = HybridRAGPipeline(
            dense_db=fake_dense,
            keyword_db=KeywordSearch(),
            reranker=fake_reranker,
        )

        results = pipeline.search_runbooks("503 pool exhausted", final_top_k=1)

        assert len(results) == 1
        assert results[0]["source"] == "RB-001.md"
        fake_dense.reset_collection.assert_not_called()
        fake_dense.get_all_chunks.assert_called_once()

    def test_empty_query_returns_empty_list(self) -> None:
        fake_dense = MagicMock()
        pipeline = HybridRAGPipeline(
            dense_db=fake_dense,
            keyword_db=KeywordSearch(),
            reranker=MagicMock(),
        )
        assert pipeline.search_runbooks("   ") == []


class TestEmbeddingModelResolution:
    """Tests local embedding model resolution against legacy OpenAI .env defaults."""

    def test_ignores_openai_text_embedding_names(self) -> None:
        assert _resolve_local_model("text-embedding-3-small") == EMBED_MODEL
        assert _resolve_local_model("BAAI/bge-small-en-v1.5") == "BAAI/bge-small-en-v1.5"


class TestLightweightRAGMode:
    """Tests zero-PyTorch lightweight embeddings and lexical reranker fallback."""

    def test_lightweight_embed_produces_normalized_384_dim_vector(self) -> None:
        v1 = _lightweight_embed("PostgreSQL connection pool exhausted 503")
        v2 = _lightweight_embed("PostgreSQL connection pool exhausted 503")
        v_other = _lightweight_embed("TLS certificate expiration nginx handshake")

        assert len(v1) == LIGHTWEIGHT_DIM
        assert v1 == v2
        norm_sq = sum(x * x for x in v1)
        assert abs(norm_sq - 1.0) < 1e-6

        sim_same = sum(a * b for a, b in zip(v1, v2, strict=True))
        sim_diff = sum(a * b for a, b in zip(v1, v_other, strict=True))
        assert sim_same > sim_diff

    def test_dense_search_uses_lightweight_embeddings_when_enabled(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.setenv("RAG_LIGHTWEIGHT", "1")
        dense = DenseSearch(db_folder=str(tmp_path / "chroma"))
        assert dense._lightweight is True

        vectors = dense._encode_texts(["db pool exhausted", "redis cache stampede"])
        assert len(vectors) == 2
        assert len(vectors[0]) == LIGHTWEIGHT_DIM
        assert dense._model is None

        dense.add_chunks(
            [
                {"id": "c1", "text": "db pool exhausted 503", "source": "RB-001.md"},
                {"id": "c2", "text": "redis cache stampede lock", "source": "RB-003.md"},
            ]
        )
        hits = dense.search("db pool exhausted", top_k=1)
        assert len(hits) == 1
        assert hits[0]["id"] == "c1"

    def test_reranker_uses_lexical_fallback_when_lightweight(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("RAG_LIGHTWEIGHT", "1")
        reranker = CrossEncoderReranker()
        assert reranker._lightweight is True
        assert reranker.load() is None

        candidates = [
            {
                "id": "c1",
                "text": "Unrelated celery worker heartbeat timeout",
                "source": "RB-999.md",
            },
            {
                "id": "c2",
                "text": "503 DB connection pool exhausted\nCheck max_connections and pg_stat_activity.",
                "source": "RB-001.md",
            },
        ]
        reranked = reranker.rerank("503 DB connection pool exhausted", candidates, top_k=2)

        assert len(reranked) == 2
        assert reranked[0]["id"] == "c2"
        assert reranked[0]["rerank_score"] > reranked[1]["rerank_score"]
        assert _lexical_joint_score("503 pool", candidates[1]["text"], 1) > 0.0
