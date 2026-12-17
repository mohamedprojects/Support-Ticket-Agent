from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[1]  # project root


class Settings(BaseSettings):
    """All settings, read from .env. Names are case-insensitive."""

    database_url: str  # required: no default on purpose

    # --- step 2: only for scripts/create_demo_users.py ---
    supabase_url: str = "http://127.0.0.1:54321"
    supabase_secret_key: str = ""
    demo_password: str = ""

    # --- step 4: Gemini ---
    google_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_calls_per_minute: int = 8  # keep it below your limit in Google AI Studio

    # --- optional: Groq answers when Gemini can't ---
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    groq_calls_per_minute: int = 8

    model_config = SettingsConfigDict(env_file=BASE_DIR / ".env", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()
