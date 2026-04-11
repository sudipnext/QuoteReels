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

    MODEL_PROVIDER = os.getenv("MODEL_PROVIDER", "gemini").strip().lower()
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
    GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
    GROQ_API_KEY = os.getenv("GROQ_API_KEY")
    GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.1-8b-instant")
    COVERR_API_KEY = os.getenv("COVERR_API_KEY")
    PEXELS_API_KEY = os.getenv("PEXELS_API_KEY")
    PIXABAY_API_KEY = os.getenv("PIXABAY_API_KEY")

    COVERR_API_URL = os.getenv("COVERR_API_URL", "https://coverr.co/api/videos")

    DEBUG = os.getenv("DEBUG", "False").lower() == "true"

    @classmethod
    def validate_config(cls) -> bool:
        required_vars = [
            "COVERR_API_KEY",
            "PEXELS_API_KEY",
            "PIXABAY_API_KEY",
        ]
        if cls.MODEL_PROVIDER == "groq":
            required_vars.append("GROQ_API_KEY")
        else:
            required_vars.append("GEMINI_API_KEY")

        missing_vars = [var for var in required_vars if not getattr(cls, var, None)]

        if missing_vars:
            raise EnvironmentError(
                f"Missing required environment variables: {', '.join(missing_vars)}\n"
                "Please check your .env file and ensure all required variables are set."
            )

        return True


Config.validate_config()
