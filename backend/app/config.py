from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

_BACKEND_DIR = Path(__file__).resolve().parent.parent
_ENV_FILES = (
    _BACKEND_DIR.parent / ".env",  # repo root (common when editing one shared .env)
    _BACKEND_DIR / ".env",  # backend/.env per README
)


class Settings(BaseSettings):
    """Application configuration loaded from environment / .env."""

    model_config = SettingsConfigDict(
        env_file=tuple(str(p) for p in _ENV_FILES if p.is_file()),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"

    supabase_url: str = ""
    supabase_service_role_key: str = ""

    # When true, agents return deterministic templated content instead of calling OpenAI.
    use_stub_agents: bool = False
    # When true, persist to Supabase; otherwise use the in-process store (dev/tests only).
    use_supabase: bool = False

    agent_timeout_seconds: float = 45.0
    agent_max_retries: int = 1

    # LangSmith observability. Tracing is opt-in and a no-op without an API key.
    langchain_tracing_v2: bool = False
    langchain_api_key: str = ""
    langchain_project: str = "courtroom-game"


@lru_cache
def get_settings() -> Settings:
    return Settings()
