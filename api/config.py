"""
Application configuration — loaded from environment variables via pydantic-settings.

Supports any OpenAI-compatible provider (Groq free tier, xAI Grok, OpenAI, etc.).
All secrets and tuneable parameters live here. Never hardcode API keys.
"""

from pydantic_settings import BaseSettings, SettingsConfigDict

GROQ_BASE_URL = "https://api.groq.com/openai/v1"
XAI_BASE_URL = "https://api.x.ai/v1"
DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"
DEFAULT_XAI_MODEL = "grok-3-mini"
DEFAULT_OPENAI_MODEL = "gpt-4o-mini"


def _is_placeholder(value: str) -> bool:
    cleaned = value.strip()
    return not cleaned or cleaned.startswith("your_")


class Settings(BaseSettings):
    """Application-wide settings loaded from .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── LLM Provider Keys (OpenAI-compatible) ────────────────────────────────
    # Set whichever key you have: GROQ_API_KEY (free tier), XAI_API_KEY,
    # LLM_API_KEY, or OPENAI_API_KEY. Base URL is auto-detected from the key.
    llm_api_key: str = ""
    groq_api_key: str = ""
    xai_api_key: str = ""
    openai_api_key: str = ""
    llm_base_url: str = ""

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
    agent_llm_model: str = DEFAULT_GROQ_MODEL
    eval_judge_model: str = DEFAULT_GROQ_MODEL
    embedding_model: str = "all-MiniLM-L6-v2"  # local default

    # ── Rate Limiting ─────────────────────────────────────────────────────────
    rate_limit_requests: int = 10
    rate_limit_window_seconds: int = 60

    # ── Caching ───────────────────────────────────────────────────────────────
    cache_ttl_seconds: int = 300

    @property
    def is_development(self) -> bool:
        """Return True if running in development mode."""
        return self.app_env.lower() == "development"

    def resolve_llm_credentials(self) -> tuple[str, str | None, str]:
        """Resolve (api_key, base_url, model) for Groq, xAI Grok, or OpenAI."""
        api_key = next(
            (
                candidate.strip()
                for candidate in (
                    self.llm_api_key,
                    self.groq_api_key,
                    self.xai_api_key,
                    self.openai_api_key,
                )
                if not _is_placeholder(candidate)
            ),
            "",
        )

        explicit_base = self.llm_base_url.strip() or None
        configured_model = self.agent_llm_model.strip()

        if explicit_base:
            base_url: str | None = explicit_base
        elif api_key.startswith("gsk_") or (not api_key and not _is_placeholder(self.groq_api_key)):
            base_url = GROQ_BASE_URL
        elif api_key.startswith("xai-") or (not api_key and not _is_placeholder(self.xai_api_key)):
            base_url = XAI_BASE_URL
        elif not _is_placeholder(self.groq_api_key) and api_key == self.groq_api_key.strip():
            base_url = GROQ_BASE_URL
        elif not _is_placeholder(self.xai_api_key) and api_key == self.xai_api_key.strip():
            base_url = XAI_BASE_URL
        else:
            base_url = None

        # Auto-align default model when user switches keys without changing model name
        model = configured_model
        if base_url == GROQ_BASE_URL and (
            not model or model.startswith(("gpt-", "grok-", "llama-3.3"))
        ):
            model = DEFAULT_GROQ_MODEL
        elif base_url == XAI_BASE_URL and (
            not model or model.startswith(("gpt-", "llama-", "openai/"))
        ):
            model = DEFAULT_XAI_MODEL
        elif base_url is None and (
            not model or model.startswith(("llama-", "grok-", "openai/", "qwen/"))
        ):
            model = DEFAULT_OPENAI_MODEL

        return api_key, base_url, model


# Singleton instance — import this throughout the codebase
settings = Settings()
