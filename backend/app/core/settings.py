"""Central, environment-driven configuration for the FastAPI app."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, computed_field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Repository root: .../QuoteReels (backend/app/core -> parents[3])
REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """Load from environment and optional repository-root ``.env``."""

    model_config = SettingsConfigDict(
        env_file=str(REPO_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- API surface ---
    api_title: str = Field(default="QuoteReels Studio", description="OpenAPI title")
    api_version: str = Field(default="0.1.0", description="API version string")
    api_v1_prefix: str = Field(default="/api/v1", description="Prefix for versioned routes")
    docs_url: str | None = Field(default="/docs")
    redoc_url: str | None = Field(default="/redoc")

    # --- CORS (comma-separated origins in env) ---
    cors_origins: str = Field(
        default="http://127.0.0.1:5173,http://localhost:5173,http://127.0.0.1:3000,http://localhost:3000",
        validation_alias="CORS_ORIGINS",
    )

    # --- Studio storage ---
    studio_output_dir: Path = Field(
        default=Path("output/studio"),
        validation_alias="STUDIO_OUTPUT_DIR",
        description="Directory for generated projects; relative paths are under repo root",
    )

    # --- TTS ---
    kitten_model: str = Field(
        default="KittenML/kitten-tts-mini-0.8",
        validation_alias="KITTEN_MODEL",
    )
    kitten_sample_rate: int = Field(default=24000, validation_alias="KITTEN_SAMPLE_RATE")
    piper_model_path: str | None = Field(default=None, validation_alias="PIPER_MODEL_PATH")
    kokoro_model_dir: str | None = Field(default=None, validation_alias="KOKORO_MODEL_DIR")
    edge_tts_voice: str = Field(
        default="en-US-GuyNeural",
        validation_alias="EDGE_TTS_VOICE",
        description="Edge TTS voice when KittenTTS is not installed",
    )

    # --- Video export (MoviePy / ffmpeg) ---
    studio_export_preset: str = Field(default="veryfast", validation_alias="STUDIO_EXPORT_PRESET")
    studio_export_codec: str = Field(default="libx264", validation_alias="STUDIO_EXPORT_CODEC")
    studio_export_threads: int = Field(default=4, validation_alias="STUDIO_EXPORT_THREADS")
    studio_export_font_path: str | None = Field(
        default=None,
        validation_alias="STUDIO_EXPORT_FONT_PATH",
        description="Override path to a .ttf/.otf font; default tries DejaVu on Linux",
    )

    # --- Built SPA (optional) ---
    frontend_dist: Path = Field(
        default=Path("frontend/dist"),
        validation_alias="FRONTEND_DIST",
        description="Relative to repo root; mounted if the directory exists",
    )
    studio_ui_mount_path: str = Field(default="/studio-ui", validation_alias="STUDIO_UI_MOUNT_PATH")

    @computed_field  # type: ignore[prop-decorator]
    @property
    def resolved_studio_output_dir(self) -> Path:
        p = self.studio_output_dir
        return p.resolve() if p.is_absolute() else (REPO_ROOT / p).resolve()

    @computed_field  # type: ignore[prop-decorator]
    @property
    def resolved_frontend_dist(self) -> Path:
        p = self.frontend_dist
        return p.resolve() if p.is_absolute() else (REPO_ROOT / p).resolve()

    @computed_field  # type: ignore[prop-decorator]
    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

@lru_cache
def get_settings() -> Settings:
    """Cached settings instance (call `get_settings.cache_clear()` in tests if env changes)."""
    return Settings()


def clear_settings_cache() -> None:
    get_settings.cache_clear()
