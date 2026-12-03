"""
Evaluation Harness Runner — Phase 6.3

Runs retrieval evaluation (Hit@1, Hit@3, MRR) and/or end-to-end agent
diagnosis + LLM-as-a-Judge grading against `eval/golden_dataset.json`.

Usage:
    poetry run run-evals --mode retrieval --fail-threshold 0.85
    poetry run python eval/run_evals.py --mode retrieval --fail-threshold 0.85
"""

import argparse
import asyncio
import json
import os
import sys
from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING, Any

from rich.console import Console
from rich.table import Table

if TYPE_CHECKING:
    from eval.judge import JudgeVerdict
    from eval.retrieval_eval import RetrievalEvalReport

console = Console()


def _ensure_project_root() -> None:
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if root not in sys.path:
        sys.path.insert(0, root)


async def evaluate_end_to_end(
    dataset: list[dict[str, Any]],
    limit: int | None = None,
) -> tuple[list["JudgeVerdict"], float]:
    """Run the full agent loop and LLM-as-a-Judge over live telemetry cases."""
    from agent.loop import diagnose_incident
    from eval.judge import judge_diagnosis

    live_cases = [c for c in dataset if c.get("has_live_telemetry", True)]
    if limit is not None:
        live_cases = live_cases[:limit]

    verdicts: list[JudgeVerdict] = []
    for case in live_cases:
        console.print(f"[cyan]Running E2E case {case['id']}:[/cyan] {case['query']}")
        result = await diagnose_incident(case["query"])
        verdict = await judge_diagnosis(
            case=case,
            diagnosis=result["diagnosis"],
            evidence=result["evidence"],
        )
        verdicts.append(verdict)

    avg_score = (
        round(sum(v.overall_score for v in verdicts) / len(verdicts), 4) if verdicts else 0.0
    )
    return verdicts, avg_score


def _render_retrieval_table(report: "RetrievalEvalReport") -> None:
    table = Table(title="Hybrid RAG Retrieval Evaluation")
    table.add_column("Case", style="cyan")
    table.add_column("Expected Runbook")
    table.add_column("Top Result")
    table.add_column("Rank", justify="right")
    table.add_column("Hit@1", justify="center")
    table.add_column("Hit@3", justify="center")

    for c in report.cases:
        top = c.top_sources[0] if c.top_sources else "none"
        table.add_row(
            c.case_id,
            c.expected_runbook,
            top,
            str(c.rank) if c.rank is not None else "-",
            "PASS" if c.hit_at_1 else "MISS",
            "PASS" if c.hit_at_3 else "MISS",
        )

    console.print(table)
    console.print(
        f"[bold]Retrieval Summary:[/bold] cases={report.total_cases} | "
        f"Hit@1={report.hit_at_1:.2%} | Hit@3={report.hit_at_3:.2%} | MRR={report.mrr:.4f}"
    )


def _render_e2e_table(verdicts: list["JudgeVerdict"], avg_score: float) -> None:
    table = Table(title="End-to-End LLM-as-a-Judge Evaluation")
    table.add_column("Case", style="cyan")
    table.add_column("Root Cause", justify="right")
    table.add_column("Grounding", justify="right")
    table.add_column("Remediation", justify="right")
    table.add_column("Facts", justify="right")
    table.add_column("Overall", justify="right")
    table.add_column("Pass", justify="center")

    for v in verdicts:
        table.add_row(
            v.case_id,
            f"{v.root_cause_accuracy:.2f}",
            f"{v.grounding_score:.2f}",
            f"{v.remediation_relevance:.2f}",
            f"{v.fact_coverage:.2f}",
            f"{v.overall_score:.2f}",
            "PASS" if v.passed else "FAIL",
        )

    console.print(table)
    pass_rate = sum(v.passed for v in verdicts) / len(verdicts) if verdicts else 0.0
    console.print(
        f"[bold]E2E Summary:[/bold] cases={len(verdicts)} | "
        f"Avg Score={avg_score:.2%} | Pass Rate={pass_rate:.2%}"
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="AI Incident Copilot evaluation harness (Retrieval + LLM-as-a-Judge)."
    )
    parser.add_argument(
        "--mode",
        default="auto",
        choices=["auto", "retrieval", "e2e", "all"],
        help="Evaluation mode (auto runs 'all' when LLM key is set, else 'retrieval').",
    )
    parser.add_argument(
        "--dataset-path",
        default="eval/golden_dataset.json",
        help="Path to golden dataset JSON.",
    )
    parser.add_argument(
        "--fail-threshold",
        type=float,
        default=0.85,
        help="Minimum passing score (0.0-1.0).",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Optional maximum number of cases to run.",
    )
    parser.add_argument(
        "--output",
        type=str,
        default=None,
        help="Optional JSON path to save detailed evaluation results.",
    )
    return parser


def run_cli(argv: list[str] | None = None) -> int:
    """Execute evaluation suite and return exit code (0=pass, 1=below threshold)."""
    _ensure_project_root()

    from api.config import settings
    from eval.retrieval_eval import evaluate_retrieval, load_golden_dataset

    args = _build_parser().parse_args(argv)
    if not (0.0 <= args.fail_threshold <= 1.0):
        console.print("[red]--fail-threshold must be between 0.0 and 1.0[/red]")
        return 2

    dataset = load_golden_dataset(args.dataset_path)

    api_key, _, _ = settings.resolve_llm_credentials()
    resolved_mode = args.mode
    if resolved_mode == "auto":
        resolved_mode = "all" if api_key else "retrieval"

    summary: dict[str, Any] = {"mode": resolved_mode, "fail_threshold": args.fail_threshold}
    failed = False

    if resolved_mode in {"retrieval", "all"}:
        retrieval_subset = dataset[: args.limit] if args.limit else dataset
        retrieval_report = evaluate_retrieval(dataset=retrieval_subset)
        _render_retrieval_table(retrieval_report)
        summary["retrieval"] = asdict(retrieval_report)
        if retrieval_report.hit_at_3 < args.fail_threshold:
            failed = True

    if resolved_mode in {"e2e", "all"}:
        verdicts, avg_score = asyncio.run(evaluate_end_to_end(dataset=dataset, limit=args.limit))
        _render_e2e_table(verdicts, avg_score)
        summary["e2e"] = {
            "avg_score": avg_score,
            "verdicts": [asdict(v) for v in verdicts],
        }
        if avg_score < args.fail_threshold:
            failed = True

    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        console.print(f"[dim]Saved evaluation report to {out_path}[/dim]")

    if failed:
        console.print(
            f"[red]Evaluation FAILED: score fell below threshold {args.fail_threshold:.2%}[/red]"
        )
        return 1

    console.print(f"[green]Evaluation PASSED (>= {args.fail_threshold:.2%})[/green]")
    return 0


def app() -> None:
    """Poetry script entrypoint (`run-evals`)."""
    raise SystemExit(run_cli())


if __name__ == "__main__":
    app()
