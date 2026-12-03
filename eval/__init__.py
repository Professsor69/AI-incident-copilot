"""
AI Incident Copilot — Evaluation harness.

Golden dataset, retrieval evaluation, LLM-as-a-Judge, and CLI runner.
"""

from eval.judge import JudgeVerdict, evaluate_fact_coverage, judge_diagnosis
from eval.retrieval_eval import RetrievalEvalReport, evaluate_retrieval, load_golden_dataset

__all__ = [
    "JudgeVerdict",
    "RetrievalEvalReport",
    "evaluate_fact_coverage",
    "evaluate_retrieval",
    "judge_diagnosis",
    "load_golden_dataset",
]
