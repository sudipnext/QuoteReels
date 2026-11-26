"""Scene narration with online and optional local neural voices."""

from __future__ import annotations

import asyncio
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field
from functools import lru_cache
from itertools import accumulate
import math
from pathlib import Path
import re
from threading import Lock
import wave

from app.domain.studio.enums import TtsProvider, VoiceStyle
from app.infrastructure.ffmpeg.runner import media_duration
from app.infrastructure.tts.edge import edge_tts_save
from app.infrastructure.tts.kitten import synthesize_kitten_wav
from app.infrastructure.tts.kokoro import synthesize as synthesize_kokoro

_voice_lock = Lock()
EDGE_VOICES = {
    "ava": "en-US-AvaNeural",
    "andrew": "en-US-AndrewNeural",
    "sonia": "en-GB-SoniaNeural",
}


@dataclass
class Narration:
    path: Path
    duration: float
    engine: str
    words: list[tuple[float, float, str]] = field(default_factory=list)
    offset: float | None = None


def normalize_word(word: str) -> str:
    return re.sub(r"[^\w]", "", word.casefold())


def word_weight(word: str) -> float:
    return max(1.0, math.sqrt(len(word))) + (0.4 if word[-1:] in ".!?,;" else 0)


def _align_model_words(
    words: list[str], tokens: list[tuple[float, float, str]],
) -> list[tuple[float, float, str]]:
    # The model's tokenizer can split punctuation, hyphenated words, and contractions.
    chars = [normalize_word(word) for word in words]
    timed_tokens = [(start, end, text) for start, end, word in tokens if (text := normalize_word(word))]
    if not timed_tokens or "".join(chars) != "".join(text for _, _, text in timed_tokens):
        return []
    ends = list(accumulate(len(text) for _, _, text in timed_tokens))

    def timestamp(index: int, char: int) -> float:
        start, end, token = timed_tokens[index]
        token_start = ends[index] - len(token)
        return start + (max(start, end) - start) * (char - token_start) / len(token)

    aligned = []
    cursor = 0
    for word, text in zip(words, chars):
        end = cursor + len(text)
        if text:
            start_time = timestamp(bisect_right(ends, cursor), cursor)
            end_time = timestamp(bisect_left(ends, end), end)
        else:
            start_time = end_time = aligned[-1][1] if aligned else 0.0
        aligned.append((start_time, max(start_time, end_time), word))
        cursor = end
    return aligned


def split_continuous_narration(
    parts: list[str], path: Path, duration: float, tokens: list[tuple[float, float, str]], fps: int,
) -> list[Narration]:
    segment_words = [part.split() for part in parts]
    words = [word for segment in segment_words for word in segment]
    aligned = _align_model_words(words, tokens)
    ends = list(accumulate(map(len, segment_words)))
    weights = list(accumulate((word_weight(word) for word in words), initial=0.0))
    boundaries = [0.0]
    for index, end in enumerate(ends[:-1]):
        if aligned and 0 < end < len(aligned):
            before = aligned[end - 1][1]
            after = aligned[end][0]
            boundary = (before + after) / 2 if before < after else after
        else:
            boundary = duration * weights[end] / (weights[-1] or 1)
        frame_boundary = round(boundary * fps) / fps
        remaining = len(parts) - 1 - index
        boundaries.append(max(boundaries[-1] + 0.1, min(frame_boundary, duration - remaining * 0.1)))
    boundaries.append(duration)
    if any(end <= start for start, end in zip(boundaries, boundaries[1:])):
        raise ValueError("Narration is too short for the scene plan")

    result = []
    first = 0
    for start, end, last in zip(boundaries, boundaries[1:], ends):
        timed_words = [
            (max(0.0, x - start), min(end - start, max(0.0, y - start)), word)
            for x, y, word in aligned[first:last]
        ]
        result.append(Narration(path, end - start, "Kokoro", timed_words, offset=start))
        first = last
    return result


def synthesize_continuous_narration(
    parts: list[str], destination: Path, directory: str, voice: str, style: VoiceStyle, fps: int,
) -> list[Narration]:
    speeds = {"calm": 1.0, "energetic": 1.06, "dramatic": 0.92}
    try:
        duration, words = synthesize_kokoro(" ".join(parts), destination, directory, voice, speeds[style])
        return split_continuous_narration(parts, destination, duration, words, fps)
    except Exception as exc:
        destination.unlink(missing_ok=True)
        raise RuntimeError(f"Kokoro narration unavailable ({type(exc).__name__})") from exc


@lru_cache(maxsize=2)
def _piper_model(path: str):
    from piper import PiperVoice

    return PiperVoice.load(path)


def synthesize_scene_audio(
    text: str,
    out_path: Path,
    *,
    kitten_model: str,
    kitten_sample_rate: int,
    edge_tts_voice: str,
    voice_style: VoiceStyle = "calm",
    kitten_voice: str | None = None,
    tts_provider: TtsProvider = "kitten",
    piper_path: str | None = None,
) -> Narration:
    failures = []
    if tts_provider == "kitten":
        try:
            with _voice_lock:
                path, duration, _ = synthesize_kitten_wav(
                    text, out_path.with_suffix(".wav"), kitten_model=kitten_model,
                    kitten_sample_rate=kitten_sample_rate, voice_style=voice_style,
                    kitten_voice=kitten_voice,
                )
            return Narration(path, duration, "KittenTTS")
        except Exception as exc:
            failures.append(type(exc).__name__)
        if piper_path:
            try:
                from piper import SynthesisConfig

                path = out_path.with_suffix(".wav")
                lengths = {"calm": 1.04, "energetic": 0.91, "dramatic": 1.12}
                with _voice_lock:
                    voice = _piper_model(piper_path)
                    with wave.open(str(path), "wb") as writer:
                        voice.synthesize_wav(text, writer, syn_config=SynthesisConfig(length_scale=lengths[voice_style]))
                with wave.open(str(path), "rb") as reader:
                    duration = reader.getnframes() / reader.getframerate()
                return Narration(path, duration, "Piper")
            except Exception as exc:
                failures.append(type(exc).__name__)

    path = out_path.with_suffix(".mp3")
    rates = {"calm": "-4%", "energetic": "+9%", "dramatic": "-9%"}
    try:
        words = asyncio.run(edge_tts_save(text, edge_tts_voice, str(path), rates[voice_style]))
        return Narration(path, media_duration(path, "audio"), "Edge", words)
    except Exception as exc:
        failures.append(type(exc).__name__)
        raise RuntimeError("Narration unavailable (" + ", ".join(failures) + ")") from None
