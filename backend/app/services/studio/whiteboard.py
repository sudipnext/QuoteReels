"""Render original marker-and-paper explainers as ordinary timeline video clips."""

from __future__ import annotations

import math
import re
import subprocess
import tempfile
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Iterable

from PIL import Image, ImageDraw, ImageFont

from app.services.audio.tts_service import Narration
from app.services.studio.whiteboard_story import Arrow, Drawing, DrawingReveal, Reveal, curve, read_storyboard, reveal_schedule

Point = tuple[float, float]
PathPoints = tuple[Point, ...]

FPS = 24
PAPER = "#fbf8ef"
DOT = "#e6e1d4"
INK = "#263348"
TEAL = "#12666a"
CORAL = "#ad4f35"
BLUE = "#465ba3"
FONT_FILE = Path(__file__).resolve().parents[2] / "assets" / "whiteboard" / "CaveatBrush-Regular.ttf"


def _short(text: str, limit: int) -> str:
    text = " ".join(re.sub(r"[#*_`|]", " ", text).split()).strip(" .,:;!?")
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0] + "…" if " " in text[:limit] else text[:limit - 1] + "…"


def _scene_art(storyboard: object, keywords: str, text: str) -> tuple[list[Drawing], list[Arrow]]:
    planned = read_storyboard(storyboard)
    if planned is not None:
        return planned
    labels = [
        label for part in re.split(r"[,|;]", keywords) if (label := _short(part, 27))
    ]
    return [Drawing(label) for label in labels[:3]] or [Drawing(_short(text, 27) or "Scene idea")], []


def _clamp(value: float) -> float:
    return min(1.0, max(0.0, value))


def _ease(value: float) -> float:
    value = _clamp(value)
    return value * value * (3 - 2 * value)


def _phase(progress: float, start: float, stop: float) -> float:
    if stop <= start:
        return float(progress >= start)
    return _clamp((progress - start) / (stop - start))


@lru_cache(maxsize=128)
def _font(size: int) -> ImageFont.FreeTypeFont:
    for name in (str(FONT_FILE), "DejaVuSans-Oblique.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default(size=size)


def _lines(text: str, max_width: float, font: ImageFont.FreeTypeFont) -> list[str]:
    lines: list[str] = []
    line = ""
    for word in text.split():
        next_line = f"{line} {word}" if line else word
        if line and font.getlength(next_line) > max_width:
            lines.append(line)
            line = word
        else:
            line = next_line
    return [*lines, line] if line else lines


def _title_lines(heading: str, max_width: float, ideal_size: int) -> tuple[list[str], ImageFont.FreeTypeFont]:
    for size in range(ideal_size, max(16, ideal_size // 2), -2):
        font = _font(size)
        lines = _lines(heading, max_width, font)
        if len(lines) <= 2 and all(font.getlength(line) <= max_width for line in lines):
            return lines, font
    font = _font(max(16, ideal_size // 2))
    lines = _lines(_short(heading, 35), max_width, font)
    return lines[:2], font


@dataclass(frozen=True)
class PaintedText:
    color: str
    mask: Image.Image
    x: int
    y: int

    def paint(self, image: Image.Image, progress: float) -> None:
        width = round(self.mask.width * progress)
        if width <= 0:
            return
        mask = self.mask.crop((0, 0, width, self.mask.height))
        image.paste(self.color, (self.x, self.y, self.x + width, self.y + self.mask.height), mask)


def _text(text: str, font: ImageFont.FreeTypeFont, color: str, x: float, y: float) -> PaintedText:
    left, top, right, bottom = font.getbbox(text)
    mask = Image.new("L", (max(1, right - left), max(1, bottom - top)))
    ImageDraw.Draw(mask).text((-left, -top), text, fill=255, font=font)
    return PaintedText(color, mask, round(x - mask.width / 2), round(y))


@dataclass(frozen=True)
class Stroke:
    points: PathPoints
    width: int
    color: str
    segments: tuple[float, ...]
    length: float

    @classmethod
    def from_path(cls, points: PathPoints, color: str, width: int) -> Stroke:
        segments = tuple(math.dist(a, b) for a, b in zip(points, points[1:]))
        return cls(points, width, color, segments, sum(segments))

    def paint(self, draw: ImageDraw.ImageDraw, distance: float) -> None:
        if distance <= 0:
            return
        if distance >= self.length:
            points = self.points
        else:
            partial = [self.points[0]]
            for index, segment in enumerate(self.segments):
                if distance >= segment:
                    partial.append(self.points[index + 1])
                    distance -= segment
                    continue
                a, b = self.points[index], self.points[index + 1]
                fraction = distance / segment
                partial.append((a[0] + (b[0] - a[0]) * fraction, a[1] + (b[1] - a[1]) * fraction))
                break
            points = partial
        draw.line(points, fill=self.color, width=self.width, joint="curve")
        radius = self.width / 2
        for x, y in (points[0], points[-1]):
            draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=self.color)


def _paint_sequence(draw: ImageDraw.ImageDraw, strokes: tuple[Stroke, ...], progress: float) -> None:
    remaining = progress * sum(stroke.length for stroke in strokes)
    for stroke in strokes:
        if remaining <= 0:
            break
        stroke.paint(draw, remaining)
        remaining -= stroke.length


@dataclass(frozen=True)
class Node:
    center: Point
    radius: float
    fill: str | None
    strokes: tuple[Stroke, ...]
    details: tuple[tuple[Stroke, ...], ...]
    label: PaintedText

    def paint(
        self, image: Image.Image, draw: ImageDraw.ImageDraw, progress: float, details: Iterable[float],
    ) -> None:
        if self.fill and progress > 0:
            x, y = self.center
            radius = self.radius * _ease(progress * 3)
            draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=self.fill)
        _paint_sequence(draw, self.strokes, _phase(progress, 0.02, 0.83))
        for strokes, detail in zip(self.details, details, strict=True):
            _paint_sequence(draw, strokes, _ease(detail))
        self.label.paint(image, _ease(_phase(progress, 0.24 if self.strokes else 0, 1.0)))


def _make_node(
    subject: Drawing, center: Point, radius: float, palette: tuple[str, str], label_size: int,
) -> Node:
    x, y = center
    fill, accent = palette
    all_paths = (*subject.paths, *(path for detail in subject.details for path in detail.paths))
    points = [point for path in all_paths for point in path]
    if points:
        xs, ys = zip(*points)
        left, right, top, bottom = min(xs), max(xs), min(ys), max(ys)
        origin_x, origin_y = (left + right) / 2, (top + bottom) / 2
        scale = radius * 1.74 / max(right - left, bottom - top)
    else:
        origin_x, origin_y, scale = 0, 0, 1
    def make_stroke(path: PathPoints, color: str, thick: bool = False) -> Stroke:
        return Stroke.from_path(
            tuple((x + (px - origin_x) * scale, y + (py - origin_y) * scale) for px, py in path),
            color, max(2, round(radius * (0.048 if thick else 0.042))),
        )
    strokes = tuple(make_stroke(path, INK if index == 0 else accent, index == 0) for index, path in enumerate(subject.paths))
    details = tuple(
        tuple(make_stroke(path, accent) for path in detail.paths)
        for detail in subject.details
    )
    label = _short(subject.label, 28) or "Scene idea"
    font = _font(label_size)
    while label_size > 12 and font.getlength(label) > radius * 2.4:
        label_size -= 2
        font = _font(label_size)
    label_y = y + (bottom - origin_y) * scale + radius * 0.17 if points else y - font.size * 0.35
    return Node(
        center, radius, fill if subject.wash or not all_paths else None, strokes, details,
        _text(label, font, accent, x, label_y),
    )


def _make_arrow(a: Node, b: Node, color: str) -> tuple[Stroke, ...]:
    x0, y0 = a.center
    x1, y1 = b.center
    distance = math.dist(a.center, b.center)
    unit_x, unit_y = (x1 - x0) / distance, (y1 - y0) / distance
    start = (x0 + a.radius * 1.04 * unit_x, y0 + a.radius * 1.04 * unit_y)
    end = (x1 - b.radius * 1.12 * unit_x, y1 - b.radius * 1.12 * unit_y)
    span = math.dist(start, end)
    twist = 0.16 * min(a.radius, b.radius)
    arrow = curve((
        start,
        (start[0] + unit_x * span * 0.34 + unit_y * twist, start[1] + unit_y * span * 0.34 - unit_x * twist),
        (end[0] - unit_x * span * 0.34 - unit_y * twist, end[1] - unit_y * span * 0.34 + unit_x * twist),
        end,
    ))
    tip = min(a.radius * 0.18, span * 0.44)
    ax, ay = arrow[-2]
    ex, ey = end
    length = max(math.dist(arrow[-2], end), 0.1)
    dx, dy = (ex - ax) / length, (ey - ay) / length
    head = (
        (ex - tip * dx + tip * 0.58 * dy, ey - tip * dy - tip * 0.58 * dx),
        end,
        (ex - tip * dx - tip * 0.58 * dy, ey - tip * dy + tip * 0.58 * dx),
    )
    width = max(2, round(a.radius * 0.052))
    return Stroke.from_path(arrow, color, width), Stroke.from_path(head, color, width)


class Board:
    def __init__(
        self, size: tuple[int, int], heading: str, subjects: list[Drawing], arrows: list[Arrow], index: int,
    ):
        width, height = size
        short = min(size)
        tall = height > width * 1.2
        self.paper = Image.new("RGB", size, PAPER)
        draw = ImageDraw.Draw(self.paper)
        spacing = max(15, round(short * 0.036))
        dot = max(1, round(short / 600))
        for x in range(spacing, width, spacing):
            for y in range(spacing, height, spacing):
                draw.ellipse((x - dot, y - dot, x + dot, y + dot), fill=DOT)

        ideal_size = max(28, round(short * (0.092 if tall else 0.105)))
        lines, font = _title_lines(heading, width * (0.84 if tall else 0.81), ideal_size)
        top = height * (0.145 if tall else 0.1)
        self.heading = [
            _text(line, font, INK, width / 2, top + row * font.size * 0.93)
            for row, line in enumerate(lines)
        ]
        title_bottom = max(label.y + label.mask.height for label in self.heading)
        mark_length = min(width * 0.23, max(label.mask.width for label in self.heading) * 0.48)
        middle, baseline = width / 2, title_bottom + short * 0.027
        self.underline = Stroke.from_path(
            curve(((middle - mark_length / 2, baseline + 5), (middle - mark_length / 6, baseline - 3),
                   (middle + mark_length / 5, baseline - 2), (middle + mark_length / 2, baseline))),
            CORAL, max(2, round(short * 0.006)),
        )

        count = len(subjects)
        if count == 1:
            radius = short * (0.28 if tall else 0.20)
            xs, ys = (0.5,), (0.47,)
        elif count == 4:
            radius = short * (0.11 if tall else 0.082)
            xs, ys = (0.26, 0.74, 0.26, 0.74), (0.36, 0.36, 0.57, 0.57)
        elif tall:
            radius = short * (0.175 if count == 2 else 0.12)
            ys = (0.39, 0.54) if count == 2 else (0.36, 0.49, 0.59)
            xs = (0.28, 0.72) if count == 2 else (0.27, 0.72, 0.35)
        else:
            radius = min(height * 0.127, width * (0.154 if count == 2 else 0.109))
            ys = (0.44, 0.51) if count == 2 else (0.46, 0.52, 0.45)
            xs = (0.27, 0.73) if count == 2 else (0.19, 0.5, 0.81)
        if count == 2 and not arrows:
            ys = (0.46, 0.46)
        if count == 3:
            sources = [arrow.source for arrow in arrows]
            hub = next((source for source in sources if sources.count(source) == 2), None)
            if hub is not None:
                sides = iter((0.24, 0.76))
                xs = tuple(0.5 if node == hub else next(sides) for node in range(count))
                ys = tuple(0.35 if node == hub else 0.56 for node in range(count))
        planned = [
            (0.18 + 0.64 * node.position[0] / 100, 0.32 + 0.26 * node.position[1] / 100)
            for node in subjects if node.position is not None
        ]
        if count == 2 and len(planned) == 2:
            (xa, ya), (xb, yb) = planned
            dx, dy = xb - xa, yb - ya
            separation = math.hypot(width * dx, height * dy)
            if 0 < separation < radius * 2.5:
                limits = [radius * 2.65 / separation]
                limits.extend(span / abs(delta) for span, delta in ((0.64, dx), (0.28, dy)) if delta)
                scale = min(limits)
                half_dx, half_dy = dx * scale / 2, dy * scale / 2
                planned = [(0.5 - half_dx, 0.46 - half_dy), (0.5 + half_dx, 0.46 + half_dy)]
        if len(planned) == count and all(
            math.hypot(width * (x - ox), height * (y - oy)) >= radius * 2.15
            for i, (x, y) in enumerate(planned) for ox, oy in planned[:i]
        ):
            xs, ys = zip(*planned)
        # Keep drawings below long headings and clear of the bottom caption area.
        y_shift = max(0, (baseline + radius + short * 0.03) / height - min(ys))
        palettes = (("#dceced", TEAL), ("#f5e0d3", CORAL), ("#e3e6f5", BLUE))
        self.nodes = [
            _make_node(subject, (width * x, height * min(0.61, y + y_shift)), radius,
                       palettes[(index + slot) % len(palettes)], max(16, round(short * (0.055 if count == 2 else 0.049))))
            for slot, (subject, x, y) in enumerate(zip(subjects, xs, ys))
        ]
        self.arrows = [_make_arrow(self.nodes[arrow.source], self.nodes[arrow.target], INK) for arrow in arrows]

    def windows(self, node_reveals: list[DrawingReveal], arrow_reveals: list[Reveal]) -> list[Reveal | None]:
        heading = [Reveal(row * 0.055, 0.4 + row * 0.055) for row in range(len(self.heading))]
        nodes = [window for node in node_reveals for window in (node.base, *node.details)]
        return [*heading, Reveal(0.26, 0.5), *arrow_reveals, *nodes]

    def frame(self, progress: tuple[float, ...]) -> Image.Image:
        image = self.paper.copy()
        draw = ImageDraw.Draw(image)
        state = iter(progress)
        for label in self.heading:
            label.paint(image, _ease(next(state)))
        self.underline.paint(draw, _ease(next(state)) * self.underline.length)
        for arrow in self.arrows:
            _paint_sequence(draw, arrow, _ease(next(state)))
        for node in self.nodes:
            node.paint(image, draw, next(state), (next(state) for _ in node.details))
        return image


def _encode(
    destination: Path, size: tuple[int, int], frames: Iterable[bytes], hold: int, duration: float,
) -> None:
    width, height = size
    command = [
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "rawvideo", "-pixel_format", "rgb24", "-video_size", f"{width}x{height}", "-framerate", str(FPS),
        "-i", "pipe:0", "-an", "-filter_threads", "1",
        "-vf", f"tpad=stop_mode=clone:stop={hold}", "-c:v", "libx264", "-threads", "1", "-preset", "veryfast",
        "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(destination),
    ]
    with tempfile.TemporaryFile() as errors:
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stderr=errors)
        try:
            assert process.stdin is not None
            try:
                for frame in frames:
                    process.stdin.write(frame)
                process.stdin.close()
            except BrokenPipeError:
                pass
            if process.wait(timeout=max(30, duration * 2)):
                errors.seek(0)
                reason = errors.read().decode(errors="replace").strip()
                raise RuntimeError(f"Could not encode the whiteboard clip: {reason[:400]}")
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()


def render_whiteboard_scene(
    destination: Path, *, title: str, visual_keywords: str, text: str, duration: float, width: int, height: int, index: int,
    storyboard: object = None, narration: Narration | None = None, lead: float = 0,
) -> float:
    """Cue drawings, details and arrows to the scene-local narration."""
    if not math.isfinite(duration) or duration <= 0 or min(width, height) <= 0:
        raise ValueError("Whiteboard scene requires a positive duration and frame size")
    destination.parent.mkdir(parents=True, exist_ok=True)
    scale = min(1, 720 / min(width, height), 1280 / max(width, height))
    size = max(2, round(width * scale / 2) * 2), max(2, round(height * scale / 2) * 2)
    drawings, arrows = _scene_art(storyboard, visual_keywords, text)
    nodes, links = reveal_schedule(text, narration, duration, lead, FPS, drawings, arrows)
    heading = _short(title, 54) or _short(visual_keywords, 44) or _short(text, 46) or "Connect the ideas"
    board = Board(size, heading, drawings, [arrow for arrow, _ in links], index)
    windows = board.windows(nodes, [window for _, window in links])
    total_frames = max(1, math.ceil(duration * FPS - 1e-7))
    moving_frames = min(total_frames, math.ceil(max(window.end for window in windows if window) * FPS) + 1)

    def frame_state(frame: int) -> tuple[float, ...]:
        return tuple(_phase(frame / FPS, window.start, window.end) if window else 0.0 for window in windows)

    def animated() -> Iterable[bytes]:
        last = ()
        pixels = b""
        for frame in range(moving_frames):
            state = frame_state(frame)
            if state != last:
                pixels = board.frame(state).tobytes()
                last = state
            yield pixels

    poster = destination.with_suffix(".jpg")
    try:
        _encode(destination, size, animated(), total_frames - moving_frames, duration)
        board.frame(frame_state(total_frames - 1)).save(poster, "JPEG", quality=91, subsampling=0)
    except Exception:
        destination.unlink(missing_ok=True)
        poster.unlink(missing_ok=True)
        raise
    return total_frames / FPS
