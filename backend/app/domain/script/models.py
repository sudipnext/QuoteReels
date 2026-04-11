"""Script / beat domain types (extend as the editor grows)."""

from __future__ import annotations

from typing import TypedDict


class ScriptSceneDict(TypedDict, total=False):
    id: str
    phase: str
    overlay: str
    voiceover: str
    visual_keywords: str
    duration_sec: float
    transition: str
