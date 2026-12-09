# AI Incident Copilot

> An autonomous SRE incident diagnosis agent powered by Hybrid RAG (ChromaDB + BM25 + RRF + Cross-Encoder), structured Plan-and-Solve reasoning with Critic verification, LLM-as-a-Judge evaluation, Redis caching/rate limiting, and Langfuse observability.

[![CI](https://github.com/Professsor69/AI-incident-copilot/actions/workflows/ci.yml/badge.svg)](https://github.com/Professsor69/AI-incident-copilot/actions/workflows/ci.yml)
[![Python 3.12+](https://img.shields.io/badge/python-3.12+-blue.svg)](https://www.python.org/downloads/)
[![Poetry](https://img.shields.io/badge/dependency%20manager-poetry-blue)](https://python-poetry.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

---

## Architecture Overview

```
User Query (Console UI / POST /api/v1/diagnose)
  -> Sliding-Window Rate Limiter + Response Cache (Redis / in-memory fallback)
  -> Query Rewriter (Groq / xAI Grok / OpenAI-compatible)
  -> Multi-Step Planner (JSON plan array)
  -> Execution Loop
      ├── query_logs()           -> SQLite (api_logs table, 182k+ rows)
      ├── get_system_metrics()   -> SQLite (system_metrics table, 21k+ rows)
      ├── check_deploy_history() -> Mock GitHub Deploy API (mock_deploys.json)
      └── search_runbooks()      -> Hybrid RAG Pipeline (20 Runbooks / 80 Chunks)
              ├── ChromaDB (Dense: sentence-transformers/all-MiniLM-L6-v2)
              ├── BM25 (Sparse: rank-bm25)
              ├── Reciprocal Rank Fusion (RRF, k=60)
              └── Cross-Encoder Reranker (cross-encoder/ms-marco-MiniLM-L-6-v2)
  -> Reflexion / Critic Node (evidence-grounding check)
  -> Streaming SSE Response (FastAPI) + Industrial SRE Console UI
  -> Langfuse Observability (generations, tool spans, critic scores)
```

---

## Quick Start

```bash
# Clone the repo
git clone https://github.com/Professsor69/AI-incident-copilot.git
cd AI-incident-copilot

# Install dependencies
poetry install

# Set up environment variables (add GROQ_API_KEY, XAI_API_KEY, or OPENAI_API_KEY)
cp .env.example .env

# Seed the deterministic SQLite telemetry database (3 days, 5 services, 6 incidents)
poetry run python scripts/seed_db.py

# Index the 20 runbooks into ChromaDB
poetry run python -m rag.pipeline --index

# Start the API + Interactive Console UI (http://localhost:8000)
poetry run uvicorn api.main:app --reload

# Or run a single diagnosis from the CLI
poetry run python -m agent.loop "Checkout is returning 503 errors around 2026-10-14 14:00"

# Or spin up the full stack (API + Redis) with Docker Compose
docker compose up --build
```

> **Render / 512 MB Cloud Deploy:** The `Dockerfile` and [`render.yaml`](render.yaml) default to `RAG_LIGHTWEIGHT=1` (installing `requirements-render.txt` without PyTorch) so the service boots in seconds under 512 MB RAM while keeping 100% Hit@1/Hit@3 retrieval across the runbooks. Set `GROQ_API_KEY` in your Render dashboard environment variables.

---

## Project Structure

```
ai-incident-copilot/
├── api/                 # FastAPI app, /api/v1/diagnose SSE, console UI, Redis middleware
│   ├── middleware/      # ResponseCache + SlidingWindowRateLimiter
│   ├── routes/          # /api/v1/diagnose (SSE + JSON)
│   └── static/          # Industrial SRE Console UI (GET /)
├── agent/               # Rewriter -> Planner -> Executor -> Critic + Langfuse tracer
│   └── tools/           # Pydantic-validated tools (logs, metrics, deploys, runbooks)
├── rag/                 # Hybrid RAG (Chunker + ChromaDB + BM25 + RRF + CrossEncoder)
├── data/                # 20 Markdown runbooks (RB-001..RB-020), SQLite schema, mock deploys
├── eval/                # 12-case golden dataset, retrieval eval, LLM-as-Judge, run_evals.py
├── scripts/             # seed_db.py + test_rag.py
├── tests/               # 60+ unit & integration tests (pytest)
├── docs/                # System design document
├── .github/workflows/   # CI: Ruff lint/format + mypy + pytest + 85% retrieval gate
├── Dockerfile
└── docker-compose.yml
```

---

## Measured Benchmark Results

Evaluated against `eval/golden_dataset.json` (12 golden cases across all 20 runbooks):

| Metric | Measured Result |
|--------|-----------------|
| **Retrieval Hit@1** | **100.00%** (12/12) |
| **Retrieval Hit@3** | **100.00%** (12/12) |
| **Mean Reciprocal Rank (MRR)** | **1.0000** |

Run locally anytime:

```bash
poetry run python eval/run_evals.py --mode retrieval --fail-threshold 0.85
# Or full end-to-end agent + LLM-as-a-Judge grading (requires API key in .env):
poetry run python eval/run_evals.py --mode e2e --limit 3 --fail-threshold 0.80
```

---

## Tech Stack

| Layer | Technology |
|-------|-----------|
| API & Streaming | FastAPI + uvicorn + sse-starlette |
| LLM (Agent & Judge) | OpenAI-compatible SDK (`openai/gpt-oss-120b` on Groq, `grok-3-mini` on xAI, or `gpt-4o-mini`) |
| Embeddings | Local `sentence-transformers/all-MiniLM-L6-v2` |
| Vector DB | ChromaDB (`PersistentClient`) |
| Keyword Search | `rank-bm25` (`BM25Okapi`) |
| Reranker | `cross-encoder/ms-marco-MiniLM-L-6-v2` |
| Relational DB | SQLite (read-only tool queries) |
| Cache & Rate Limiter | Redis (with graceful in-memory fallback) |
| Observability | Langfuse (traces, generations, spans, critic scores) |
| Quality Tooling | Poetry, Ruff, mypy, pytest, GitHub Actions |

---

## License

MIT
