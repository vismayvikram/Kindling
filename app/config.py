"""Application configuration loader."""

from functools import lru_cache
import os
from pathlib import Path
from typing import Optional
from dotenv import load_dotenv

# Load .env file if present
load_dotenv(override=False)


def _parse_bool(val: Optional[str], default: bool = False) -> bool:
    if val is None:
        return default
    cleaned = val.strip().lower()
    return cleaned in ("true", "1", "yes", "on")


class Settings:
    """Application settings read from environment variables."""

    def __init__(self) -> None:
        self.OPENALEX_API_KEY: str = (os.getenv("OPENALEX_API_KEY") or "").strip()
        self.GITHUB_TOKEN: str = (os.getenv("GITHUB_TOKEN") or "").strip()
        self.LLM_API_KEY: Optional[str] = (os.getenv("LLM_API_KEY") or "").strip() or None

        # LLM Settings (Phase 6)
        provider = (os.getenv("LLM_PROVIDER") or "").strip().lower()
        model = (os.getenv("LLM_MODEL") or "").strip()
        if not provider:
            if self.LLM_API_KEY:
                if self.LLM_API_KEY.startswith("sk-"):
                    provider = "openai"
                    if not model:
                        model = "gpt-4o-mini"
                else:
                    provider = "gemini"
                    if not model:
                        model = "gemini-1.5-flash"
            else:
                provider = "mock"
                if not model:
                    model = "mock-model"
        self.LLM_PROVIDER: str = provider
        self.LLM_MODEL: str = model or ("gemini-1.5-flash" if provider == "gemini" else "gpt-4o-mini" if provider == "openai" else "mock-model")
        self.LLM_TEMPERATURE: float = float(os.getenv("LLM_TEMPERATURE", "0.1").strip())
        self.LLM_TIMEOUT: float = float(os.getenv("LLM_TIMEOUT", "30.0").strip())
        self.LLM_MAX_INPUT_TOKENS: int = int(os.getenv("LLM_MAX_INPUT_TOKENS", "8000").strip())

        raw_db_path = (os.getenv("DB_PATH") or "data/kindling.db").strip()
        self.DB_PATH: Path = Path(raw_db_path)

        self.OFFLINE: bool = _parse_bool(os.getenv("OFFLINE"), default=False)

        # Cache TTLs (Default: OpenAlex 7 days, GitHub 24 hours)
        self.OPENALEX_CACHE_TTL_DAYS: int = int(os.getenv("OPENALEX_CACHE_TTL_DAYS", "7").strip())
        self.GITHUB_CACHE_TTL_HOURS: int = int(os.getenv("GITHUB_CACHE_TTL_HOURS", "24").strip())

    @property
    def openalex_cache_ttl_seconds(self) -> int:
        return self.OPENALEX_CACHE_TTL_DAYS * 86400

    @property
    def github_cache_ttl_seconds(self) -> int:
        return self.GITHUB_CACHE_TTL_HOURS * 3600

    def redact(self, text: str) -> str:
        """Redact sensitive keys from log messages, strings, or exception text."""
        if not text:
            return text
        redacted = text
        for secret in (self.OPENALEX_API_KEY, self.GITHUB_TOKEN, self.LLM_API_KEY):
            if secret and len(secret) > 4:
                redacted = redacted.replace(secret, "[REDACTED]")
        return redacted


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()


def reload_settings() -> Settings:
    """Reload settings (useful in tests when env variables change)."""
    get_settings.cache_clear()
    return get_settings()
