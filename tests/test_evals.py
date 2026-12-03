"""
Unit tests for Phase 6 Evaluation Harness.

Covers golden dataset integrity, retrieval metrics (Hit@1, Hit@3, MRR),
LLM-as-a-Judge parsing/fallback, and the CLI threshold gate.
"""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from eval.judge import evaluate_fact_coverage, judge_diagnosis
from eval.retrieval_eval import (
    RetrievalCaseResult,
    RetrievalEvalReport,
    evaluate_retrieval,
    load_golden_dataset,
)
from eval.run_evals import run_cli


class TestGoldenDataset:
    """Validates eval/golden_dataset.json integrity against data/runbooks."""

    def test_dataset_has_at_least_10_valid_cases(self) -> None:
        dataset = load_golden_dataset()
        assert len(dataset) >= 10

        runbooks = {p.name for p in Path("data/runbooks").glob("*.md")}
        for case in dataset:
            assert case["expected_runbook"] in runbooks
            assert case["query"]
            assert case["expected_root_cause"]


class TestRetrievalEvaluation:
    """Tests Hit@1, Hit@3, and MRR computation."""

    def test_computes_hit_at_1_hit_at_3_and_mrr(self) -> None:
        dataset = [
            {"id": "1", "query": "q1", "expected_runbook": "RB-001.md"},
            {"id": "2", "query": "q2", "expected_runbook": "RB-002.md"},
            {"id": "3", "query": "q3", "expected_runbook": "RB-003.md"},
        ]
        fake_pipeline = MagicMock()
        fake_pipeline.search_runbooks.side_effect = [
            [{"source": "RB-001.md"}, {"source": "RB-009.md"}],  # rank 1
            [{"source": "RB-009.md"}, {"source": "RB-002.md"}],  # rank 2
            [{"source": "RB-009.md"}, {"source": "RB-010.md"}],  # miss
        ]

        report = evaluate_retrieval(dataset=dataset, pipeline=fake_pipeline, top_k=3)
        assert report.total_cases == 3
        assert report.hit_at_1 == round(1 / 3, 4)
        assert report.hit_at_3 == round(2 / 3, 4)
        assert report.mrr == round((1.0 + 0.5 + 0.0) / 3, 4)


class TestLLMJudge:
    """Tests LLM-as-a-Judge grading and deterministic fact coverage."""

    def test_fact_coverage_scoring(self) -> None:
        case = {"required_facts": ["503", "dep-8f7a9c", "pool"]}
        assert evaluate_fact_coverage("503 error due to dep-8f7a9c pool exhaustion", case) == 1.0
        assert evaluate_fact_coverage("503 error only", case) == round(1 / 3, 4)

    async def test_judge_diagnosis_parses_structured_json(self) -> None:
        fake_client = MagicMock()
        fake_client.chat.completions.create = AsyncMock(
            return_value=SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(
                            content=(
                                '{"root_cause_accuracy": 0.95, "grounding_score": 1.0, '
                                '"remediation_relevance": 0.9, "overall_score": 0.95, '
                                '"passed": true, "reasoning": "Accurate and grounded."}'
                            )
                        )
                    )
                ]
            )
        )

        verdict = await judge_diagnosis(
            case={
                "id": "INC-001",
                "query": "Checkout 503",
                "expected_runbook": "RB-001.md",
                "required_facts": ["503", "dep-8f7a9c"],
            },
            diagnosis="Checkout 503 caused by dep-8f7a9c.",
            evidence=[{"tool_name": "query_logs", "success": True}],
            client=fake_client,
            model="test-judge",
        )
        assert verdict.passed is True
        assert verdict.overall_score == 0.95
        assert verdict.fact_coverage == 1.0

    async def test_judge_diagnosis_falls_back_on_invalid_json(self) -> None:
        fake_client = MagicMock()
        fake_client.chat.completions.create = AsyncMock(
            return_value=SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="not json"))]
            )
        )

        verdict = await judge_diagnosis(
            case={"id": "INC-001", "query": "q", "required_facts": ["503"]},
            diagnosis="503 occurred",
            evidence=[],
            client=fake_client,
            model="test-judge",
        )
        assert verdict.passed is True
        assert verdict.overall_score == 1.0


class TestRunEvalsCLI:
    """Tests the CLI threshold gate and report output."""

    def test_cli_passes_and_writes_report(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        mock_report = RetrievalEvalReport(
            total_cases=1,
            hit_at_1=1.0,
            hit_at_3=1.0,
            mrr=1.0,
            cases=[
                RetrievalCaseResult(
                    case_id="INC-001",
                    query="q",
                    expected_runbook="RB-001.md",
                    top_sources=["RB-001.md"],
                    rank=1,
                    hit_at_1=True,
                    hit_at_3=True,
                    reciprocal_rank=1.0,
                )
            ],
        )
        monkeypatch.setattr(
            "eval.retrieval_eval.evaluate_retrieval",
            lambda **_kwargs: mock_report,
        )

        out_file = tmp_path / "report.json"
        exit_code = run_cli(
            ["--mode", "retrieval", "--fail-threshold", "0.85", "--output", str(out_file)]
        )
        assert exit_code == 0
        assert out_file.exists()

    def test_cli_fails_when_below_threshold(self, monkeypatch: pytest.MonkeyPatch) -> None:
        mock_report = RetrievalEvalReport(
            total_cases=1,
            hit_at_1=0.0,
            hit_at_3=0.0,
            mrr=0.0,
            cases=[],
        )
        monkeypatch.setattr(
            "eval.retrieval_eval.evaluate_retrieval",
            lambda **_kwargs: mock_report,
        )

        exit_code = run_cli(["--mode", "retrieval", "--fail-threshold", "0.85"])
        assert exit_code == 1
