"""Split ready-to-read scripts and infer practical stock queries without an LLM."""

from __future__ import annotations

from collections import Counter
import re

_SENTENCES = re.compile(r"(?<=[.!?])\s+|\n+")
_SUBJECTS = (
    ("coffee morning", "coffee|wake|morning|sunrise|breakfast|kettle"),
    ("hiking mountains", "trail|mountain|climb|summit|hike|hiking"),
    ("ocean waves", "ocean|sea|coast|wave|waves|beach"),
    ("forest sunlight", "forest|trees|nature|woods|leaves"),
    ("rainy window", "rain|rainy|storm|weather"),
    ("city walking", "city|street|crowd|traffic|commute"),
    ("running training", "run|runner|running|workout|train|fitness"),
    ("writing journal", "write|writing|journal|notes|plan|planning|habit|routine"),
    ("working desk", "work|desk|focus|study|office|productivity"),
    ("cooking kitchen", "cook|cooking|food|kitchen|recipe"),
    ("friends talking", "friend|friends|together|relationship|conversation"),
    ("person walking", "walk|walking|steps|progress|start|begin|journey|move|keep"),
    ("calm landscape", "peace|calm|quiet|slow|breathe|rest|fear|believe|dream"),
)
_STOP = frozenset(
    "the and that this with then your what when from they only like have just more some about every other also "
    "will would could should into there their them where while make most been being those these than enough today don't doesn't "
    "does can't each never always really because after before need still much even something want without".split()
)


def visual_query(text: str, fallback: str = "") -> str:
    words = re.findall(r"[^\W\d_]+", text.casefold())
    scores = [(sum(word in terms.split("|") for word in words), query) for query, terms in _SUBJECTS]
    score, query = max(scores, key=lambda item: item[0])
    if score:
        return query
    if fallback:
        return fallback
    content = Counter(word for word in words if len(word) > 3 and word not in _STOP)
    return " ".join(word for word, _ in content.most_common(2)) or "calm landscape"


def script_from_text(text: str, visual_hint: str = "") -> dict:
    paragraphs = [part.strip() for part in _SENTENCES.split(text.strip()) if part.strip()]
    if not paragraphs:
        paragraphs = [text.strip()]
    word_count = len(text.split())
    scene_limit = min(16, max(1, round(word_count / 13)))
    beat_size = max(16, (word_count + scene_limit - 1) // scene_limit + 4)
    beats: list[str] = []
    for paragraph in paragraphs:
        words = paragraph.split()
        if beats and len((beats[-1] + " " + paragraph).split()) <= beat_size:
            beats[-1] += " " + paragraph
            continue
        for offset in range(0, len(words), beat_size):
            beats.append(" ".join(words[offset:offset + beat_size]))
    if len(beats) > 20:
        beats = [*beats[:19], " ".join(beats[19:])]
    fallback = visual_query(text)
    scenes = [
        {
            "id": f"s{i + 1}",
            "phase": "hook" if i == 0 else "body",
            "voiceover": beat,
            "visual_keywords": visual_hint or visual_query(beat, fallback),
            "duration_sec": max(2.0, len(beat.split()) / 2.7 + 0.2),
            "transition": "cut",
        }
        for i, beat in enumerate(beats)
    ]
    title_words = paragraphs[0].split()
    title = " ".join(title_words[:8]).rstrip(".,!?;:")
    if len(title_words) > 8:
        title += "…"
    return {"title": title[:120], "hook": beats[0], "body": " ".join(beats[1:]), "scenes": scenes}
