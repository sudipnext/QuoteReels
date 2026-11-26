"""Download and prepare stock or uploaded clips for browser playback and export."""

from __future__ import annotations

from hashlib import sha256
import logging
from pathlib import Path
import tempfile
from time import monotonic
import uuid

import requests

from app.domain.studio.schema import StockProvider
from app.infrastructure.ffmpeg.runner import media_duration, run_ffmpeg
from app.infrastructure.stock.catalog import search_clips, search_order

logger = logging.getLogger(__name__)
MAX_VIDEO_BYTES = 80 * 1024 * 1024


def prepare_video(source: Path, dest: Path, max_duration: int | None = None, timeout: float = 180) -> float:
    # Browser-friendly, square-pixel H.264 at up to 1080 pixels on the short edge.
    # Keep the whole source frame for later reframing.
    media_duration(source, "video")
    run_ffmpeg([
        "-filter_threads", "2", "-threads", "2", "-i", str(source), "-map", "0:v:0", "-an", "-sn",
        *(["-t", str(max_duration)] if max_duration else []),
        "-vf", "scale=w='trunc(iw*sar/2)*2':h=ih,setsar=1,"
               "scale=w='min(1920,iw)':h='min(1920,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2",
        "-pix_fmt", "yuv420p", "-c:v", "libx264", "-threads", "2", "-preset", "ultrafast",
        "-crf", "21", "-movflags", "+faststart", str(dest),
    ], timeout=timeout)
    duration = media_duration(dest, "video")
    try:
        run_ffmpeg(["-i", str(dest), "-frames:v", "1", "-vf", "scale=300:-2", str(dest.with_suffix(".jpg"))])
    except Exception:
        logger.warning("Could not create poster for %s", dest.name)
    return duration


def _download_clip(url: str, dest: Path, deadline: float) -> float:
    with tempfile.TemporaryDirectory(prefix="quotereels_stock_") as folder:
        raw = Path(folder) / "download"
        budget = max(0.3, deadline - monotonic())
        timeout = (min(3.0, budget), min(4.0, budget))
        with requests.get(url, stream=True, timeout=timeout) as response:
            response.raise_for_status()
            length = 0
            with raw.open("wb") as file:
                for chunk in response.iter_content(chunk_size=128 * 1024):
                    if monotonic() >= deadline:
                        raise TimeoutError("Stock download timed out")
                    length += len(chunk)
                    if length > MAX_VIDEO_BYTES:
                        raise ValueError("Stock download exceeded the size limit")
                    file.write(chunk)
        try:
            return prepare_video(raw, dest, max_duration=30, timeout=max(1, deadline - monotonic()))
        except Exception:
            dest.unlink(missing_ok=True)
            raise


def attach_stock(
    root: Path,
    query: str,
    provider: StockProvider,
    format: str,
    duration: float = 4,
    exclude_file: str | None = None,
    reserve=None,
    deadline: float | None = None,
) -> dict:
    sources = search_order(provider)
    if not sources or not query.strip():
        return {}
    if deadline is None:
        deadline = monotonic() + 15
    aspect = {"vertical": 9 / 16, "square": 1, "landscape": 16 / 9}[format]
    queries = list(dict.fromkeys((query[:100], " ".join(query.split()[:2])[:100])))
    tried = set()
    for term in queries:
        for orientation in (format, ""):
            for source in sources:
                if not orientation and source == "pixabay":
                    continue
                remaining = deadline - monotonic()
                if remaining < 0.5:
                    return {}
                hits = search_clips(source, term, orientation, budget=remaining)
                ranked = sorted(
                    hits,
                    key=lambda clip: (
                        clip.duration > 0 and clip.duration + 0.5 < duration,
                        abs(clip.width / clip.height - aspect) if clip.height else 1,
                    ),
                )
                attempts = 0
                for clip in ranked:
                    if monotonic() + 0.5 >= deadline:
                        return {}
                    fingerprint = sha256(clip.url.encode()).hexdigest()[:12]
                    prefix = f"stock_{fingerprint}_"
                    if exclude_file and exclude_file.startswith(prefix):
                        continue
                    if clip.url in tried or (reserve and not reserve(clip.url)):
                        continue
                    tried.add(clip.url)
                    attempts += 1
                    dest = root / f"{prefix}{uuid.uuid4().hex[:8]}.mp4"
                    try:
                        actual_duration = _download_clip(clip.url, dest, deadline)
                        return {
                            "video_file": dest.name, "stock_source": clip.source,
                            "stock_page": clip.page, "stock_credit": clip.credit,
                            "video_duration_sec": actual_duration, "stock_query_used": term,
                            "trim_start_sec": 0,
                        }
                    except Exception as exc:
                        logger.warning("Stock preparation failed provider=%s error=%s", source, type(exc).__name__)
                        if attempts >= 2 or isinstance(exc, (requests.ConnectionError, requests.Timeout, TimeoutError)):
                            break
    return {}
