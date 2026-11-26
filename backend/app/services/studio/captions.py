"""Caption layouts and cues shared by project generation and MP4 export."""

from __future__ import annotations

import textwrap

from app.domain.studio.schema import SceneModel, TextLayerModel
from app.services.audio.tts_service import Narration, normalize_word, word_weight


def _groups(words: list[str]) -> list[list[str]]:
    groups: list[list[str]] = []
    current: list[str] = []
    for word in words:
        if current and (len(current) >= 6 or len(" ".join([*current, word])) > 40):
            groups.append(current)
            current = []
        current.append(word)
        if len(current) >= 3 and word.endswith((".", "!", "?", ",", ";", "…")):
            groups.append(current)
            current = []
    if current:
        groups.append(current)
    return groups


def scene_captions(
    scene: SceneModel, narration: Narration | None, width: int, height: int,
) -> list[TextLayerModel]:
    words = scene.voiceover.split()
    groups = _groups(words)
    target = narration.duration if narration else scene.duration_sec
    measured = narration.words if narration else []
    if len(measured) != len(words) or any(
        normalize_word(actual[2]) != normalize_word(word) for actual, word in zip(measured, words)
    ):
        measured = []
    weights = [word_weight(word) for word in words]
    total_weight = sum(weights) or 1.0
    offset = 0
    elapsed_weight = 0.0
    result = []
    scale = min(width / 1080, height / 1600)
    for index, group in enumerate(groups):
        end_index = offset + len(group)
        start = measured[offset][0] if measured else target * elapsed_weight / total_weight
        elapsed_weight += sum(weights[offset:end_index])
        if measured:
            end = measured[end_index][0] if end_index < len(words) else max(target, measured[-1][1])
        else:
            end = target * elapsed_weight / total_weight
        end = min(scene.duration_sec, end + (0.09 if end_index == len(words) else 0))
        start = max(0, min(start, end - 0.08))
        if end > start:
            result.append(TextLayerModel(
                id=f"caption_{scene.id}_{index}", scene_id=scene.id,
                text=textwrap.fill(" ".join(group), width=23, break_on_hyphens=False),
                x=width * 0.10, y=height * 0.72, width=width * 0.80,
                fontSize=round(63 * scale), strokeWidth=max(1, round(4 * scale)),
                start=scene.start_sec + start, end=scene.start_sec + end,
                animation="none", style="classic",
            ))
        offset = end_index
    return result
