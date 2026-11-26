"""LLM-backed structured reel script → scenes (hook / body / CTA)."""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any

from app.domain.studio.schema import VideoMode
from app.infrastructure.llm.openai_compatible import TextModelClient, TextModelError

logger = logging.getLogger(__name__)


def _extract_json_object(raw: str) -> dict[str, Any]:
    text = raw.strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, re.IGNORECASE)
    if fence:
        text = fence.group(1).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("No JSON object found in model output")
    return json.loads(text[start : end + 1])


def generate_reel_script(
    prompt: str,
    tone: str,
    target_duration_sec: float | None = None,
    *,
    video_mode: VideoMode = "stock",
) -> dict[str, Any]:
    """
    Returns a dict with keys: title, hook, body, cta, scenes (list).
    Each scene includes narration, a visual concept, a duration, and a transition.
    """
    t0 = time.perf_counter()
    logger.info(
        "Reel script: calling LLM prompt_chars=%d tone=%s",
        len(prompt or ""),
        tone,
    )
    if tone == "auto":
        tone_instruction = (
            "Use an approachable explanatory tone unless the brief asks for a different tone."
            if video_mode == "whiteboard" else "Choose a tone that fits the topic and brief."
        )
    else:
        tone_instruction = f"Use a {tone} tone."
    if video_mode == "whiteboard":
        overlay_field = '      "overlay": "scene heading, at most 45 characters",\n'
        scene_rule = "Follow the requested scene count if provided. Otherwise write 2–8 scenes with one spoken beat per scene."
        whiteboard_field = """      "whiteboard": {
        "drawings": [
          {"label": "short object label", "cue": "exact words from this scene's voiceover",
           "position": [50, 50], "strokes": ["E 50 50 30 30", "M 50 31 L 50 50 L 64 56"]}
        ],
        "arrows": []
      },
"""
        visual_field = "short summary of the scene's drawings"
        visual_rule = """For each scene, invent the simplest graphic that explains its particular idea. Draw concrete details that distinguish the subject.
- Use 1–4 drawings as needed. A scene can be one custom object, a diagram, a comparison, or a set of independent drawings. Use optional position values [x,y] from 0 to 100 in the drawing area. Set "wash": true only when a soft color accent would clarify a focal object.
- Every drawing needs 2–8 original stroke strings. Coordinates are absolute, 0–100, with 0,0 at top left. Use only M x y, L x y, Q cx cy x y, C cx1 cy1 cx2 cy2 x y, and Z for paths. An ellipse is one string E cx cy rx ry. A rectangle is one string R x y width height. Use the area inside 10–90 so the object reads clearly. The stroke example in the schema is a clock; create new geometry for each subject.
- Set each drawing's cue to a unique short phrase copied exactly from the scene's voiceover. Choose the phrase where the audience first needs the drawing. Write the narration so each drawing has a cue.
- Only add an arrow when the narration explains a direction, transfer, or cause. Each arrow is an object {"from":0,"to":1,"cue":"exact relationship phrase from the voiceover"} with zero-based drawing indices. Leave arrows empty for independent drawings, when the explanation reads without connectors, or when the brief asks to omit them."""
    else:
        overlay_field = ""
        scene_rule = "Write 2–8 scenes with one spoken beat per scene."
        whiteboard_field = ""
        visual_field = "2-3 concrete English words for a stock video search"
        visual_rule = 'Use a specific subject or visible action as each stock query (e.g. "city runner", "ocean waves").'
    system = f"""You write short-form video scripts. {tone_instruction}
Output ONLY one JSON object (no markdown). Schema:
{{
  "title": "short title",
  "hook": "spoken + on-screen hook, first ~3s",
  "body": "main narrative",
  "cta": "closing call to action",
  "scenes": [
    {{
      "id": "s1",
      "phase": "hook|body|cta",
      "voiceover": "exact words the narrator speaks",
{overlay_field}{whiteboard_field}      "visual_keywords": "{visual_field}",
      "duration_sec": 3.0,
      "transition": "cut|fade"
    }}
  ]
}}
Rules:
- {scene_rule} Aim for roughly 2.4 spoken words per second.
- Use a clear opening hook, a short progression, and a natural ending. Use a call to action only when it suits the brief.
- {visual_rule}
- Use the requested length, or aim for 18–30 seconds by default.
- Use valid JSON only."""

    dur_hint = ""
    if target_duration_sec and target_duration_sec > 0:
        dur_hint = (
            f"\nHard constraint: scene duration_sec values should sum to about "
            f"{float(target_duration_sec):.1f} seconds (within ~10%). Adjust per-scene pacing.\n"
        )
    user = f"Topic / brief:\n{prompt.strip()}{dur_hint}"
    api = TextModelClient()
    raw = api.analyze_content(
        system + "\n\n" + user, json_mode=True, max_tokens=4800 if video_mode == "whiteboard" else 1800,
    )
    data = _extract_json_object(raw)
    if "scenes" not in data or not isinstance(data["scenes"], list):
        raise TextModelError("Model JSON missing 'scenes' array")
    scenes = data["scenes"]
    logger.info(
        "Reel script: parsed JSON scenes=%d title=%r in %.2fs",
        len(scenes) if isinstance(scenes, list) else 0,
        (str(data.get("title") or ""))[:80],
        time.perf_counter() - t0,
    )
    return data
