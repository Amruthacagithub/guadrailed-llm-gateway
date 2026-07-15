"""
Application configuration.

All runtime configuration is sourced from environment variables via
pydantic-settings. Nothing in this module reads os.environ directly --
that keeps config resolution in exactly one place, which matters once
you have multiple entrypoints (uvicorn, tests, scripts) that all need
the same values.
"""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed application settings, loaded from the environment / .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- OpenRouter ---
    openrouter_api_key: str = ""
    openrouter_model: str = "deepseek/deepseek-chat-v3-0324:free"
    openrouter_base_url: str = "https://openrouter.ai/api/v1/chat/completions"

    # --- Redis ---
    redis_url: str = "redis://localhost:6379/0"

    # --- Rate limiting ---
    daily_limit: int = 20

    # --- HTTP client ---
    request_timeout: float = 20.0

    # --- App metadata ---
    app_name: str = "guardrailed-llm-gateway"
    environment: str = "development"

    openrouter_referer: str = "https://github.com/your-org/guardrailed-llm-gateway"
    openrouter_title: str = "Guardrailed LLM Gateway"


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance.

    lru_cache means we parse the environment exactly once per process,
    and every call site (routes, services, tests-with-override) shares
    the same object. FastAPI's dependency injection plays nicely with
    this via Depends(get_settings).
    """
    return Settings()
