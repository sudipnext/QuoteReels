"""Studio generation, project editing, and MP4 export."""

from __future__ import annotations

from importlib.util import find_spec
import logging
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from typing import Annotated
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

from app.api.deps import get_studio_project_service, get_studio_storage
from app.api.schemas import (
    ExportStudioRequest, GenerateStudioRequest, KittenModelCard, StudioExportResponse,
    StudioGenerateResponse, StudioHealthResponse, StudioProjectResponse, StudioSaveResponse,
)
from app.core.config import Config
from app.core.settings import Settings, get_settings
from app.domain.studio.enums import KITTEN_MINI_VOICES, KITTEN_MODEL_OPTIONS
from app.domain.studio.schema import CreateStudioRequest, ReplaceStockRequest, StudioFormat, StudioProjectModel, VideoMode
from app.infrastructure.ffmpeg.runner import media_duration
from app.infrastructure.stock.catalog import configured_sources
from app.infrastructure.storage.local import StudioStorage
from app.infrastructure.tts.kokoro import installed_voices
from app.services.studio.exporter import export_studio_mp4
from app.services.studio.generator import (
    EXAMPLE, FORMATS, WHITEBOARD_EXAMPLE, StudioProjectService, piper_model_path, project_format,
)
from app.services.studio.stock_assets import MAX_VIDEO_BYTES, attach_stock, prepare_video

logger = logging.getLogger(__name__)
router = APIRouter()
Service = Annotated[StudioProjectService, Depends(get_studio_project_service)]
Storage = Annotated[StudioStorage, Depends(get_studio_storage)]
StudioSettings = Annotated[Settings, Depends(get_settings)]


@router.get("/health", response_model=StudioHealthResponse)
def studio_health(settings: StudioSettings) -> StudioHealthResponse:
    path = piper_model_path(settings)
    kitten = find_spec("kittentts") is not None
    piper = bool(path and Path(path).is_file() and find_spec("piper"))
    kokoro = installed_voices(settings.kokoro_model_dir)
    return StudioHealthResponse(
        kitten_model=settings.kitten_model, kitten_available=kitten,
        kitten_voices=list(KITTEN_MINI_VOICES),
        kitten_models=[KittenModelCard(id=mid, label=label) for mid, label in KITTEN_MODEL_OPTIONS],
        api_version=settings.api_version, stock_sources=configured_sources(),
        idea_writing=bool(Config.text_model_key()), local_narration=bool(kokoro) or kitten or piper,
        kokoro_voices=kokoro,
    )


@router.post("/generate", response_model=StudioGenerateResponse)
def studio_generate(body: GenerateStudioRequest, svc: Service) -> StudioGenerateResponse:
    try:
        project = svc.build_from_prompt(
            body.prompt, body.tone, body.voice_style, body.stock_provider,
            target_duration_sec=body.target_duration_sec, tts_provider=body.tts_provider,
            kitten_voice=body.kitten_voice, kitten_model=body.kitten_model,
            input_mode=body.input_mode, narration=body.narration, edge_voice=body.edge_voice, kokoro_voice=body.kokoro_voice,
            opening_pause_sec=body.opening_pause_sec,
            visual_hint=body.visual_hint.strip(), format=body.format, video_mode=body.video_mode,
        )
    except Exception as exc:
        logger.exception("Studio generation failed")
        raise HTTPException(500, "The reel could not be created. Try again or simplify the prompt.") from exc
    return StudioGenerateResponse(project=project)


@router.post("/example", response_model=StudioGenerateResponse)
def studio_example(
    svc: Service, settings: StudioSettings, video_mode: VideoMode = "stock", format: StudioFormat = "vertical",
) -> StudioGenerateResponse:
    try:
        local_voice = bool(installed_voices(settings.kokoro_model_dir) or piper_model_path(settings) or find_spec("kittentts"))
        prompt = WHITEBOARD_EXAMPLE if video_mode == "whiteboard" else EXAMPLE
        project = svc.build_from_prompt(
            prompt, "storytelling", "calm", "auto", target_duration_sec=12,
            input_mode="script", example=True, narration=local_voice, video_mode=video_mode, format=format,
        )
    except Exception as exc:
        logger.exception("Could not load the editing example")
        raise HTTPException(500, "The sample could not be loaded.") from exc
    return StudioGenerateResponse(project=project)


def _load(svc: StudioProjectService, project_id: str) -> StudioProjectModel:
    try:
        return svc.load(project_id)
    except FileNotFoundError:
        raise HTTPException(404, "Project not found") from None


@router.post("/project", response_model=StudioProjectResponse)
def studio_create_project(body: CreateStudioRequest, svc: Service) -> StudioProjectResponse:
    width, height = FORMATS[body.format]
    project = StudioProjectModel(
        id=str(uuid.uuid4()), width=width, height=height,
        meta={"input_mode": "script", "narration_requested": False},
    )
    svc.save(project)
    return StudioProjectResponse(project=project)


@router.get("/project/{project_id}", response_model=StudioProjectResponse)
def studio_get_project(project_id: str, svc: Service) -> StudioProjectResponse:
    return StudioProjectResponse(project=_load(svc, project_id))


@router.put("/project/{project_id}", response_model=StudioSaveResponse)
def studio_put_project(project_id: str, project: StudioProjectModel, svc: Service) -> StudioSaveResponse:
    if project.id != project_id:
        raise HTTPException(400, "Project id mismatch")
    svc.save(project)
    return StudioSaveResponse()


@router.post("/project/{project_id}/footage")
def studio_replace_stock(project_id: str, body: ReplaceStockRequest, storage: Storage, svc: Service) -> dict:
    project = _load(svc, project_id)
    root = storage.project_dir(project_id)
    patch = attach_stock(root, body.query, body.provider, project_format(project), exclude_file=body.exclude_file)
    if not patch:
        raise HTTPException(404, "No footage found. Try a shorter search or upload a clip.")
    # The caller applies this patch to the selected scene, keeping unsaved edits intact.
    return {"footage": patch}


@router.post("/project/{project_id}/video")
def studio_upload_video(project_id: str, storage: Storage, svc: Service, file: UploadFile = File(...)) -> dict:
    _load(svc, project_id)
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in {".mp4", ".mov", ".webm", ".m4v", ".mkv"}:
        raise HTTPException(400, "Choose an MP4, MOV, WebM, M4V, or MKV video.")
    if file.size is not None and file.size > MAX_VIDEO_BYTES:
        raise HTTPException(413, "Choose a video up to 80 MB.")
    root = storage.project_dir(project_id)
    dest = root / f"clip_{uuid.uuid4().hex[:12]}.mp4"
    try:
        with TemporaryDirectory(prefix="quotereels_upload_") as folder:
            source = Path(folder) / f"upload{suffix}"
            with source.open("wb") as output:
                shutil.copyfileobj(file.file, output)
            duration = prepare_video(source, dest)
    except Exception as exc:
        dest.unlink(missing_ok=True)
        raise HTTPException(400, "This video could not be read. Try a different clip.") from exc
    return {"footage": {
        "video_file": dest.name, "video_duration_sec": duration, "trim_start_sec": 0,
        "stock_query_used": None, "stock_source": None, "stock_page": None, "stock_credit": None,
    }}


@router.post("/project/{project_id}/music", response_model=StudioProjectResponse)
def studio_upload_music(project_id: str, storage: Storage, svc: Service, file: UploadFile = File(...)) -> StudioProjectResponse:
    project = _load(svc, project_id)
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac", ".webm"}:
        raise HTTPException(400, "Choose an MP3, WAV, M4A, AAC, OGG, FLAC, or WebM audio file.")
    if file.size is not None and file.size > 30 * 1024 * 1024:
        raise HTTPException(413, "Choose audio up to 30 MB.")
    dest = storage.project_dir(project_id) / f"music_{uuid.uuid4().hex[:12]}{suffix}"
    try:
        with dest.open("wb") as target:
            shutil.copyfileobj(file.file, target)
        media_duration(dest, "audio")
    except Exception as exc:
        dest.unlink(missing_ok=True)
        raise HTTPException(400, "This audio file could not be read.") from exc
    project = _load(svc, project_id)
    project.audio.music_file = dest.name
    svc.save(project)
    return StudioProjectResponse(project=project)


@router.post("/export", response_model=StudioExportResponse)
def studio_export(body: ExportStudioRequest, storage: Storage, settings: StudioSettings, svc: Service) -> StudioExportResponse:
    if not body.project.scenes:
        raise HTTPException(400, "Add at least one scene before exporting.")
    try:
        svc.save(body.project)
        out = export_studio_mp4(body.project, storage, settings, quality=body.quality)
    except Exception as exc:
        logger.exception("Studio export failed")
        raise HTTPException(500, "The MP4 could not be rendered. Check the project’s media and try again.") from exc
    return StudioExportResponse(filename=out.name, download_url=f"{settings.api_v1_prefix}/studio/file/{body.project.id}/{out.name}")


@router.get("/file/{project_id}/{filename}")
def studio_file(project_id: str, filename: str, storage: Storage, download: bool = False):
    path = storage.resolve_safe_file(project_id, filename)
    return FileResponse(path, filename=path.name, content_disposition_type="attachment" if download else "inline")
