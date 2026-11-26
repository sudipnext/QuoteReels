"""Pydantic models for studio projects and HTTP request bodies."""

from __future__ import annotations

from typing import Annotated, Any, Literal, Optional

from pydantic import BaseModel, Field, StringConstraints

from app.domain.studio.enums import KittenModelId, KittenVoice, KokoroVoice, TtsProvider, VoiceStyle

ProjectId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,80}$")]
AssetName = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-][A-Za-z0-9_.-]{0,159}$")]
StockProvider = Literal["auto", "pexels", "pixabay", "coverr"]
StudioFormat = Literal["vertical", "square", "landscape"]
VideoMode = Literal["stock", "whiteboard"]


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
    scene_id: str | None = None
    style: Literal["classic", "boxed", "bold"] | None = None


class FramingModel(BaseModel):
    mode: Literal["fill", "fit"] = "fill"
    x: float = Field(default=0.5, ge=0, le=1)
    y: float = Field(default=0.5, ge=0, le=1)
    zoom: float = Field(default=1, ge=0.25, le=3)


class SceneModel(BaseModel):
    id: str
    phase: Literal["hook", "body", "cta", ""] = ""
    overlay: str = ""
    voiceover: str = ""
    visual_keywords: str = ""
    duration_sec: float = Field(default=4.0, ge=0.1, le=240)
    """Measured narration length from TTS (seconds). Timeline must not shrink below this + pad."""
    tts_duration_sec: float = 0.0
    start_sec: float = 0.0
    transition: Literal["cut", "fade", "zoom"] = "fade"
    video_file: AssetName | None = None
    audio_file: AssetName | None = None
    audio_offset_sec: float | None = Field(default=None, ge=0)
    audio_delay_sec: float = Field(default=0, ge=0, le=240)
    stock_query_used: Optional[str] = None
    stock_source: Literal["pexels", "pixabay", "coverr"] | None = None
    stock_page: str | None = None
    stock_credit: str | None = None
    video_duration_sec: float | None = Field(default=None, gt=0)
    trim_start_sec: float = Field(default=0, ge=0, le=3600)
    framing: FramingModel = Field(default_factory=FramingModel)


class AudioMixModel(BaseModel):
    voiceVolume: float = 1.0
    musicVolume: float = 0.18
    musicUrl: Optional[str] = None
    music_file: AssetName | None = None
    fadeInSec: float = 0.35
    fadeOutSec: float = 0.5


class StudioProjectModel(BaseModel):
    id: ProjectId
    title: str = "Untitled Reel"
    width: int = Field(default=1080, ge=128, le=2160, multiple_of=2)
    height: int = Field(default=1920, ge=128, le=2160, multiple_of=2)
    fps: int = Field(default=30, ge=12, le=60)
    tone: str = "motivational"
    voice_style: VoiceStyle = "calm"
    tts_provider: TtsProvider = "kitten"
    kitten_model: KittenModelId = "KittenML/kitten-tts-mini-0.8"
    kitten_voice: KittenVoice = "Jasper"
    script: ScriptHookBodyCta = Field(default_factory=ScriptHookBodyCta)
    scenes: list[SceneModel] = Field(default_factory=list)
    textLayers: list[TextLayerModel] = Field(default_factory=list)
    captions_enabled: bool = True
    audio: AudioMixModel = Field(default_factory=AudioMixModel)
    meta: dict[str, Any] = Field(default_factory=dict)


class GenerateStudioRequest(BaseModel):
    prompt: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=4000)]
    input_mode: Literal["idea", "script"] = "idea"
    video_mode: VideoMode = "stock"
    narration: bool = True
    opening_pause_sec: float = Field(default=0.45, ge=0, le=2)
    edge_voice: Literal["ava", "andrew", "sonia"] | None = None
    kokoro_voice: KokoroVoice | None = None
    visual_hint: str = Field(default="", max_length=100)
    format: StudioFormat = "vertical"
    tone: Literal["auto", "motivational", "storytelling", "educational", "viral"] = "motivational"
    voice_style: VoiceStyle = "calm"
    tts_provider: TtsProvider = Field(
        default="auto",
        description="Auto prefers Kokoro. Select kokoro, kitten, or edge to choose an engine.",
    )
    kitten_voice: KittenVoice = Field(
        default="Jasper",
        description="Built-in speaker name for Kitten v0.8 models (ignored when tts_provider is edge).",
    )
    kitten_model: KittenModelId = Field(
        default="KittenML/kitten-tts-mini-0.8",
        description="Hugging Face repo id for KittenTTS (ignored when tts_provider is edge).",
    )
    stock_provider: StockProvider = "auto"
    target_duration_sec: Optional[float] = Field(
        default=None,
        ge=8.0,
        le=120.0,
        description="Approximate total reel length. The timeline follows the narration when enabled.",
    )


class ExportStudioRequest(BaseModel):
    project: StudioProjectModel
    quality: Literal["hd", "full"] = "full"


class CreateStudioRequest(BaseModel):
    format: StudioFormat = "vertical"


class ReplaceStockRequest(BaseModel):
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)]
    provider: StockProvider = "auto"
    exclude_file: AssetName | None = None
