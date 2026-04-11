"""Render a StudioProjectModel to 1080×1920 MP4 (MoviePy, no stretch)."""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import List, Optional

from moviepy import (
    AudioFileClip,
    ColorClip,
    CompositeAudioClip,
    CompositeVideoClip,
    TextClip,
    VideoFileClip,
    concatenate_audioclips,
    concatenate_videoclips,
)
from moviepy.audio.fx import AudioFadeIn, AudioFadeOut, AudioLoop, MultiplyVolume
from moviepy.video.fx import FadeIn, FadeOut, Rotate

from app.core.settings import Settings
from app.domain.studio.schema import StudioProjectModel
from app.infrastructure.storage.local import StudioStorage
from app.services.video.processing import crop_resize_vertical

logger = logging.getLogger(__name__)

DEFAULT_FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def _font_path(settings: Settings) -> str:
    if settings.studio_export_font_path:
        p = Path(settings.studio_export_font_path)
        if p.is_file():
            return str(p)
    p = Path(DEFAULT_FONT)
    if p.is_file():
        return str(p)
    return "Arial"


def _build_scene_video(
    root: Path,
    scene,
    target: tuple[int, int],
    fps: int,
    timeline_duration: Optional[float] = None,
) -> VideoFileClip:
    w, h = target
    dur = float(timeline_duration if timeline_duration is not None else scene.duration_sec)
    if scene.video_file:
        src = root / scene.video_file
        if src.is_file():
            clip = VideoFileClip(str(src), audio=False)
            clip = crop_resize_vertical(clip, target)
            if clip.duration < dur:
                reps = int(dur / clip.duration) + 2
                clip = concatenate_videoclips([clip] * reps).subclipped(0, dur)
            else:
                clip = clip.subclipped(0, dur)
            return clip.with_fps(fps)

    return ColorClip(size=(w, h), color=(24, 24, 32), duration=dur).with_fps(fps)


def _text_clip(layer, fps: int, video_duration: float, font: str) -> TextClip:
    start = max(0.0, float(layer.start))
    end = min(float(layer.end), float(video_duration))
    if end <= start:
        end = min(video_duration, start + 0.5)
    dur = max(0.2, end - start)
    txt = (layer.text or " ").replace("\r", " ")
    sw = int(layer.strokeWidth) if layer.strokeWidth else 0
    if sw > 0 and not layer.stroke:
        sw = 0
    text_kwargs = dict(
        text=txt,
        font=font,
        font_size=int(layer.fontSize),
        color=layer.fill,
        method="caption",
        size=(min(int(layer.width), 1040), None),
        text_align="center",
    )
    if sw > 0:
        text_kwargs["stroke_color"] = layer.stroke
        text_kwargs["stroke_width"] = sw
    tc = (
        TextClip(**text_kwargs)
        .with_start(start)
        .with_duration(dur)
        .with_position((int(layer.x), int(layer.y)))
        .with_fps(fps)
    )
    rot = float(layer.rotation or 0.0)
    if abs(rot) > 0.01:
        tc = tc.with_effects([Rotate(rot)])
    anim = layer.animation or "none"
    if anim == "fade":
        tc = tc.with_effects([FadeIn(0.25), FadeOut(0.25)])
    elif anim in ("slide", "pop"):
        tc = tc.with_effects([FadeIn(0.12)])
    return tc


def export_studio_mp4(
    project: StudioProjectModel,
    storage: StudioStorage,
    settings: Settings,
    output_name: Optional[str] = None,
) -> Path:
    root = storage.project_dir(project.id)
    if not root.is_dir():
        raise FileNotFoundError(str(root))

    target = (project.width, project.height)
    fps = int(project.fps or 30)
    font = _font_path(settings)
    export_t0 = time.perf_counter()
    logger.info(
        "Export: start project_id=%s scenes=%d target=%sx%s fps=%d font=%s",
        project.id,
        len(project.scenes),
        target[0],
        target[1],
        fps,
        font,
    )

    audio_durs: list[float] = []
    for sc in project.scenes:
        ad = 0.0
        if sc.audio_file:
            ap = root / sc.audio_file
            if ap.is_file():
                ac = AudioFileClip(str(ap))
                try:
                    ad = float(ac.duration)
                finally:
                    try:
                        ac.close()
                    except Exception:
                        pass
        audio_durs.append(ad)

    v_clips: List[VideoFileClip] = []
    for i, sc in enumerate(project.scenes):
        eff = max(float(sc.duration_sec), audio_durs[i])
        clip = _build_scene_video(root, sc, target, fps, timeline_duration=eff)
        if sc.transition == "fade" and i > 0:
            clip = clip.with_effects([FadeIn(0.35)])
        if sc.transition == "fade" and i < len(project.scenes) - 1:
            clip = clip.with_effects([FadeOut(0.25)])
        v_clips.append(clip)

    logger.info("Export: built %d scene video clips in %.2fs", len(v_clips), time.perf_counter() - export_t0)
    video = concatenate_videoclips(v_clips, method="compose")
    total_dur = float(video.duration)

    text_layers_sorted = sorted(project.textLayers, key=lambda L: L.zIndex)
    t_clips = [_text_clip(L, fps, total_dur, font) for L in text_layers_sorted]
    final_v = CompositeVideoClip([video, *t_clips], size=target)
    logger.info(
        "Export: composite video dur=%.2fs text_layers=%d",
        total_dur,
        len(t_clips),
    )

    audio_segments = []
    for i, sc in enumerate(project.scenes):
        if not sc.audio_file:
            continue
        ap = root / sc.audio_file
        if not ap.is_file():
            continue
        a = AudioFileClip(str(ap))
        need = max(float(sc.duration_sec), audio_durs[i], float(a.duration))
        if a.duration < need - 1e-3:
            a = a.with_effects([AudioLoop(duration=need)])
        elif a.duration > need + 1e-3:
            a = a.subclipped(0, need)
        audio_segments.append(a)

    if not audio_segments:
        mixed = None
    else:
        voice = concatenate_audioclips(audio_segments)
        vv = max(0.0, min(1.0, float(project.audio.voiceVolume)))
        mv = max(0.0, min(1.0, float(project.audio.musicVolume)))
        voice = voice.with_effects(
            [
                MultiplyVolume(vv),
                AudioFadeIn(project.audio.fadeInSec),
                AudioFadeOut(project.audio.fadeOutSec),
            ]
        )
        mixed = voice
        if project.audio.music_file:
            mp = root / project.audio.music_file
            if mp.is_file():
                music = AudioFileClip(str(mp))
                if music.duration < total_dur:
                    music = music.with_effects([AudioLoop(duration=total_dur)])
                else:
                    music = music.subclipped(0, total_dur)
                music = music.with_effects(
                    [
                        MultiplyVolume(mv),
                        AudioFadeIn(project.audio.fadeInSec),
                        AudioFadeOut(project.audio.fadeOutSec),
                    ]
                )
                mixed = CompositeAudioClip([voice, music])

    if mixed is not None:
        final_v = final_v.with_audio(mixed)

    out = root / (output_name or f"export_{int(time.time())}.mp4")
    enc_t0 = time.perf_counter()
    logger.info(
        "Export: ffmpeg write start -> %s codec=%s preset=%s audio=%s",
        out.name,
        settings.studio_export_codec,
        settings.studio_export_preset,
        mixed is not None,
    )
    final_v.write_videofile(
        str(out),
        fps=fps,
        codec=settings.studio_export_codec,
        audio=mixed is not None,
        audio_codec="aac" if mixed is not None else None,
        preset=settings.studio_export_preset,
        threads=settings.studio_export_threads,
    )
    logger.info("Export: ffmpeg write done in %.2fs", time.perf_counter() - enc_t0)

    for c in v_clips + t_clips:
        try:
            c.close()
        except Exception:
            pass
    try:
        video.close()
        final_v.close()
    except Exception:
        pass

    logger.info(
        "Export: complete path=%s total_elapsed=%.2fs",
        out,
        time.perf_counter() - export_t0,
    )
    return out
