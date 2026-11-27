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
        ending_rule = (
            "Finish with the result or a concrete takeaway. Include a call to action only if requested. "
            "Every scene must have spoken narration in voiceover. Omit unused scenes and silent outro cards."
        )
        scene_rule = (
            "Honor a requested scene count. Otherwise cut to a fresh board at each major step, usually every 3–6 seconds. "
            "For a longer explainer, use more scenes rather than a long monologue on one board, up to 20 scenes."
        )
        whiteboard_field = """      "whiteboard": {
        "drawings": [
          {"label": "Battery", "cue": "battery", "position": [50, 50],
           "strokes": ["R 18 33 60 34", "R 78 43 6 14"],
           "details": [{"cue": "charge builds", "strokes": ["R 24 39 12 22", "R 40 39 12 22", "R 56 39 12 22"]}]}
        ],
        "arrows": []
      },
"""
        visual_field = "short summary of the scene's drawings"
        visual_rule = """Plan the explanation and the drawing together. Show what changes, how it works, or what the viewer should compare. Keep a specific example or result where it helps explain why.
- Give the viewer a meaningful new visual about every 2 seconds during speech. Start drawing in the opening words. Spread cues across the narration, including a late cue in a longer scene. For a scene longer than 4 seconds, use at least two distinct reveals. A reveal can be a new drawing or a substantive change to an existing one.
- Use 1–4 drawings. A scene may be a cutaway, graph, comparison, demonstration, or independent objects. Put physically connected parts in one drawing so they can share geometry. For example, draw a tank and pipe together so the pipe actually meets the tank. Use separate drawings for subjects that should stand apart. Optional position [x,y] is 0–100 across the board. Use "wash": true only to highlight a focal drawing.
- Put the outline or initial state in "strokes", then add "details" for later states or features of the same drawing. Examples include adding water inside a marked glass, filling a gauge, drawing data on axes, or exposing the layers of a cutaway. Use the same local coordinates for the base drawing and all its details so the strokes line up. Use 2–6 original strokes for the base and 1–4 per detail group. Leave details out when separate drawings show the explanation more clearly.
- Coordinates are absolute 0–100 with 0,0 at top left. Every path starts with M x y and then uses L x y, Q cx cy x y, C cx1 cy1 cx2 cy2 x y or Z. An ellipse can instead be E cx cy rx ry, and a rectangle R x y width height. Keep geometry inside 10–90 and use short, readable stroke strings.
- Each drawing and detail group must use a short, unique cue copied verbatim from the words spoken when that element matters. Give later details later cues. The battery in the schema is only an example of how layers fit together. Invent geometry specific to this brief.
- Arrows are optional. Only use an arrow when it clarifies direction, transfer, or cause. Each arrow is {"from":0,"to":1,"cue":"exact spoken relationship phrase"} with zero-based drawing indices. Leave arrows empty when they add nothing."""
    else:
        overlay_field = ""
        ending_rule = "Use a clear opening hook, a short progression, and a natural ending. Use a call to action only when it suits the brief."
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
- {ending_rule}
- {visual_rule}
- Use the requested length, or aim for 18–30 seconds by default.
- Use valid JSON only."""

    dur_hint = ""
    if target_duration_sec and target_duration_sec > 0:
        dur_hint = (
            f"\nHard constraint: scene duration_sec values should sum to about "
            f"{float(target_duration_sec):.1f} seconds (within ~10%). Adjust per-scene pacing.\n"
        )
        if video_mode == "whiteboard":
            dur_hint += (
                f"Keep the combined scene voiceovers to {round(target_duration_sec * 2.2)}–"
                f"{round(target_duration_sec * 2.5)} words. Count the spoken words across all scenes.\n"
            )
    user = f"Topic / brief:\n{prompt.strip()}{dur_hint}"
    api = TextModelClient()
    raw = api.analyze_content(
        system + "\n\n" + user, json_mode=True,
        max_tokens=9000 if video_mode == "whiteboard" else 1800,
        response_timeout=40 if video_mode == "whiteboard" else 18,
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
