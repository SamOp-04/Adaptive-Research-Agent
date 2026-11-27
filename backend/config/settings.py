from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    tavily_api_key: str | None = None
    groq_api_key: str | None = None
    groq_model: str | None = None
    database_url: str = "sqlite+aiosqlite:///./adaptive_research_agent.db"

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8-sig",
        extra="ignore",
    )

    @property
    def groq_model_name(self) -> str:
        model = (self.groq_model or "").strip()
        if model:
            return model
        return "openai/gpt-oss-120b"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
