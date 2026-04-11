"""LLM-backed structured reel script → scenes (hook / body / CTA)."""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any

from app.infrastructure.llm.gemini import GeminiAPI, GeminiAPIError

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
) -> dict[str, Any]:
    """
    Returns a dict with keys: title, hook, body, cta, scenes (list).
    Each scene: id, phase, overlay, voiceover, visual_keywords, duration_sec,
    transition, highlight_words (optional), text_anchor_x/y (optional 0–1 anchors).
    """
    t0 = time.perf_counter()
    logger.info(
        "Reel script: calling LLM prompt_chars=%d tone=%s",
        len(prompt or ""),
        tone,
    )
    system = f"""You write short vertical video (TikTok/Reels) scripts. Tone: {tone}.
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
      "overlay": "optional short label (legacy); on-screen captions use voiceover",
      "voiceover": "exact words the narrator speaks; same text is shown as bottom subtitles",
      "visual_keywords": "2-5 english words for stock video search",
      "duration_sec": 3.0,
      "transition": "cut|fade|zoom",
      "highlight_words": ["optional", "keywords"],
      "text_anchor_x": 0.5,
      "text_anchor_y": 0.22
    }}
  ]
}}
Rules:
- Total scenes: 4–8. Total duration: sum(duration_sec) must match the user's target when provided; otherwise aim for 18–35 seconds total.
- hook phase: 1–2 scenes, body: 2–5, cta: 1 scene.
- voiceover is the single source for TTS and on-screen subtitles (readable lines, ~1–3 sentences per scene).
- visual_keywords: concrete visuals (e.g. "city sunrise runner", "ocean waves").
- text_anchor_* are relative 0–1 positions for suggested text placement (y: 0 top).
- Use valid JSON only."""

    dur_hint = ""
    if target_duration_sec and target_duration_sec > 0:
        dur_hint = (
            f"\nHard constraint: scene duration_sec values should sum to about "
            f"{float(target_duration_sec):.1f} seconds (within ~10%). Adjust per-scene pacing.\n"
        )
    user = f"Topic / brief:\n{prompt.strip()}{dur_hint}"
    api = GeminiAPI()
    raw = api.analyze_content(system + "\n\n" + user)
    data = _extract_json_object(raw)
    if "scenes" not in data or not isinstance(data["scenes"], list):
        raise GeminiAPIError("Model JSON missing 'scenes' array")
    scenes = data["scenes"]
    logger.info(
        "Reel script: parsed JSON scenes=%d title=%r in %.2fs",
        len(scenes) if isinstance(scenes, list) else 0,
        (str(data.get("title") or ""))[:80],
        time.perf_counter() - t0,
    )
    return data
