"""Filesystem layout and safe path resolution for studio projects."""

from __future__ import annotations

from pathlib import Path

from fastapi import HTTPException, status


class StudioStorage:
    """All studio assets live under `root / <project_id> /`."""

    def __init__(self, root: Path):
        self._root = root.resolve()

    @property
    def root(self) -> Path:
        return self._root

    def project_dir(self, project_id: str) -> Path:
        return self._root / project_id

    def project_json_path(self, project_id: str) -> Path:
        return self.project_dir(project_id) / "project.json"

    def resolve_safe_file(self, project_id: str, filename: str) -> Path:
        if not filename or ".." in filename or "/" in filename or "\\" in filename:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Invalid path",
            )
        base = self.project_dir(project_id).resolve()
        target = (base / filename).resolve()
        try:
            target.relative_to(base)
        except ValueError as e:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Invalid path",
            ) from e
        if not target.is_file():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="File not found",
            )
        return target
