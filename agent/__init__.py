"""
AI Incident Copilot — Agent core.

Contains the agentic reasoning loop: Query Rewriter → Planner → Executor → Critic.
"""

from typing import Any

__all__ = [
    "diagnose_incident",
    "run_diagnostic_loop",
    "stream_diagnosis_events",
]


def __getattr__(name: str) -> Any:
    if name in __all__:
        from agent import loop

        return getattr(loop, name)
    raise AttributeError(f"module 'agent' has no attribute {name!r}")
