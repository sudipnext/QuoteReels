"""Build and persist studio projects (script → scenes → stock + TTS)."""

from __future__ import annotations

import json
import logging
import time
import uuid
from pathlib import Path
from typing import Any, Literal, Optional
from urllib.parse import urlparse


from app.core.settings import Settings
from app.domain.studio.schema import (
    AudioMixModel,
    SceneModel,
    ScriptHookBodyCta,
    StudioProjectModel,
    TextLayerModel,
)
from app.domain.studio.enums import KittenModelId, KittenVoice, TtsProvider, VoiceStyle
from app.infrastructure.stock import CoverrAnalyzer, PexelsAnalyzer, PixabayAnalyzer
from app.infrastructure.storage.local import StudioStorage
from app.services.audio.tts_service import synthesize_scene_audio
from app.services.script.ai_service import generate_reel_script
from app.services.studio.stock_assets import download_stock_into_project

logger = logging.getLogger(__name__)

StockProvider = Literal["pexels", "pixabay", "coverr"]


def _preview(text: str, max_len: int = 80) -> str:
    t = (text or "").replace("\n", " ").strip()
    if len(t) <= max_len:
        return t or "(empty)"
    return t[: max_len - 3] + "..."


def _pick_stock_url(
    keywords: str,
    provider: StockProvider,
    coverr: CoverrAnalyzer,
    pexels: PexelsAnalyzer,
    pixabay: PixabayAnalyzer,
) -> tuple[Optional[str], Optional[str]]:
    q = (keywords or "").strip()
    if not q:
        logger.info("Stock: skip (empty visual_keywords) provider=%s", provider)
        return None, None
    used = q
    host = ""
    try:
        logger.info(
            "Stock: resolve provider=%s query=%r",
            provider,
            _preview(q, 120),
        )
        t0 = time.perf_counter()
        if provider == "pexels":
            u = pexels.get_video_url_for_query(q)
            if u and u.get("high_quality"):
                host = urlparse(u["high_quality"]).netloc or "?"
                logger.info(
                    "Stock: pexels ok in %.2fs host=%s",
                    time.perf_counter() - t0,
                    host,
                )
                return u["high_quality"], used
        elif provider == "pixabay":
            u = pixabay.get_video_url_for_query(q)
            if u and u.get("high_quality"):
                host = urlparse(u["high_quality"]).netloc or "?"
                logger.info(
                    "Stock: pixabay ok in %.2fs host=%s",
                    time.perf_counter() - t0,
                    host,
                )
                return u["high_quality"], used
        else:
            u = coverr.get_video_url(q)
            if u and u.get("high_quality"):
                host = urlparse(u["high_quality"]).netloc or "?"
                logger.info(
                    "Stock: coverr ok in %.2fs host=%s",
                    time.perf_counter() - t0,
                    host,
                )
                return u["high_quality"], used
        logger.info(
            "Stock: no usable URL from %s after %.2fs (query=%r)",
            provider,
            time.perf_counter() - t0,
            _preview(q, 120),
        )
    except Exception as e:
        logger.warning("Stock fetch failed (%s): %s", provider, e)
    return None, None


def _fit_scene_durations(scenes: list[SceneModel], target: float) -> list[SceneModel]:
    """Adjust scene lengths toward ``target`` total without shrinking below TTS length (no voice clip)."""
    if not scenes or target <= 0.5:
        return scenes
    pad = 0.15
    floors: list[float] = []
    for s in scenes:
        tts = float(s.tts_duration_sec or 0.0)
        if tts > 0.05:
            floors.append(max(0.45, tts + pad))
        else:
            floors.append(max(0.45, float(s.duration_sec)))
    min_sum = sum(floors)
    if sum(float(s.duration_sec) for s in scenes) <= 0.01:
        return scenes
    n = len(scenes)
    if target + 0.01 < min_sum:
        new_durs = list(floors)
    else:
        extra = float(target) - min_sum
        slack = [max(0.0, float(s.duration_sec) - f) for s, f in zip(scenes, floors, strict=True)]
        slack_sum = sum(slack)
        if slack_sum < 1e-6:
            add = extra / n
            new_durs = [f + add for f in floors]
        else:
            new_durs = [f + extra * (sl / slack_sum) for f, sl in zip(floors, slack, strict=True)]
    new_durs = [max(floors[i], float(new_durs[i])) for i in range(n)]
    diff = float(target) - sum(new_durs)
    if abs(diff) > 1e-4:
        new_durs[-1] = max(floors[-1], new_durs[-1] + diff)
    t = 0.0
    out: list[SceneModel] = []
    for s, d in zip(scenes, new_durs, strict=True):
        out.append(s.model_copy(update={"duration_sec": float(d), "start_sec": t}))
        t += float(d)
    return out


def _scene_dict_to_model(s: dict[str, Any], idx: int) -> SceneModel:
    sid = str(s.get("id") or f"s{idx}")
    phase = s.get("phase") or ""
    if phase not in ("hook", "body", "cta", ""):
        phase = ""
    tr = s.get("transition") or "fade"
    if tr not in ("cut", "fade", "zoom"):
        tr = "fade"
    return SceneModel(
        id=sid,
        phase=phase,  # type: ignore[arg-type]
        overlay=str(s.get("overlay") or "")[:200],
        voiceover=str(s.get("voiceover") or "")[:2000],
        visual_keywords=str(s.get("visual_keywords") or "")[:200],
        duration_sec=float(s.get("duration_sec") or 4.0),
        transition=tr,  # type: ignore[arg-type]
    )


class StudioProjectService:
    """Orchestrates reel generation and project JSON persistence."""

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
        tts_provider: TtsProvider = "kitten",
        kitten_voice: KittenVoice = "Jasper",
        kitten_model: KittenModelId = "KittenML/kitten-tts-mini-0.8",
    ) -> StudioProjectModel:
        pipeline_t0 = time.perf_counter()
        logger.info(
            "Studio pipeline: script LLM start prompt=%r tone=%s",
            _preview(prompt, 160),
            tone,
        )
        script_t0 = time.perf_counter()
        raw = generate_reel_script(prompt, tone, target_duration_sec=target_duration_sec)
        scenes_raw = raw.get("scenes") or []
        logger.info(
            "Studio pipeline: script LLM done scenes=%d title=%r in %.2fs",
            len(scenes_raw),
            _preview(str(raw.get("title") or ""), 100),
            time.perf_counter() - script_t0,
        )
        project_id = str(uuid.uuid4())
        root = self._storage.project_dir(project_id)
        root.mkdir(parents=True, exist_ok=True)
        logger.info("Studio pipeline: project_id=%s output_dir=%s", project_id, root)

        coverr = CoverrAnalyzer()
        pexels = PexelsAnalyzer()
        pixabay = PixabayAnalyzer()

        scenes_in = [_scene_dict_to_model(s, i) for i, s in enumerate(scenes_raw)]
        if not scenes_in:
            raise ValueError("No scenes in script")

        scenes_out: list[SceneModel] = []
        t_cursor = 0.0
        s = self._settings
        n_scenes = len(scenes_in)

        for i, sc in enumerate(scenes_in):
            scene_t0 = time.perf_counter()
            logger.info(
                "Studio pipeline: scene %d/%d id=%s phase=%s start TTS voiceover_len=%d",
                i + 1,
                n_scenes,
                sc.id,
                sc.phase or "?",
                len((sc.voiceover or "").strip()),
            )
            base = root / f"scene_{i:02d}"
            audio_path, audio_dur, _sr = synthesize_scene_audio(
                sc.voiceover,
                base.with_suffix(""),
                kitten_model=kitten_model,
                kitten_sample_rate=s.kitten_sample_rate,
                edge_tts_voice=s.edge_tts_voice,
                voice_style=voice_style,
                kitten_voice=kitten_voice,
                tts_provider=tts_provider,
            )
            rel_audio = audio_path.name
            dur = max(float(sc.duration_sec), audio_dur + 0.12, 0.8)
            logger.info(
                "Studio pipeline: scene %d/%d TTS done file=%s audio_dur=%.2fs scene_dur=%.2fs in %.2fs",
                i + 1,
                n_scenes,
                rel_audio,
                audio_dur,
                dur,
                time.perf_counter() - scene_t0,
            )

            url, used_q = _pick_stock_url(sc.visual_keywords, stock_provider, coverr, pexels, pixabay)
            rel_video = None
            if url:
                raw_path = root / f"scene_{i:02d}_stock.mp4"
                try:
                    download_stock_into_project(url, raw_path)
                    rel_video = raw_path.name
                    logger.info(
                        "Studio pipeline: scene %d/%d stock attached query=%r file=%s",
                        i + 1,
                        n_scenes,
                        _preview(used_q or "", 100),
                        rel_video,
                    )
                except Exception as e:
                    logger.warning("Video download failed: %s", e)
            else:
                logger.info(
                    "Studio pipeline: scene %d/%d no stock clip (keywords=%r)",
                    i + 1,
                    n_scenes,
                    _preview(sc.visual_keywords, 100),
                )

            scenes_out.append(
                sc.model_copy(
                    update={
                        "duration_sec": dur,
                        "tts_duration_sec": float(audio_dur),
                        "start_sec": t_cursor,
                        "video_file": rel_video,
                        "audio_file": rel_audio,
                        "stock_query_used": used_q,
                    }
                )
            )
            t_cursor += dur

        if target_duration_sec and float(target_duration_sec) > 0:
            scenes_out = _fit_scene_durations(scenes_out, float(target_duration_sec))

        total_timeline_sec = sum(float(s.duration_sec) for s in scenes_out)

        script = ScriptHookBodyCta(
            hook=str(raw.get("hook") or ""),
            body=str(raw.get("body") or ""),
            cta=str(raw.get("cta") or ""),
        )

        text_layers: list[TextLayerModel] = []
        for i, sc in enumerate(scenes_out):
            raw_scene = (raw.get("scenes") or [])[i] if i < len(raw.get("scenes") or []) else {}
            hw = raw_scene.get("highlight_words") or []
            if isinstance(hw, str):
                hw = [w.strip() for w in hw.split(",") if w.strip()]
            if not isinstance(hw, list):
                hw = []
            vo = (sc.voiceover or "").strip()
            sub_text = vo[:520] if vo else (sc.overlay or " ").strip()[:200]
            if not sub_text.strip():
                sub_text = " "
            # Bottom safe-area subtitles (voice-aligned: same window as scene audio).
            text_layers.append(
                TextLayerModel(
                    id=f"overlay_{sc.id}",
                    text=sub_text,
                    x=100.0,
                    y=1540.0,
                    width=880.0,
                    fontSize=34 if len(sub_text) > 140 else 38,
                    start=sc.start_sec,
                    end=sc.start_sec + sc.duration_sec,
                    zIndex=20 + i,
                    highlightWords=[str(w) for w in hw][:12],
                    strokeWidth=4,
                    shadowBlur=14,
                    animation="fade"
                    if sc.transition == "fade"
                    else "pop"
                    if sc.transition == "zoom"
                    else "slide",
                )
            )

        project = StudioProjectModel(
            id=project_id,
            title=str(raw.get("title") or "Reel")[:120],
            tone=tone,
            voice_style=voice_style,
            tts_provider=tts_provider,
            kitten_voice=kitten_voice,
            kitten_model=kitten_model,
            script=script,
            scenes=scenes_out,
            textLayers=text_layers,
            audio=AudioMixModel(),
            meta={
                "prompt": prompt,
                "stock_provider": stock_provider,
                "target_duration_sec": target_duration_sec,
            },
        )

        logger.info(
            "Studio pipeline: saving project.json scenes=%d total_timeline_sec=%.2fs elapsed=%.2fs",
            len(scenes_out),
            total_timeline_sec,
            time.perf_counter() - pipeline_t0,
        )
        self.save(project)
        logger.info("Studio pipeline: complete project_id=%s", project_id)
        return project

    def load(self, project_id: str) -> StudioProjectModel:
        path = self._storage.project_json_path(project_id)
        if not path.is_file():
            raise FileNotFoundError(project_id)
        data = json.loads(path.read_text(encoding="utf-8"))
        return StudioProjectModel.model_validate(data)

    def save(self, project: StudioProjectModel) -> None:
        root = self._storage.project_dir(project.id)
        root.mkdir(parents=True, exist_ok=True)
        (root / "project.json").write_text(project.model_dump_json(indent=2), encoding="utf-8")
