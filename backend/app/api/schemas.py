"""OpenAPI request/response models (re-exports domain studio types where shared)."""

from __future__ import annotations

from pydantic import BaseModel, Field

from app.domain.studio.schema import StudioProjectModel

# --- Health / studio responses ---


class KittenModelCard(BaseModel):
    """One selectable Kitten TTS v0.8 checkpoint (CPU inference)."""

    id: str = Field(description="Hugging Face repo id, e.g. KittenML/kitten-tts-mini-0.8")
    label: str = Field(description="Short human-readable summary for the UI")


class StudioHealthResponse(BaseModel):
    ok: bool = True
    kitten_model: str
    kitten_available: bool = Field(
        default=False,
        description="True when KittenTTS is installed (local speech); false means Edge-only unless you install studio-tts.",
    )
    kitten_voices: list[str] = Field(
        default_factory=list,
        description="Selectable Kitten mini model speaker names (same order as the UI).",
    )
    kitten_models: list[KittenModelCard] = Field(
        default_factory=list,
        description="Selectable Kitten TTS v0.8 model checkpoints (CPU).",
    )
    api_version: str
    stock_sources: list[str] = Field(default_factory=list)
    idea_writing: bool = False
    local_narration: bool = False
    kokoro_voices: dict[str, str] = Field(default_factory=dict)


class StudioGenerateResponse(BaseModel):
    success: bool = True
    project: StudioProjectModel


class StudioProjectResponse(BaseModel):
    success: bool = True
    project: StudioProjectModel


class StudioSaveResponse(BaseModel):
    success: bool = True


class StudioExportResponse(BaseModel):
    success: bool = True
    filename: str
    download_url: str = Field(description="Relative URL for the rendered file")


# Re-export domain request bodies for routers
from app.domain.studio.schema import (  # noqa: E402
    ExportStudioRequest,
    GenerateStudioRequest,
)

__all__ = [
    "ExportStudioRequest",
    "GenerateStudioRequest",
    "KittenModelCard",
    "StudioExportResponse",
    "StudioGenerateResponse",
    "StudioHealthResponse",
    "StudioProjectModel",
    "StudioProjectResponse",
    "StudioSaveResponse",
]
