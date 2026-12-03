"""
Retrieval Evaluation — Phase 6.1

Measures Hybrid RAG retrieval quality across the golden dataset using:
  - Hit@1: Fraction of cases where the expected runbook ranks #1
  - Hit@3: Fraction of cases where the expected runbook appears in Top-3
  - MRR:   Mean Reciprocal Rank across all golden cases
"""

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from rag.pipeline import HybridRAGPipeline

DEFAULT_DATASET_PATH = "eval/golden_dataset.json"


@dataclass
class RetrievalCaseResult:
    """Retrieval evaluation result for a single golden case."""

    case_id: str
    query: str
    expected_runbook: str
    top_sources: list[str]
    rank: int | None
    hit_at_1: bool
    hit_at_3: bool
    reciprocal_rank: float


@dataclass
class RetrievalEvalReport:
    """Aggregate retrieval metrics over the golden dataset."""

    total_cases: int
    hit_at_1: float
    hit_at_3: float
    mrr: float
    cases: list[RetrievalCaseResult] = field(default_factory=list)


def load_golden_dataset(dataset_path: str = DEFAULT_DATASET_PATH) -> list[dict[str, Any]]:
    """Load golden incident evaluation cases from JSON."""
    path = Path(dataset_path)
    if not path.exists():
        raise FileNotFoundError(f"Golden dataset not found at '{path}'.")
    with path.open(encoding="utf-8") as f:
        data: list[dict[str, Any]] = json.load(f)
    return data


def evaluate_retrieval(
    dataset: list[dict[str, Any]] | None = None,
    pipeline: "HybridRAGPipeline | None" = None,
    top_k: int = 3,
) -> RetrievalEvalReport:
    """Run Hybrid RAG retrieval over every golden case and compute Hit@1, Hit@3, and MRR."""
    cases = dataset if dataset is not None else load_golden_dataset()
    if pipeline is None:
        from rag.pipeline import HybridRAGPipeline

        rag = HybridRAGPipeline()
    else:
        rag = pipeline
    rag.ensure_ready()

    results: list[RetrievalCaseResult] = []
    for case in cases:
        query = case.get("rag_query") or case["query"]
        expected = case["expected_runbook"]
        hits = rag.search_runbooks(query, final_top_k=top_k)
        sources = [hit["source"] for hit in hits]

        rank: int | None = None
        for idx, src in enumerate(sources, start=1):
            if src == expected or expected in src:
                rank = idx
                break

        rr = (1.0 / rank) if rank is not None else 0.0
        results.append(
            RetrievalCaseResult(
                case_id=case["id"],
                query=query,
                expected_runbook=expected,
                top_sources=sources,
                rank=rank,
                hit_at_1=(rank == 1),
                hit_at_3=(rank is not None and rank <= 3),
                reciprocal_rank=rr,
            )
        )

    total = len(results)
    if total == 0:
        return RetrievalEvalReport(total_cases=0, hit_at_1=0.0, hit_at_3=0.0, mrr=0.0, cases=[])

    return RetrievalEvalReport(
        total_cases=total,
        hit_at_1=round(sum(r.hit_at_1 for r in results) / total, 4),
        hit_at_3=round(sum(r.hit_at_3 for r in results) / total, 4),
        mrr=round(sum(r.reciprocal_rank for r in results) / total, 4),
        cases=results,
    )
