"""Build and persist Studio reel projects."""

from __future__ import annotations

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import logging
from pathlib import Path
import shutil
import tempfile
from threading import Lock
from time import monotonic
import uuid

from app.core.config import Config
from app.core.settings import REPO_ROOT, Settings
from app.domain.studio.enums import KittenModelId, KittenVoice, TtsProvider, VoiceStyle
from app.domain.studio.schema import (
    AudioMixModel, SceneModel, ScriptHookBodyCta, StockProvider, StudioFormat, StudioProjectModel, VideoMode,
)
from app.infrastructure.ffmpeg.runner import run_ffmpeg
from app.infrastructure.storage.local import StudioStorage
from app.infrastructure.tts.kokoro import DEFAULT_VOICE, installed_voices
from app.services.audio.tts_service import EDGE_VOICES, Narration, synthesize_continuous_narration, synthesize_scene_audio
from app.services.script.ai_service import generate_reel_script
from app.services.script.local_script import script_from_text
from app.services.studio.captions import scene_captions
from app.services.studio.stock_assets import attach_stock

logger = logging.getLogger(__name__)
STUDIO_FPS = 30
FORMATS = {"vertical": (1080, 1920), "square": (1080, 1080), "landscape": (1920, 1080)}
EXAMPLE = (
    "The trail looks different when you stop rushing. "
    "Take a breath at the edge of the water. "
    "The view was never the only reason to go."
)
_WHITEBOARD_STEPS = (
    ("The two-minute rule", "clock, checklist", "If a task takes less than two minutes, do it now."),
    ("Make it smaller", "book, notes", "For a bigger task, make the first step small. Open a page and write one line."),
    ("Build momentum", "steps, growth chart", "Each small action makes the next one easier."),
)
WHITEBOARD_EXAMPLE = " ".join(text for _, _, text in _WHITEBOARD_STEPS)


def project_format(project: StudioProjectModel) -> str:
    if project.width == project.height:
        return "square"
    return "vertical" if project.width < project.height else "landscape"


def piper_model_path(settings: Settings) -> str | None:
    if not settings.piper_model_path:
        return None
    path = Path(settings.piper_model_path)
    return str(path if path.is_absolute() else REPO_ROOT / path)


def _plan(
    text: str, mode: str, tone: str, target: float | None, hint: str, video_mode: VideoMode,
) -> tuple[dict, str]:
    if mode == "idea" and Config.text_model_key():
        try:
            prompt = text if not hint else f"{text}\nPreferred visuals: {hint}"
            raw = generate_reel_script(prompt, tone, target_duration_sec=target, video_mode=video_mode)
            scenes = [
                scene for scene in raw["scenes"]
                if isinstance(scene, dict) and str(scene.get("voiceover") or "").strip()
            ]
            if scenes and (video_mode == "whiteboard" or len(scenes) == len(raw["scenes"])):
                return {**raw, "scenes": scenes}, ""
        except Exception as exc:
            logger.warning("Idea writing failed: %s", type(exc).__name__)
    if mode == "idea":
        message = "Idea writing was unavailable, so this reel uses your text as the script."
    else:
        message = ""
    return script_from_text(text, hint), message


def _whiteboard_example_plan() -> dict:
    return {
        "title": "The two-minute rule",
        "hook": _WHITEBOARD_STEPS[0][2],
        "body": " ".join(step[2] for step in _WHITEBOARD_STEPS[1:]),
        "scenes": [
            {"overlay": heading, "visual_keywords": subjects, "voiceover": text, "duration_sec": len(text.split()) / 2.4}
            for heading, subjects, text in _WHITEBOARD_STEPS
        ],
    }


def _scene_model(raw: dict, index: int) -> SceneModel:
    try:
        duration = max(0.8, min(45, float(raw.get("duration_sec") or 4)))
    except (TypeError, ValueError):
        duration = 4
    phase = raw.get("phase")
    transition = raw.get("transition")
    return SceneModel(
        id=f"s{index + 1}",
        phase=phase if phase in ("hook", "body", "cta") else "",
        overlay=str(raw.get("overlay") or "")[:200],
        voiceover=str(raw.get("voiceover") or "").strip()[:4000],
        visual_keywords=str(raw.get("visual_keywords") or "")[:100].strip(),
        duration_sec=duration, transition=transition if transition in ("cut", "fade") else "cut",
    )


def _reuse_matching_clips(scenes: list[SceneModel], clips: list[dict]) -> list[dict]:
    available = {
        scene.visual_keywords.casefold(): clip
        for scene, clip in zip(scenes, clips) if scene.visual_keywords and clip
    }
    reuses: Counter[str] = Counter()
    result = []
    for scene, clip in zip(scenes, clips):
        match = available.get(scene.visual_keywords.casefold()) if not clip else None
        if match:
            filename = match["video_file"]
            reuses[filename] += 1
            slack = max(0, match["video_duration_sec"] - scene.duration_sec)
            clip = {**match, "trim_start_sec": slack * min(0.85, reuses[filename] * 0.35)}
        result.append(clip)
    return result


def _render_whiteboard_clips(
    root: Path, scenes: list[SceneModel], durations: list[float], width: int, height: int,
    *, storyboards: list[object], voices: list[Narration | None], opening: float,
) -> list[dict]:
    from app.services.studio.whiteboard import render_whiteboard_scene

    def render(index: int, scene: SceneModel, duration: float) -> dict:
        destination = root / f"whiteboard_{index + 1:02d}.mp4"
        actual = render_whiteboard_scene(
            destination,
            title=scene.overlay or scene.visual_keywords,
            visual_keywords=scene.visual_keywords,
            text=scene.voiceover,
            duration=duration,
            width=width,
            height=height,
            index=index,
            storyboard=storyboards[index],
            narration=voices[index],
            lead=opening if index == 0 else 0,
        )
        return {"video_file": destination.name, "video_duration_sec": actual}

    with ThreadPoolExecutor(max_workers=min(3, len(scenes))) as executor:
        jobs = [
            executor.submit(render, index, scene, duration)
            for index, (scene, duration) in enumerate(zip(scenes, durations, strict=True))
        ]
        return [job.result() for job in jobs]


class StudioProjectService:
    def __init__(self, storage: StudioStorage, settings: Settings) -> None:
        self._storage = storage
        self._settings = settings

    def build_from_prompt(
        self,
        prompt: str,
        tone: str,
        voice_style: VoiceStyle,
        stock_provider: StockProvider,
        target_duration_sec: float | None = None,
        tts_provider: TtsProvider = "auto",
        kitten_voice: KittenVoice = "Jasper",
        kitten_model: KittenModelId = "KittenML/kitten-tts-mini-0.8",
        *,
        input_mode: str = "idea",
        video_mode: VideoMode = "stock",
        narration: bool = True,
        opening_pause_sec: float = 0.45,
        edge_voice: str | None = None,
        kokoro_voice: str | None = None,
        visual_hint: str = "",
        format: StudioFormat = "vertical",
        example: bool = False,
    ) -> StudioProjectModel:
        if example and video_mode == "whiteboard":
            sample_prompt = (
                "Explain the two-minute rule for getting started. Keep it around 12 seconds. "
                "Show a two-minute timer and a checklist, then briefly show how to start a bigger task."
            )
            raw, warning = _plan(sample_prompt, "idea", tone, target_duration_sec, "", video_mode)
            if warning:
                raw, warning = _whiteboard_example_plan(), "This sample uses text callouts because drawing generation was unavailable."
        else:
            raw, warning = _plan(prompt, input_mode, tone, target_duration_sec, visual_hint, video_mode)
        planned = raw["scenes"][:20]
        prepared = [_scene_model(item, i) for i, item in enumerate(planned)]
        if visual_hint and video_mode == "stock":
            prepared = [scene.model_copy(update={"visual_keywords": visual_hint}) for scene in prepared]
        if not prepared:
            raise ValueError("The script needs at least one scene.")
        project_id = str(uuid.uuid4())
        root = self._storage.project_dir(project_id)
        root.mkdir(parents=True, exist_ok=False)
        settings = self._settings
        available_voices = installed_voices(settings.kokoro_model_dir) if narration and tts_provider in ("auto", "kokoro") else {}
        speaker = kokoro_voice or (DEFAULT_VOICE if DEFAULT_VOICE in available_voices else next(iter(available_voices), None))
        claimed: set[str] = set()
        lock = Lock()
        stock_deadline = monotonic() + 18

        def reserve(url: str) -> bool:
            with lock:
                if url in claimed:
                    return False
                claimed.add(url)
                return True

        def speak(scene: SceneModel) -> Narration | None:
            if not narration or not scene.voiceover:
                return None
            try:
                return synthesize_scene_audio(
                    scene.voiceover, root / f"voice_{scene.id}", kitten_model=kitten_model,
                    kitten_sample_rate=settings.kitten_sample_rate,
                    edge_tts_voice=EDGE_VOICES.get(edge_voice, settings.edge_tts_voice),
                    voice_style=voice_style, kitten_voice=kitten_voice,
                    tts_provider="kitten" if tts_provider == "auto" else tts_provider,
                    piper_path=piper_model_path(settings),
                )
            except RuntimeError as exc:
                logger.warning("Scene voice unavailable: %s", exc)
                return None

        def find_footage(scene: SceneModel) -> dict:
            if example:
                return {
                    "video_file": "alpine.mp4", "video_duration_sec": 12,
                    "stock_credit": "Luca Bravo / Unsplash", "stock_page": "https://unsplash.com/photos/ESkw2ayO2As",
                    "stock_query_used": "Alpine lake", "trim_start_sec": float(scene.id[1:]) * 1.3,
                }
            return attach_stock(
                root, scene.visual_keywords, stock_provider, format,
                scene.duration_sec, reserve=reserve, deadline=stock_deadline,
            )

        try:
            if example and video_mode == "stock":
                self._make_sample_clip(root)
            voices: list[Narration | None] | None = None
            with ThreadPoolExecutor(max_workers=6) as executor:
                voice_job = None
                if speaker in available_voices and settings.kokoro_model_dir:
                    voice_job = executor.submit(
                        synthesize_continuous_narration, [scene.voiceover for scene in prepared],
                        root / "narration.wav", settings.kokoro_model_dir, speaker, voice_style, STUDIO_FPS,
                    )
                footage_jobs = [executor.submit(find_footage, scene) for scene in prepared] if video_mode == "stock" else []
                if voice_job:
                    try:
                        voices = voice_job.result()
                    except RuntimeError:
                        logger.exception("Studio Kokoro narration failed")
                if voices is None:
                    if narration and tts_provider != "kokoro":
                        voice_jobs = [executor.submit(speak, scene) for scene in prepared]
                        voices = [job.result() for job in voice_jobs]
                    else:
                        voices = [None] * len(prepared)
                clips = [job.result() for job in footage_jobs]
            if video_mode == "stock":
                clips = _reuse_matching_clips(prepared, clips)

            continuous = all(voice and voice.offset is not None for voice in voices)
            durations = [
                (voice.duration if continuous else max(1.0, voice.duration + 0.18)) if voice else scene.duration_sec
                for scene, voice in zip(prepared, voices)
            ]
            # Match the video frame grid so the first edit doesn't interrupt a phoneme.
            opening = round(opening_pause_sec * STUDIO_FPS) / STUDIO_FPS
            durations[0] += opening
            if target_duration_sec is not None:
                extra = max(0.0, target_duration_sec - sum(durations))
                if video_mode == "whiteboard":
                    # Treat target length as a planning goal and keep the final reading pause brief.
                    durations[-1] += min(extra, 0.65)
                elif continuous:
                    durations[-1] += extra
                else:
                    durations = [duration + extra / len(durations) for duration in durations]

            width, height = FORMATS[format]
            title = "The slower trail" if example and video_mode == "stock" else str(raw.get("title") or "Untitled Reel")[:120]
            if video_mode == "whiteboard":
                clips = _render_whiteboard_clips(
                    root, prepared, durations, width, height,
                    storyboards=[item.get("whiteboard") for item in planned], voices=voices, opening=opening,
                )
            cursor = 0.0
            captions = []
            scenes = []
            for index, (scene, voice, clip, duration) in enumerate(zip(prepared, voices, clips, durations)):
                lead = opening if index == 0 else 0.0
                scene = scene.model_copy(update={
                    **clip, "audio_file": voice.path.name if voice else None,
                    "audio_offset_sec": voice.offset if voice else None,
                    "audio_delay_sec": lead if voice else 0,
                    "tts_duration_sec": voice.duration if voice else 0.0,
                    "duration_sec": duration, "start_sec": cursor,
                })
                scenes.append(scene)
                caption_window = scene.model_copy(update={"start_sec": cursor + lead, "duration_sec": duration - lead})
                captions.extend(scene_captions(caption_window, voice, width, height))
                cursor += duration

            project = StudioProjectModel(
                id=project_id, width=width, height=height, fps=STUDIO_FPS,
                title=title,
                tone=tone, voice_style=voice_style, tts_provider=tts_provider, kitten_model=kitten_model,
                kitten_voice=kitten_voice,
                script=ScriptHookBodyCta.model_validate({k: str(raw.get(k) or "") for k in ("hook", "body", "cta")}),
                scenes=scenes, textLayers=captions,
                audio=AudioMixModel(fadeInSec=0.06, fadeOutSec=0.12) if continuous else AudioMixModel(),
                meta={
                    "prompt": prompt, "stock_provider": stock_provider, "input_mode": input_mode, "video_mode": video_mode,
                    "narration_requested": narration, "warning": warning, "example": example,
                    "voice_engines": sorted({voice.engine for voice in voices if voice}),
                    "kokoro_voice": speaker if continuous else None, "edge_voice": edge_voice,
                    "opening_pause_sec": opening_pause_sec,
                },
            )
            self.save(project)
            return project
        except Exception:
            shutil.rmtree(root, ignore_errors=True)
            raise

    def _make_sample_clip(self, root: Path) -> None:
        source = Path(__file__).resolve().parents[2] / "assets" / "alpine-lake.jpg"
        run_ffmpeg([
            "-i", str(source), "-vf",
            "scale=1680:-2,zoompan=z='1+0.00035*on':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=288:s=1280x854:fps=24,setsar=1",
            "-pix_fmt", "yuv420p", "-c:v", "libx264", "-threads", "2", "-preset", "ultrafast",
            "-crf", "22", "-movflags", "+faststart", str(root / "alpine.mp4"),
        ])
        shutil.copyfile(source, root / "alpine.jpg")

    def load(self, project_id: str) -> StudioProjectModel:
        path = self._storage.project_json_path(project_id)
        if not path.is_file():
            raise FileNotFoundError(project_id)
        return StudioProjectModel.model_validate(json.loads(path.read_text(encoding="utf-8")))

    def save(self, project: StudioProjectModel) -> None:
        root = self._storage.project_dir(project.id)
        root.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=root, suffix=".tmp", mode="w", encoding="utf-8", delete=False) as file:
            temp = Path(file.name)
            try:
                file.write(project.model_dump_json(indent=2))
                file.flush()
                temp.replace(root / "project.json")
            finally:
                temp.unlink(missing_ok=True)
