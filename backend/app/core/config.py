"""Environment-backed config (API keys, model provider). Loaded once at import."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

# Repository root: backend/app/core -> parents[3]
_env = Path(__file__).resolve().parents[3] / ".env"
load_dotenv(_env)


class Config:
    """Static configuration from environment variables."""

    MODEL_PROVIDER = os.getenv("MODEL_PROVIDER", "openrouter").strip().lower()
    OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
    OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL", "deepseek/deepseek-v4.1-flash")
    OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
    OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
    OPENAI_MODEL = os.getenv("OPENAI_MODEL", "")
    COVERR_API_KEY = os.getenv("COVERR_API_KEY")
    PEXELS_API_KEY = os.getenv("PEXELS_API_KEY")
    PIXABAY_API_KEY = os.getenv("PIXABAY_API_KEY")

    COVERR_API_URL = os.getenv("COVERR_API_URL", "https://coverr.co/api/videos")

    DEBUG = os.getenv("DEBUG", "False").lower() == "true"

    @classmethod
    def text_model_key(cls) -> str | None:
        if cls.MODEL_PROVIDER == "openrouter" and cls.OPENROUTER_MODEL:
            return cls.OPENROUTER_API_KEY
        if cls.MODEL_PROVIDER == "openai" and cls.OPENAI_MODEL:
            return cls.OPENAI_API_KEY
        return None
