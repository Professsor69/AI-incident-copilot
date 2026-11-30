"""
AI Incident Copilot — Agent core.

Contains the agentic reasoning loop: Query Rewriter → Planner → Executor → Critic.
"""

from agent.loop import diagnose_incident, run_diagnostic_loop, stream_diagnosis_events

__all__ = [
    "diagnose_incident",
    "run_diagnostic_loop",
    "stream_diagnosis_events",
]
