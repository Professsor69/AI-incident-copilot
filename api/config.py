"""
Application configuration — loaded from environment variables via pydantic-settings.

All secrets and tuneable parameters live here. Never hardcode API keys.
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application-wide settings loaded from .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── API Keys ────────────────────────────────────────────────────────────
    # Single provider: OpenAI for agent LLM, eval judge, and embeddings.
    # Avoids free-tier rate limits and multi-provider config drift.
    openai_api_key: str = ""

    # ── Langfuse Observability ───────────────────────────────────────────────
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = "https://cloud.langfuse.com"

    # ── Storage Paths ────────────────────────────────────────────────────────
    sqlite_db_path: str = "data/incident_db.sqlite"
    chroma_db_path: str = "data/chroma_db"

    # ── Redis ────────────────────────────────────────────────────────────────
    redis_url: str = "redis://localhost:6379"

    # ── App Settings ─────────────────────────────────────────────────────────
    app_env: str = "development"
    app_host: str = "0.0.0.0"
    app_port: int = 8000
    log_level: str = "INFO"

    # ── Model Selection ───────────────────────────────────────────────────────
    # Agent: gpt-4o-mini (fast, cheap, capable for tool calling)
    # Judge: gpt-4o (stronger grader; different model avoids self-grading bias)
    # Embeddings: all-MiniLM-L6-v2 (local, free, no API key needed)
    #   → Switch to "text-embedding-3-small" when OpenAI key is available
    agent_llm_model: str = "gpt-4o-mini"
    eval_judge_model: str = "gpt-4o"
    embedding_model: str = "all-MiniLM-L6-v2"  # local default; override in .env

    # ── Rate Limiting ─────────────────────────────────────────────────────────
    rate_limit_requests: int = 10
    rate_limit_window_seconds: int = 60

    # ── Caching ───────────────────────────────────────────────────────────────
    cache_ttl_seconds: int = 300

    @property
    def is_development(self) -> bool:
        """Return True if running in development mode."""
        return self.app_env.lower() == "development"


# Singleton instance — import this throughout the codebase
settings = Settings()
