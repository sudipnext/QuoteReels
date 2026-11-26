"""Encode reframed scenes and captions directly with FFmpeg."""

from __future__ import annotations

import logging
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory
import textwrap
import uuid

from PIL import ImageFont

from app.core.settings import Settings
from app.domain.studio.schema import SceneModel, StudioProjectModel, TextLayerModel
from app.infrastructure.ffmpeg.runner import media_duration, run_ffmpeg
from app.infrastructure.storage.local import StudioStorage

logger = logging.getLogger(__name__)
_HEX = re.compile(r"^#([0-9a-f]{6})$", re.I)


def _ass_color(value: str, default: str = "ffffff") -> str:
    match = _HEX.fullmatch(value)
    rgb = match[1] if match else default
    return f"&H{rgb[4:6]}{rgb[2:4]}{rgb[:2]}&"


def _ass_time(seconds: float) -> str:
    centiseconds = round(max(0, seconds) * 100)
    minutes, centiseconds = divmod(centiseconds, 6000)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{centiseconds / 100:05.2f}"


def _ass_dialogue(layer: TextLayerModel, start: float, end: float, width: int, height: int) -> str:
    font_size = min(max(10, layer.fontSize), width // 4)
    x = min(width, max(0, layer.x + layer.width / 2))
    y = min(height, max(0, layer.y))
    color = _ass_color(layer.fill)
    outline = _ass_color(layer.stroke, "000000")
    stroke = min(12, max(0, layer.strokeWidth))
    bold = layer.style == "bold"
    duration_ms = round((end - start) * 1000)
    tags = f"\\an8\\pos({x:.2f},{y:.2f})\\fs{font_size}\\1c{color}\\3c{outline}\\bord{stroke}\\q2"
    if bold:
        tags += "\\fscx105\\fscy105"
    if layer.rotation:
        tags += f"\\frz{-layer.rotation:.2f}"
    if layer.animation == "fade":
        fade = min(160, duration_ms // 3)
        tags += f"\\fad({fade},{fade})"
    elif layer.animation == "pop":
        tags += f"\\fscx88\\fscy88\\t(0,{min(180, duration_ms)},\\fscx100\\fscy100)"
    elif layer.animation == "slide":
        tags = tags.replace(
            f"\\pos({x:.2f},{y:.2f})",
            f"\\move({x:.2f},{y + font_size * 0.6:.2f},{x:.2f},{y:.2f},0,{min(230, duration_ms)})",
        )

    columns = max(4, round(min(layer.width, width) / (font_size * 0.66)))
    text = layer.text.upper() if bold else layer.text
    lines = [
        line for paragraph in text.splitlines()
        for line in (textwrap.wrap(paragraph, columns, break_on_hyphens=False) or [""])
    ]
    escaped = [
        line.replace("\\", "\\\u200b").replace("{", r"\{").replace("}", r"\}")
        for line in lines
    ]
    caption = r"\N".join(escaped)
    style = "Boxed" if layer.style == "boxed" else "Default"
    if style == "Boxed":
        tags += f"\\3c&H1b1615&\\3a&H20&\\bord{max(4, round(font_size * 0.17))}\\shad0"
    return f"Dialogue: {max(0, layer.zIndex)},{_ass_time(start)},{_ass_time(end)},{style},,0,0,0,,{{{tags}}}{caption}"


def _write_captions(
    file: Path, project: StudioProjectModel, scene: SceneModel, start: float, duration: float, font: str,
) -> bool:
    if not project.captions_enabled:
        return False
    entries = []
    for layer in project.textLayers:
        if not layer.text.strip() or (layer.scene_id and layer.scene_id != scene.id):
            continue
        layer_start = max(0.0, layer.start - start)
        layer_end = min(duration, layer.end - start)
        if layer_end - layer_start > 0.01:
            entries.append(_ass_dialogue(layer, layer_start, layer_end, project.width, project.height))
    if not entries:
        return False
    file.write_text(
        f"""[Script Info]
ScriptType: v4.00+
PlayResX: {project.width}
PlayResY: {project.height}
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font},52,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,4,2,8,0,0,0,1
Style: Boxed,{font},52,&H00FFFFFF,&H00FFFFFF,&H201B1615,&H201B1615,-1,0,0,0,100,100,0,0,3,8,0,8,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""" + "\n".join(entries) + "\n", encoding="utf-8",
    )
    return True


def _frame_filter(scene: SceneModel, width: int, height: int) -> str:
    framing = scene.framing
    base = "scale=w='max(2,trunc(iw*sar/2)*2)':h=ih,setsar=1"
    if framing.mode == "fit":
        factor = f"min({width}/iw,{height}/ih)*{min(1, framing.zoom):.4f}"
        return (
            f"{base},scale=w='max(2,trunc(iw*{factor}/2)*2)':h='max(2,trunc(ih*{factor}/2)*2)',"
            f"pad={width}:{height}:(ow-iw)*{framing.x:.4f}:(oh-ih)*{framing.y:.4f}:color=0x101115"
        )
    factor = f"max({width}/iw,{height}/ih)*{max(1, framing.zoom):.4f}"
    return (
        f"{base},scale=w='ceil(iw*{factor}/2)*2':h='ceil(ih*{factor}/2)*2',"
        f"crop={width}:{height}:(iw-ow)*{framing.x:.4f}:(ih-oh)*{framing.y:.4f}"
    )


def _media(root: Path, filename: str | None) -> Path | None:
    if filename:
        path = (root / filename).resolve()
        if path.parent == root and path.is_file():
            return path
    return None


def _volume(value: float) -> float:
    return max(0.0, min(1.0, value))


def export_studio_mp4(
    project: StudioProjectModel, storage: StudioStorage, settings: Settings,
    output_name: str | None = None, quality: str = "full",
) -> Path:
    root = storage.project_dir(project.id).resolve()
    if not root.is_dir() or not project.scenes:
        raise ValueError("The project has no scenes to export.")
    ratio = min(1, 720 / min(project.width, project.height)) if quality == "hd" else 1
    width = round(project.width * ratio / 2) * 2
    height = round(project.height * ratio / 2) * 2
    fps = project.fps
    name = output_name or f"reel_{uuid.uuid4().hex[:12]}.mp4"

    with TemporaryDirectory(prefix=".render_", dir=root) as folder:
        work = Path(folder)
        font = "DejaVu Sans"
        font_clause = ""
        if settings.studio_export_font_path:
            custom = Path(settings.studio_export_font_path)
            if custom.is_file():
                try:
                    font = ImageFont.truetype(str(custom), 16).getname()[0].replace(",", "").replace("\n", "")
                    (work / "fonts").mkdir()
                    shutil.copyfile(custom, work / "fonts" / f"custom{custom.suffix}")
                    font_clause = ":fontsdir=fonts"
                except OSError:
                    font = "DejaVu Sans"
                    logger.warning("Could not load the configured caption font")
        timeline = []
        cursor = 0.0
        previous_frame = 0
        for index, scene in enumerate(project.scenes):
            next_frame = round((cursor + scene.duration_sec) * fps)
            duration = (next_frame - previous_frame) / fps
            source = _media(root, scene.video_file)
            voice = _media(root, scene.audio_file)
            if source:
                offset = scene.trim_start_sec
                if offset:
                    offset %= scene.video_duration_sec or media_duration(source, "video")
                inputs = ["-stream_loop", "-1", "-ss", f"{offset:.6f}", "-threads", "2", "-i", str(source)]
                filters = _frame_filter(scene, width, height)
            else:
                inputs = ["-f", "lavfi", "-i", f"color=c=0x141820:s={width}x{height}:r={fps}"]
                filters = "null"
            if voice:
                inputs += ["-i", str(voice)]
            else:
                inputs += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
            audio_filters = []
            if voice and scene.audio_offset_sec is not None and scene.tts_duration_sec > 0:
                audio_filters.extend((
                    f"atrim=start={scene.audio_offset_sec:.8f}:duration={scene.tts_duration_sec:.8f}",
                    "asetpts=PTS-STARTPTS",
                ))
            if voice and scene.audio_delay_sec > 0:
                audio_filters.append(f"adelay={round(scene.audio_delay_sec * 1000)}:all=1")
            audio_filter = ",".join([*audio_filters, "apad"])
            filters += f",fps={fps},setsar=1"
            if scene.transition == "fade":
                fade = min(0.22, duration / 3)
                if index:
                    filters += f",fade=t=in:st=0:d={fade:.4f}"
                if index < len(project.scenes) - 1:
                    filters += f",fade=t=out:st={duration - fade:.4f}:d={fade:.4f}"
            if _write_captions(work / "captions.ass", project, scene, cursor, duration, font):
                filters += f",ass=captions.ass{font_clause}"
            filename = f"scene_{index:02d}.mp4"
            run_ffmpeg([
                "-filter_threads", "2", *inputs, "-map", "0:v:0", "-map", "1:a:0",
                "-vf", filters, "-af", audio_filter, "-ar", "48000", "-ac", "2",
                "-t", f"{duration:.7f}", "-c:v", settings.studio_export_codec,
                "-threads", str(settings.studio_export_threads), "-preset", settings.studio_export_preset,
                "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "alac", filename,
            ], cwd=work)
            timeline.append(f"file '{filename}'\nduration {duration:.7f}")
            cursor += scene.duration_sec
            previous_frame = next_frame

        total = previous_frame / fps
        (work / "timeline.txt").write_text("\n".join(timeline) + "\n", encoding="utf-8")
        args = ["-f", "concat", "-safe", "1", "-i", "timeline.txt"]
        music = _media(root, project.audio.music_file)

        def fades() -> str:
            fade_in = min(total / 2, max(0, project.audio.fadeInSec))
            fade_out = min(total / 2, max(0, project.audio.fadeOutSec))
            return (
                (f",afade=t=in:d={fade_in:.4f}" if fade_in else "")
                + (f",afade=t=out:st={total - fade_out:.4f}:d={fade_out:.4f}" if fade_out else "")
            )

        voice_filter = f"[0:a]volume={_volume(project.audio.voiceVolume):.4f}{fades()}[voice]"
        if music:
            args += ["-stream_loop", "-1", "-i", str(music)]
            audio_filter = (
                f"{voice_filter};[1:a]volume={_volume(project.audio.musicVolume):.4f}{fades()}[music];"
                "[voice][music]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95:level=false[out]"
            )
            final_audio = "[out]"
        else:
            audio_filter, final_audio = voice_filter, "[voice]"
        run_ffmpeg([
            *args, "-filter_complex", audio_filter, "-map", "0:v:0", "-map", final_audio,
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-t", f"{total:.7f}",
            "-movflags", "+faststart", "out.mp4",
        ], cwd=work)
        out = root / name
        (work / "out.mp4").replace(out)
    logger.info("Studio export complete project=%s file=%s", project.id, out.name)
    return out
