import os
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[1]  # project root
LOCAL_HOSTS = ("127.0.0.1", "localhost")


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

    # --- step 8: the online project. Used only when USE_ONLINE=1 ---
    online_database_url: str = ""
    online_supabase_url: str = ""
    online_supabase_secret_key: str = ""

    model_config = SettingsConfigDict(env_file=BASE_DIR / ".env", extra="ignore")


def use_online() -> bool:
    return os.environ.get("USE_ONLINE") == "1"


@lru_cache
def get_settings() -> Settings:
    """The local project, or the online one when the environment variable USE_ONLINE is 1."""
    settings = Settings()
    if not use_online():
        return settings
    online = {
        "database_url": settings.online_database_url,
        "supabase_url": settings.online_supabase_url,
        "supabase_secret_key": settings.online_supabase_secret_key,
    }
    if missing := [f"ONLINE_{name.upper()}" for name, value in online.items() if not value]:
        raise SystemExit(f"USE_ONLINE=1, but these are empty in .env: {', '.join(missing)}")
    return settings.model_copy(update=online)
