"""Studio (AI reel editor) HTTP endpoints."""

from __future__ import annotations

import logging
from typing import Annotated

from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import FileResponse

from app.api.deps import get_studio_project_service, get_studio_storage
from app.core.settings import Settings, get_settings
from app.api.schemas import (
    ExportStudioRequest,
    GenerateStudioRequest,
    KittenModelCard,
    StudioExportResponse,
    StudioGenerateResponse,
    StudioHealthResponse,
    StudioProjectResponse,
    StudioSaveResponse,
)
from app.domain.studio.enums import KITTEN_MINI_VOICES, KITTEN_MODEL_OPTIONS
from app.domain.studio.schema import StudioProjectModel
from app.infrastructure.storage.local import StudioStorage
from app.services.studio.exporter import export_studio_mp4
from app.infrastructure.tts.kitten import is_kitten_package_installed
from app.services.studio.generator import StudioProjectService

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/health", response_model=StudioHealthResponse)
def studio_health(settings: Annotated[Settings, Depends(get_settings)]) -> StudioHealthResponse:
    return StudioHealthResponse(
        ok=True,
        kitten_model=settings.kitten_model,
        kitten_available=is_kitten_package_installed(),
        kitten_voices=list(KITTEN_MINI_VOICES),
        kitten_models=[KittenModelCard(id=mid, label=lab) for mid, lab in KITTEN_MODEL_OPTIONS],
        api_version=settings.api_version,
    )


def _preview(text: str, max_len: int = 120) -> str:
    t = (text or "").replace("\n", " ").strip()
    if len(t) <= max_len:
        return t or "(empty)"
    return t[: max_len - 3] + "..."


@router.post("/generate", response_model=StudioGenerateResponse)
def studio_generate(
    body: GenerateStudioRequest,
    svc: Annotated[StudioProjectService, Depends(get_studio_project_service)],
) -> StudioGenerateResponse:
    logger.info(
        "Studio generate: start prompt=%r tone=%s voice=%s kitten_voice=%s model=%s tts=%s stock=%s",
        _preview(body.prompt, 200),
        body.tone,
        body.voice_style,
        body.kitten_voice,
        body.kitten_model,
        body.tts_provider,
        body.stock_provider,
    )
    try:
        project = svc.build_from_prompt(
            body.prompt,
            body.tone,
            body.voice_style,
            body.stock_provider,
            target_duration_sec=body.target_duration_sec,
            tts_provider=body.tts_provider,
            kitten_voice=body.kitten_voice,
            kitten_model=body.kitten_model,
        )
        logger.info(
            "Studio generate: done project_id=%s scenes=%d title=%r",
            project.id,
            len(project.scenes),
            (project.title or "")[:80],
        )
        return StudioGenerateResponse(project=project)
    except Exception as e:
        logger.exception("studio generate failed")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)) from e


@router.get("/project/{project_id}", response_model=StudioProjectResponse)
def studio_get_project(
    project_id: str,
    svc: Annotated[StudioProjectService, Depends(get_studio_project_service)],
) -> StudioProjectResponse:
    try:
        project = svc.load(project_id)
        return StudioProjectResponse(project=project)
    except FileNotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found") from None


_ALLOWED_MUSIC_EXT = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac", ".webm"}


@router.post("/project/{project_id}/music", response_model=StudioProjectResponse)
async def studio_upload_music(
    project_id: str,
    storage: Annotated[StudioStorage, Depends(get_studio_storage)],
    svc: Annotated[StudioProjectService, Depends(get_studio_project_service)],
    file: UploadFile = File(..., description="Background music (mixed under voice in export)"),
) -> StudioProjectResponse:
    """Save a user music file on the project and set ``audio.music_file``."""
    try:
        svc.load(project_id)
    except FileNotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found") from None

    raw_name = (file.filename or "music").strip()
    suffix = Path(raw_name).suffix.lower()
    if suffix not in _ALLOWED_MUSIC_EXT:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported audio type {suffix!r}; allowed: {sorted(_ALLOWED_MUSIC_EXT)}",
        )

    data = await file.read()
    max_bytes = 30 * 1024 * 1024
    if len(data) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File too large (max {max_bytes // (1024 * 1024)} MB)",
        )

    root = storage.project_dir(project_id)
    root.mkdir(parents=True, exist_ok=True)
    dest = root / f"user_music{suffix}"
    dest.write_bytes(data)

    project = svc.load(project_id)
    project.audio.music_file = dest.name
    svc.save(project)
    return StudioProjectResponse(project=project)


@router.put("/project/{project_id}", response_model=StudioSaveResponse)
def studio_put_project(
    project_id: str,
    project: StudioProjectModel,
    svc: Annotated[StudioProjectService, Depends(get_studio_project_service)],
) -> StudioSaveResponse:
    if project.id != project_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Project id mismatch")
    svc.save(project)
    return StudioSaveResponse()


@router.post("/export", response_model=StudioExportResponse)
def studio_export(
    body: ExportStudioRequest,
    storage: Annotated[StudioStorage, Depends(get_studio_storage)],
    settings: Annotated[Settings, Depends(get_settings)],
    svc: Annotated[StudioProjectService, Depends(get_studio_project_service)],
) -> StudioExportResponse:
    try:
        logger.info(
            "Studio export: start project_id=%s scenes=%d",
            body.project.id,
            len(body.project.scenes),
        )
        svc.save(body.project)
        out = export_studio_mp4(body.project, storage, settings)
        rel = f"{settings.api_v1_prefix}/studio/file/{body.project.id}/{out.name}"
        logger.info("Studio export: done project_id=%s file=%s", body.project.id, out.name)
        return StudioExportResponse(filename=out.name, download_url=rel)
    except Exception as e:
        logger.exception("studio export failed")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)) from e


@router.get("/file/{project_id}/{filename}")
def studio_file(
    project_id: str,
    filename: str,
    storage: Annotated[StudioStorage, Depends(get_studio_storage)],
):
    path = storage.resolve_safe_file(project_id, filename)
    return FileResponse(path, filename=path.name)
