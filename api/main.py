"""
FastAPI application entry point.

Wires together the health endpoint, modern interactive prototype UI,
/api/v1/diagnose SSE route, and background RAG index pre-warming.
"""

import asyncio
import logging
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse

from agent.observability import is_langfuse_configured
from api.config import settings
from api.routes.diagnose import router as diagnose_router

logger = logging.getLogger(__name__)
STATIC_INDEX_PATH = Path(__file__).resolve().parent / "static" / "index.html"


def _prewarm_rag() -> None:
    try:
        from agent.tools.runbooks import get_rag_pipeline

        get_rag_pipeline()
    except Exception as exc:
        logger.warning("RAG pre-warm skipped: %s", exc)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Pre-warm local RAG embeddings/reranker in the background during server boot."""
    if "pytest" not in sys.modules:
        asyncio.create_task(asyncio.to_thread(_prewarm_rag))
    yield


app = FastAPI(
    title="AI Incident Copilot",
    description=(
        "Production-grade AI agent for autonomous incident diagnosis "
        "using Hybrid RAG and structured agentic reasoning."
    ),
    version="0.1.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

# CORS — restrict in production
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if settings.is_development else [],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(diagnose_router, prefix="/api/v1")


@app.get("/", response_class=HTMLResponse, tags=["ui"])
async def prototype_ui() -> HTMLResponse:
    """Serve the interactive Incident Copilot console UI."""
    return HTMLResponse(content=STATIC_INDEX_PATH.read_text(encoding="utf-8"))


@app.get("/health", tags=["health"])
async def health_check() -> dict[str, str | bool]:
    """Liveness and runtime configuration check endpoint."""
    _, _, model = settings.resolve_llm_credentials()
    return {
        "status": "ok",
        "env": settings.app_env,
        "model": model,
        "langfuse_enabled": is_langfuse_configured(),
    }
