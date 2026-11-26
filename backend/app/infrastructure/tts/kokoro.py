"""Kokoro narration and model-predicted word timings."""

from __future__ import annotations

from functools import lru_cache
from importlib.util import find_spec
from pathlib import Path
from threading import Lock

from app.core.settings import REPO_ROOT

MODEL_FILE = "kokoro-v1_0.pth"
REPO_ID = "hexgrad/Kokoro-82M"
SAMPLE_RATE = 24000
VOICES = {
    "af_heart": "Heart",
    "af_bella": "Bella",
    "am_michael": "Michael",
}
DEFAULT_VOICE = "af_heart"
_model_lock = Lock()


def installed_voices(directory: str | None) -> dict[str, str]:
    if not directory or find_spec("kokoro") is None or find_spec("en_core_web_sm") is None:
        return {}
    root = REPO_ROOT / directory
    if not (root / MODEL_FILE).is_file() or not (root / "config.json").is_file():
        return {}
    return {voice: label for voice, label in VOICES.items() if (root / "voices" / f"{voice}.pt").is_file()}


@lru_cache(maxsize=1)
def _pipeline(root: Path):
    from kokoro import KModel, KPipeline
    import torch

    # Small CPU batches benefit more from a few threads than from a full machine-wide pool.
    torch.set_num_threads(min(torch.get_num_threads(), 3))
    model = KModel(repo_id=REPO_ID, config=str(root / "config.json"), model=str(root / MODEL_FILE)).eval()
    return KPipeline(lang_code="a", repo_id=REPO_ID, model=model)


@lru_cache(maxsize=len(VOICES))
def _voice_pack(path: Path):
    import torch

    return torch.load(path, map_location="cpu", weights_only=True)


def synthesize(
    text: str, destination: Path, directory: str, voice: str, speed: float,
) -> tuple[float, list[tuple[float, float, str]]]:
    import soundfile as sf

    root = (REPO_ROOT / directory).resolve()
    voice_path = root / "voices" / f"{voice}.pt"
    position = 0.0
    words = []
    with _model_lock:
        pipeline = _pipeline(root)
        pack = _voice_pack(voice_path)
        with sf.SoundFile(str(destination), mode="w", samplerate=SAMPLE_RATE, channels=1, subtype="PCM_16") as output:
            for chunk in pipeline(text, voice=pack, speed=speed, split_pattern=None):
                audio = chunk.audio
                if audio is None or not len(audio):
                    continue
                length = len(audio) / SAMPLE_RATE
                for token in chunk.tokens or ():
                    if token.start_ts is not None and token.end_ts is not None:
                        start = position + max(0.0, min(length, token.start_ts))
                        end = position + max(0.0, min(length, token.end_ts))
                        words.append((start, end, token.text))
                output.write(audio.numpy())
                position += length
    if not position:
        raise ValueError("Kokoro produced no speech")
    return position, words
