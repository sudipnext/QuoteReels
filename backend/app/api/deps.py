"""FastAPI dependencies (settings, storage, services)."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends

from app.core.settings import Settings, get_settings
from app.infrastructure.storage.local import StudioStorage
from app.services.studio.generator import StudioProjectService


def get_studio_storage(settings: Annotated[Settings, Depends(get_settings)]) -> StudioStorage:
    return StudioStorage(settings.resolved_studio_output_dir)


def get_studio_project_service(
    storage: Annotated[StudioStorage, Depends(get_studio_storage)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> StudioProjectService:
    return StudioProjectService(storage, settings)
