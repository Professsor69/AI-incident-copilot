# Multi-stage Dockerfile optimized for low-memory cloud runtimes (e.g. Render Free 512 MB)

# --- Build Stage ---
FROM python:3.12-slim AS builder

WORKDIR /app

# Install build essentials only if any wheel needs compilation
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY requirements-render.txt ./

RUN python -m venv /app/.venv && \
    /app/.venv/bin/pip install --no-cache-dir --upgrade pip && \
    /app/.venv/bin/pip install --no-cache-dir -r requirements-render.txt

# --- Final Stage ---
FROM python:3.12-slim AS runner

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    sqlite3 \
    && rm -rf /var/lib/apt/lists/*

COPY --from=builder /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    RAG_LIGHTWEIGHT=1

# Copy application source code and runbooks
COPY api /app/api
COPY agent /app/agent
COPY rag /app/rag
COPY eval /app/eval
COPY scripts /app/scripts
COPY data /app/data

# Build fresh SQLite incident database and lightweight ChromaDB runbook index into image
RUN rm -rf /app/data/chroma_db /app/data/incident_db.sqlite && \
    python scripts/seed_db.py && \
    python -m rag.pipeline --index

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request; port = os.environ.get('PORT', '8000'); urllib.request.urlopen(f'http://127.0.0.1:{port}/health', timeout=3)"]

# Bind to platform-injected $PORT (Render sets PORT=10000) or default 8000 locally
CMD ["sh", "-c", "uvicorn api.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
