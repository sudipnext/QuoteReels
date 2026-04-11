"""Audio helpers (scene TTS lives in :mod:`app.services.audio.tts_service`)."""

from __future__ import annotations


def clamp_volume(value: float, minimum: float = 0.0, maximum: float = 2.0) -> float:
    return max(minimum, min(maximum, value))
