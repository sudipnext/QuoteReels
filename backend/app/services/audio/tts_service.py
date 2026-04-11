"""Scene-level TTS: Kitten when installed, else Edge."""

from __future__ import annotations

import asyncio
import logging
import time
from pathlib import Path
from typing import Optional, Tuple

from moviepy import AudioFileClip

from app.domain.studio.enums import TtsProvider, VoiceStyle
from app.infrastructure.tts.edge import edge_tts_save
from app.infrastructure.tts.kitten import kitten_model_singleton, synthesize_kitten_wav

logger = logging.getLogger(__name__)


def synthesize_scene_audio(
    text: str,
    out_path: Path,
    *,
    kitten_model: str,
    kitten_sample_rate: int,
    edge_tts_voice: str,
    voice_style: VoiceStyle = "calm",
    kitten_voice: Optional[str] = None,
    tts_provider: TtsProvider = "kitten",
) -> Tuple[Path, float, int]:
    text = (text or "").strip()
    if not text:
        text = " "

    out_path.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()

    if tts_provider == "kitten":
        model = kitten_model_singleton(kitten_model)
        if model is not None:
            try:
                wav_path = out_path.with_suffix(".wav")
                path, dur, sr = synthesize_kitten_wav(
                    text,
                    wav_path,
                    kitten_model=kitten_model,
                    kitten_sample_rate=kitten_sample_rate,
                    voice_style=voice_style,
                    kitten_voice=kitten_voice,
                )
                logger.info(
                    "TTS: Kitten ok path=%s dur=%.2fs text_chars=%d in %.2fs",
                    path.name,
                    dur,
                    len(text),
                    time.perf_counter() - t0,
                )
                return path, dur, sr
            except Exception as e:
                logger.warning("KittenTTS failed (%s); falling back to Edge TTS", e)
        else:
            logger.warning("KittenTTS not installed; using Edge TTS")
    else:
        logger.info("TTS: provider=edge (skipping local Kitten)")

    mp3_path = out_path.with_suffix(".mp3")
    logger.info(
        "TTS: Edge start voice=%s text_chars=%d -> %s",
        edge_tts_voice,
        len(text),
        mp3_path.name,
    )
    asyncio.run(edge_tts_save(text, edge_tts_voice, str(mp3_path)))

    with AudioFileClip(str(mp3_path)) as acl:
        dur = float(acl.duration or 0.0)
    logger.info(
        "TTS: Edge ok path=%s dur=%.2fs in %.2fs",
        mp3_path.name,
        dur,
        time.perf_counter() - t0,
    )
    return mp3_path, dur, kitten_sample_rate
