"""Thin subprocess wrapper around ffmpeg (extend for offline renders)."""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path

logger = logging.getLogger(__name__)


def run_ffmpeg(args: list[str], *, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    """Run ``ffmpeg`` with arguments; raises on non-zero exit."""
    cmd = ["ffmpeg", "-y", *args]
    logger.debug("ffmpeg %s", " ".join(cmd))
    return subprocess.run(
        cmd,
        check=True,
        capture_output=True,
        text=True,
        cwd=str(cwd) if cwd else None,
    )
