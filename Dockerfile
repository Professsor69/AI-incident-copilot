# Multi-stage Dockerfile for FastAPI App

# --- Build Stage ---
FROM python:3.12-slim AS builder

WORKDIR /app

# Install system dependencies needed for compiling python dependencies (e.g. greenlet, markupsafe)
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Install Poetry
ENV POETRY_VERSION=2.4.1
RUN curl -sSL https://install.python-poetry.org | python3 -

# Add Poetry to path
ENV PATH="/root/.local/bin:$PATH"

# Copy package list and lock
COPY pyproject.toml poetry.lock* ./

# Configure poetry to install to the virtualenv inside the project folder
RUN poetry config virtualenvs.in-project true && \
    poetry install --only main --no-root --no-interaction --no-ansi

# --- Final Stage ---
FROM python:3.12-slim AS runner

WORKDIR /app

# Install runtime system dependencies if needed (e.g. SQLite CLI)
RUN apt-get update && apt-get install -y --no-install-recommends \
    sqlite3 \
    && rm -rf /var/lib/apt/lists/*

# Copy virtualenv and dependencies from builder stage
COPY --from=builder /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH"

# Copy application source code
COPY api /app/api
COPY agent /app/agent
COPY rag /app/rag
COPY eval /app/eval
COPY scripts /app/scripts
COPY data /app/data

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)"]

# Run uvicorn server
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
