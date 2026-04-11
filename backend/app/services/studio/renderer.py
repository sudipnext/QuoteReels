"""High-level render orchestration (MoviePy export lives in ``exporter``)."""

from __future__ import annotations

from pathlib import Path

from app.core.settings import Settings
from app.domain.studio.schema import StudioProjectModel
from app.infrastructure.storage.local import StudioStorage
from app.services.studio.exporter import export_studio_mp4


def render_studio_mp4(
    project: StudioProjectModel,
    storage: StudioStorage,
    settings: Settings,
    output_name: str | None = None,
) -> Path:
    """Convenience wrapper around :func:`app.services.studio.exporter.export_studio_mp4`."""
    return export_studio_mp4(project, storage, settings, output_name=output_name)
