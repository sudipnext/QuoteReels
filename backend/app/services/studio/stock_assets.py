"""Download stock footage via a temp workspace, preprocess, then place in the project dir."""

from __future__ import annotations

import logging
import shutil
import tempfile
import time
from pathlib import Path
from urllib.parse import urlparse

import requests

from app.infrastructure.ffmpeg.runner import run_ffmpeg

logger = logging.getLogger(__name__)


def _download_to_path(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    host = urlparse(url).netloc or "?"
    logger.info("Stock download: start -> %s path=%s", host, dest.name)
    t0 = time.perf_counter()
    with requests.get(url, stream=True, timeout=120) as r:
        r.raise_for_status()
        with open(dest, "wb") as f:
            for chunk in r.iter_content(chunk_size=65536):
                if chunk:
                    f.write(chunk)
    nbytes = dest.stat().st_size if dest.is_file() else 0
    logger.info(
        "Stock download: done %s bytes=%d in %.2fs",
        dest.name,
        nbytes,
        time.perf_counter() - t0,
    )


def _ffmpeg_prepare(src: Path, out: Path) -> None:
    """Strip stock audio (voiceover is separate) and move moov atom for faster streaming."""
    try:
        run_ffmpeg(
            [
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                str(src),
                "-an",
                "-c:v",
                "copy",
                "-movflags",
                "+faststart",
                str(out),
            ]
        )
        return
    except Exception as e:
        logger.info("Stock ffmpeg remux copy failed (%s), re-encoding", e)

    run_ffmpeg(
        [
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(src),
            "-an",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "23",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(out),
        ]
    )


def download_stock_into_project(url: str, project_dest: Path) -> None:
    """
    Download remote stock into a **temp directory**, preprocess with ffmpeg, then place the
    result in ``project_dest``. The temp workspace is always removed. If ffmpeg is unavailable
    or remux/encode fails, the raw download is copied into the project instead.
    """
    work = Path(tempfile.mkdtemp(prefix="quotereels_stock_"))
    dl = work / "download.mp4"
    prepared = work / "prepared.mp4"
    try:
        _download_to_path(url, dl)
        if not dl.is_file() or dl.stat().st_size < 64:
            raise ValueError("download empty or too small")
        project_dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            _ffmpeg_prepare(dl, prepared)
            if not prepared.is_file() or prepared.stat().st_size < 64:
                raise ValueError("prepared clip missing")
            if project_dest.is_file():
                project_dest.unlink()
            shutil.move(str(prepared), str(project_dest))
        except Exception as e:
            logger.warning("Stock preprocess failed (%s); using raw download bytes", e)
            try:
                if prepared.is_file():
                    prepared.unlink()
            except OSError:
                pass
            if project_dest.is_file():
                project_dest.unlink(missing_ok=True)
            shutil.copy2(dl, project_dest)
    finally:
        shutil.rmtree(work, ignore_errors=True)
