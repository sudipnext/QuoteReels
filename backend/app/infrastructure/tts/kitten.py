"""KittenTTS integration (optional ``studio-tts`` dependency group)."""

from __future__ import annotations

import logging
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional, Tuple

import soundfile as sf

from app.domain.studio.enums import KITTEN_MINI_VOICES, VoiceStyle

logger = logging.getLogger(__name__)

_ALLOWED_KITTEN = frozenset(KITTEN_MINI_VOICES)

# When no explicit speaker is passed, map delivery style to a default mini voice.
STYLE_VOICE: dict[VoiceStyle, str] = {
    "calm": "Jasper",
    "energetic": "Leo",
    "dramatic": "Bruno",
}


def kitten_speed(style: VoiceStyle) -> float:
    return {"calm": 0.92, "energetic": 1.12, "dramatic": 0.98}[style]


def _load_kitten_class():
    try:
        from kittentts import KittenTTS  # type: ignore

        return KittenTTS
    except ImportError:
        return None


def is_kitten_package_installed() -> bool:
    """True if ``kittentts`` is importable (does not download model weights)."""
    return _load_kitten_class() is not None


def resolve_kitten_speaker(explicit: Optional[str], voice_style: VoiceStyle) -> str:
    """Pick a valid ``kitten-tts-mini`` speaker name."""
    if explicit:
        name = explicit.strip()
        if name in _ALLOWED_KITTEN:
            return name
        for v in KITTEN_MINI_VOICES:
            if v.lower() == name.lower():
                return v
        logger.warning("Unknown Kitten voice %r; using style default", explicit)
    return STYLE_VOICE.get(voice_style, "Jasper")


@lru_cache(maxsize=8)
def kitten_model_singleton(model_id: str) -> Any:
    KittenTTS = _load_kitten_class()
    if KittenTTS is None:
        return None
    logger.info("Loading KittenTTS model %s (first run may download weights)", model_id)
    return KittenTTS(model_id)


def synthesize_kitten_wav(
    text: str,
    wav_path: Path,
    *,
    kitten_model: str,
    kitten_sample_rate: int,
    voice_style: VoiceStyle = "calm",
    kitten_voice: Optional[str] = None,
) -> Tuple[Path, float, int]:
    """Return (path, duration_sec, sample_rate) or raise on failure."""
    model = kitten_model_singleton(kitten_model)
    if model is None:
        raise RuntimeError("KittenTTS not installed")

    voice = resolve_kitten_speaker(kitten_voice, voice_style)
    speed = kitten_speed(voice_style)
    try:
        try:
            audio = model.generate(text=text, voice=voice, speed=speed)
        except TypeError:
            audio = model.generate(text=text, voice=voice)
    except Exception as e:
        raise RuntimeError(str(e)) from e

    wav_path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(wav_path), audio, kitten_sample_rate)
    dur = float(len(audio)) / float(kitten_sample_rate)
    return wav_path, dur, kitten_sample_rate
