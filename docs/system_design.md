# System Design: AI Incident Copilot

**Author:** Professsor69  
**Status:** Phases 1–9 Implemented

---

## Problem Statement

When a production incident occurs, engineers must manually correlate data from logs, metrics dashboards, deploy history, and internal runbooks — a process that can take 15–60 minutes. The AI Incident Copilot automates this diagnostic workflow using an LLM agent with structured Plan-and-Solve reasoning, deterministic data tools, Hybrid RAG retrieval, and a Critic verification gate.

---

## Component Summary

| Component | Technology | Role |
|-----------|-----------|------|
| **API & UI** | FastAPI + uvicorn + sse-starlette | `/api/v1/diagnose` SSE/JSON, `/health`, industrial SRE console (`GET /`) |
| **Rate Limiter / Cache** | Redis (+ in-memory fallback) | Sliding-window rate limiting (10 req/60s), SHA-256 query cache (5-min TTL) |
| **LLM Orchestrator** | OpenAI-compatible (`openai/gpt-oss-120b` on Groq, `grok-3-mini` on xAI, or `gpt-4o-mini`) | Query rewriting, JSON planning, tool execution, synthesis, critique |
| **Eval Judge** | Configurable via `EVAL_JUDGE_MODEL` | Independent grading of root cause accuracy, grounding, and remediation |
| **Vector DB** | ChromaDB + `all-MiniLM-L6-v2` | Local dense semantic search over 80 header-preserved runbook chunks |
| **Keyword Search** | `rank-bm25` | Sparse exact-match search for error codes (`ERR_CIRCUIT_OPEN`, `429`, `503`) |
| **Fusion** | RRF (`k=60`) | Rank-based merging of dense + sparse candidate lists |
| **Reranker** | `cross-encoder/ms-marco-MiniLM-L-6-v2` | Joint query-chunk scoring of top-15 RRF results → top-K |
| **Relational DB** | SQLite (read-only URI mode) | 3-day telemetry (`182,230` `api_logs`, `21,691` `system_metrics`, 6 incidents) |
| **Knowledge Base** | 20 Markdown runbooks (`RB-001`–`RB-020`) | Structured incident guides (Trigger, Triage, Root Cause, Remediation) |
| **Observability** | Langfuse (+ local telemetry fallback) | Per-request traces, token counts, tool latencies, critic grounding scores |

---

## Data Flow: Incident Diagnosis Request

1. **Ingress & Guardrails** — Client submits `POST /api/v1/diagnose`. `SlidingWindowRateLimiter` validates per-IP quota (`429` on excess).
2. **Cache Check** — `ResponseCache` checks `diag:v1:<sha256(normalized_query)>`; on hit, replays cached SSE frames or returns JSON immediately.
3. **Query Rewriting** — Normalizes vague symptom descriptions while preserving service names, status codes, and timestamps.
4. **Planning** — Generates a 3–5 step structured JSON investigation plan.
5. **Execution** — LLM invokes Pydantic-validated Phase 4 tools (`query_logs`, `get_system_metrics`, `check_deploy_history`, `search_runbooks`) via `execute_tool_async()`.
6. **Synthesis & Critique** — Drafts a Markdown diagnosis grounded strictly in tool evidence; Critic verifies every claim and triggers a targeted reflexion retry if ungrounded.
7. **Observability & Caching** — Logs generation tokens, tool spans, and `critic_grounded` score to Langfuse (or local telemetry), caches the verified response, and streams the final SSE payload.
