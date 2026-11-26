"""Parse planned strokes and map their reveal phrases to the narration clock."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import accumulate
import math
import re

from app.services.audio.tts_service import Narration, normalize_word, word_weight

Point = tuple[float, float]
PathPoints = tuple[Point, ...]

_TOKEN = re.compile(r"[MLQCZER]|\d+(?:\.\d+)?")
_ARITY = {"L": 2, "Q": 4, "C": 6, "Z": 0}
_ARTICLES = {"a", "an", "the"}


@dataclass(frozen=True)
class Drawing:
    label: str
    cue: str = ""
    paths: tuple[PathPoints, ...] = ()
    position: Point | None = None
    wash: bool = False


@dataclass(frozen=True)
class Arrow:
    source: int
    target: int
    cue: str


@dataclass(frozen=True)
class Reveal:
    start: float
    end: float


def curve(points: PathPoints, steps: int = 18) -> PathPoints:
    degree = len(points) - 1
    values = []
    for index in range(steps + 1):
        time = index / steps
        weights = [math.comb(degree, i) * time**i * (1 - time)**(degree - i) for i in range(degree + 1)]
        values.append((sum(w * p[0] for w, p in zip(weights, points)), sum(w * p[1] for w, p in zip(weights, points))))
    return tuple(values)


def _coordinates(values: list[str]) -> list[float] | None:
    if any(not part[0].isdigit() for part in values):
        return None
    numbers = [float(part) for part in values]
    return numbers if all(0 <= part <= 100 for part in numbers) else None


def _shape(command: str, values: list[str]) -> PathPoints:
    numbers = _coordinates(values)
    if not numbers or len(numbers) != 4:
        return ()
    x, y, a, b = numbers
    if not a or not b:
        return ()
    if command == "R":
        return ((x, y), (x + a, y), (x + a, y + b), (x, y + b), (x, y)) if x + a <= 100 and y + b <= 100 else ()
    if not (a <= x <= 100 - a and b <= y <= 100 - b):
        return ()
    return tuple(
        (x + a * math.cos(i * math.tau / 32), y + b * math.sin(i * math.tau / 32)) for i in range(33)
    )


def read_stroke(value: object) -> PathPoints:
    if not isinstance(value, str) or len(value) > 440:
        return ()
    value = value.upper()
    tokens = _TOKEN.findall(value)
    if not 2 <= len(tokens) <= 100 or "".join(tokens) != re.sub(r"[\s,]+", "", value):
        return ()
    command, *params = tokens
    if command in ("E", "R"):
        return _shape(command, params)
    # A generated stroke sometimes uses its first segment command as the pen-down point.
    if command == "Q":
        params.insert(2, "L")
    elif command == "C":
        params.insert(2, "Q")
    origin = _coordinates(params[:2]) if command in ("M", "L", "Q", "C") else None
    if not origin or len(origin) != 2:
        return ()

    points: list[Point] = [(origin[0], origin[1])]
    cursor = 2
    while cursor < len(params):
        command = params[cursor]
        count = _ARITY.get(command)
        if count is None or cursor + count >= len(params):
            return ()
        if command == "Z":
            if cursor != len(params) - 1:
                return ()
            points.append(points[0])
            break
        values = _coordinates(params[cursor + 1:cursor + count + 1])
        if not values:
            return ()
        route = tuple(zip(values[::2], values[1::2]))
        points.extend(route if command == "L" else curve((points[-1], *route))[1:])
        cursor += 1 + count
    return tuple(points) if any(a != b for a, b in zip(points, points[1:])) else ()


def _position(value: object) -> Point | None:
    if isinstance(value, list) and len(value) == 2 and all(type(n) in (int, float) and 0 <= n <= 100 for n in value):
        return value[0], value[1]
    return None


def read_storyboard(raw: object) -> tuple[list[Drawing], list[Arrow]] | None:
    if not isinstance(raw, dict) or not isinstance(raw.get("drawings"), list):
        return None
    drawings = []
    indexes = {}
    labels = set()
    for index, row in enumerate(raw["drawings"][:4]):
        if not isinstance(row, dict) or not isinstance(row.get("label"), str):
            continue
        label = " ".join(row["label"].split())[:64]
        key = normalize_word(label)
        if not key or key in labels:
            continue
        strokes = row.get("strokes")
        paths = tuple(path for value in strokes[:10] if (path := read_stroke(value))) if isinstance(strokes, list) else ()
        cue = row.get("cue")
        indexes[index] = len(drawings)
        labels.add(key)
        drawings.append(Drawing(
            label, cue[:160] if isinstance(cue, str) else "", paths,
            _position(row.get("position")), row.get("wash") is True,
        ))

    if not drawings:
        return None
    arrows = []
    seen = set()
    connections = raw.get("arrows")
    if isinstance(connections, list):
        for row in connections[:4]:
            if not isinstance(row, dict):
                continue
            source, target, cue = row.get("from"), row.get("to"), row.get("cue")
            if type(source) is not int or type(target) is not int or source not in indexes or target not in indexes:
                continue
            pair = indexes[source], indexes[target]
            if source == target or pair in seen or not isinstance(cue, str) or not cue.strip():
                continue
            seen.add(pair)
            arrows.append(Arrow(*pair, cue[:160]))
    return drawings, arrows


class _PhraseTimes:
    def __init__(self, words: list[tuple[str, float]]):
        normalized = [(key, start) for word, start in words if (key := normalize_word(word))]
        self.words = normalized
        ends = list(accumulate(len(key) for key, _ in normalized))
        self.text = "".join(key for key, _ in normalized)
        self.ends = set(ends)
        self.starts = {end - len(word): start for end, (word, start) in zip(ends, normalized)}

    def find(self, phrase: str) -> float | None:
        key = normalize_word(phrase)
        if not key:
            return None
        for match in re.finditer(re.escape(key), self.text):
            if match.start() in self.starts and match.end() in self.ends:
                return self.starts[match.start()]
        return None

    def find_with_gaps(self, phrase: str) -> float | None:
        # Preserve cue order and require every non-article word within one short phrase.
        keys = [key for word in phrase.split() if (key := normalize_word(word)) and key not in _ARTICLES]
        if len(keys) < 2:
            return None
        for index, (first, start) in enumerate(self.words):
            if first != keys[0]:
                continue
            matched = 1
            for word, _ in self.words[index + 1:index + len(keys) + 6]:
                if word == keys[matched]:
                    matched += 1
                    if matched == len(keys):
                        return start
        return None


def reveal_schedule(
    text: str,
    narration: Narration | None,
    duration: float,
    lead: float,
    fps: int,
    drawings: list[Drawing],
    arrows: list[Arrow],
) -> tuple[list[Reveal], list[tuple[Arrow, Reveal]]]:
    lead = min(duration, max(0, lead))
    spoken = min(duration - lead, narration.duration) if narration else duration - lead
    words = text.split()
    weights = list(accumulate((word_weight(word) for word in words), initial=0.0))
    estimated = _PhraseTimes([
        (word, spoken * weight / (weights[-1] or 1)) for word, weight in zip(words, weights)
    ])
    measured = _PhraseTimes([(word, start) for start, _, word in (narration.words if narration else [])])

    def cue_time(*phrases: str) -> float | None:
        for phrase in phrases:
            start = measured.find(phrase)
            if start is None:
                start = estimated.find(phrase)
            if start is not None:
                return lead + min(spoken, max(0, start))
        return None

    # Leave one sampled frame after the reveal begins, even for a late cue.
    last_frame = max(0, (math.ceil(duration * fps - 1e-7) - 1) / fps)
    last_start = max(0, last_frame - 1 / fps)

    def reveal(start: float, length: float) -> Reveal:
        start = min(last_start, start)
        return Reveal(start, min(last_frame, start + length))

    nodes = []
    for index, drawing in enumerate(drawings):
        start = cue_time(drawing.cue, drawing.label)
        if start is None:
            start = lead + spoken * (index + 0.4) / (len(drawings) + 0.6)
        nodes.append(reveal(start, min(0.65, 0.26 + 0.055 * len(drawing.paths))))

    links = []
    for arrow in arrows:
        start = cue_time(arrow.cue)
        if start is None:
            anchor = measured.find_with_gaps(arrow.cue)
            if anchor is None:
                anchor = estimated.find_with_gaps(arrow.cue)
            if anchor is not None:
                start = lead + min(spoken, max(0, anchor))
        if start is not None:
            links.append((arrow, reveal(start, 0.34)))
    return nodes, links
