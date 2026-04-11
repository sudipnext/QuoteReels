"""Pydantic models for studio projects and HTTP request bodies."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

from app.domain.studio.enums import KittenModelId, KittenVoice, TtsProvider, VoiceStyle


class ScriptHookBodyCta(BaseModel):
    hook: str = ""
    body: str = ""
    cta: str = ""


class TextLayerModel(BaseModel):
    id: str
    text: str
    x: float = 0.0
    y: float = 0.0
    width: float = 900.0
    rotation: float = 0.0
    fontSize: int = 48
    fontFamily: str = "sans-serif"
    fill: str = "#ffffff"
    stroke: str = "#000000"
    strokeWidth: int = 2
    shadowBlur: int = 8
    shadowColor: str = "rgba(0,0,0,0.6)"
    animation: Literal["none", "fade", "slide", "pop"] = "fade"
    start: float = 0.0
    end: float = 5.0
    zIndex: int = 10
    highlightWords: list[str] = Field(default_factory=list)
    highlightColor: str = "#ffd54f"


class SceneModel(BaseModel):
    id: str
    phase: Literal["hook", "body", "cta", ""] = ""
    overlay: str = ""
    voiceover: str = ""
    visual_keywords: str = ""
    duration_sec: float = 4.0
    """Measured narration length from TTS (seconds). Timeline must not shrink below this + pad."""
    tts_duration_sec: float = 0.0
    start_sec: float = 0.0
    transition: Literal["cut", "fade", "zoom"] = "fade"
    video_file: Optional[str] = None
    audio_file: Optional[str] = None
    stock_query_used: Optional[str] = None


class AudioMixModel(BaseModel):
    voiceVolume: float = 1.0
    musicVolume: float = 0.18
    musicUrl: Optional[str] = None
    music_file: Optional[str] = None
    fadeInSec: float = 0.35
    fadeOutSec: float = 0.5


class StudioProjectModel(BaseModel):
    id: str
    title: str = "Untitled Reel"
    width: int = 1080
    height: int = 1920
    fps: int = 30
    tone: str = "motivational"
    voice_style: VoiceStyle = "calm"
    tts_provider: TtsProvider = "kitten"
    kitten_model: KittenModelId = "KittenML/kitten-tts-mini-0.8"
    kitten_voice: KittenVoice = "Jasper"
    script: ScriptHookBodyCta = Field(default_factory=ScriptHookBodyCta)
    scenes: list[SceneModel] = Field(default_factory=list)
    textLayers: list[TextLayerModel] = Field(default_factory=list)
    audio: AudioMixModel = Field(default_factory=AudioMixModel)
    meta: dict[str, Any] = Field(default_factory=dict)


class GenerateStudioRequest(BaseModel):
    prompt: str = Field(..., min_length=3, max_length=4000)
    tone: Literal["motivational", "storytelling", "educational", "viral"] = "motivational"
    voice_style: VoiceStyle = "calm"
    tts_provider: TtsProvider = Field(
        default="kitten",
        description="kitten: local KittenTTS when installed, else Edge; edge: Microsoft Edge TTS only.",
    )
    kitten_voice: KittenVoice = Field(
        default="Jasper",
        description="Built-in speaker name for Kitten v0.8 models (ignored when tts_provider is edge).",
    )
    kitten_model: KittenModelId = Field(
        default="KittenML/kitten-tts-mini-0.8",
        description="Hugging Face repo id for KittenTTS (ignored when tts_provider is edge).",
    )
    stock_provider: Literal["pexels", "pixabay", "coverr"] = "pexels"
    target_duration_sec: Optional[float] = Field(
        default=None,
        ge=8.0,
        le=120.0,
        description="Approximate total reel length; scene lengths are scaled to match stock/TTS timing.",
    )


class ExportStudioRequest(BaseModel):
    project: StudioProjectModel
