from __future__ import annotations

from typing import Literal

VoiceStyle = Literal["calm", "energetic", "dramatic"]

TtsProvider = Literal["auto", "kokoro", "kitten", "edge"]
KokoroVoice = Literal["af_heart", "af_bella", "am_michael"]

# Built-in speakers for Kitten TTS v0.8 models (same names across mini/micro/nano).
KITTEN_MINI_VOICES: tuple[str, ...] = ("Bella", "Bruno", "Hugo", "Jasper", "Kiki", "Leo", "Luna", "Rosie")
KittenVoice = Literal["Bella", "Bruno", "Hugo", "Jasper", "Kiki", "Leo", "Luna", "Rosie"]

# Hugging Face repo ids (v0.8). See https://github.com/KittenML/KittenTTS#available-models
KittenModelId = Literal[
    "KittenML/kitten-tts-mini-0.8",
    "KittenML/kitten-tts-micro-0.8",
    "KittenML/kitten-tts-nano-0.8-fp32",
    "KittenML/kitten-tts-nano-0.8-int8",
]

KITTEN_MODEL_OPTIONS: tuple[tuple[KittenModelId, str], ...] = (
    ("KittenML/kitten-tts-mini-0.8", "Mini (~80M) — best quality"),
    ("KittenML/kitten-tts-micro-0.8", "Micro (~40M)"),
    ("KittenML/kitten-tts-nano-0.8-fp32", "Nano FP32 (~15M)"),
    ("KittenML/kitten-tts-nano-0.8-int8", "Nano int8 (~25 MB) — may be unstable"),
)
