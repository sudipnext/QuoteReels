"""Stock search for Studio. Download URLs stay on the server."""

from __future__ import annotations

from dataclasses import dataclass
import logging
from threading import Lock
from time import monotonic
from typing import Literal

import requests

from app.core.config import Config
from app.domain.studio.schema import StockProvider

logger = logging.getLogger(__name__)
Source = Literal["pexels", "pixabay", "coverr"]


@dataclass(frozen=True)
class StockClip:
    url: str
    source: Source
    page: str
    credit: str
    width: int = 0
    height: int = 0
    duration: float = 0


_sources: tuple[Source, ...] = ("pexels", "pixabay", "coverr")
_cache: dict[tuple, tuple[float, list[StockClip]]] = {}
_unavailable: dict[Source, float] = {}
_lock = Lock()


def configured_sources() -> list[Source]:
    return [source for source in _sources if getattr(Config, f"{source.upper()}_API_KEY")]


def search_order(preference: StockProvider) -> list[Source]:
    sources = configured_sources()
    if preference != "auto" and preference in sources:
        return [preference, *(source for source in sources if source != preference)]
    return sources


def _rendition(files: list[dict], link_key: str) -> dict:
    usable = [f for f in files if f.get(link_key) and f.get("width") and f.get("height")]
    # Prefer good HD renditions over multi-megabyte 4K source files.
    return min(
        usable,
        key=lambda f: abs(min(f["width"], f["height"]) - 850),
        default={},
    )


def _provider_search(source: Source, query: str, format: str, budget: float = 6) -> list[StockClip]:
    key = getattr(Config, f"{source.upper()}_API_KEY")
    timeout = (min(2.5, budget), min(4.0, budget))
    if source == "pexels":
        params = {"query": query, "per_page": 8}
        if format:
            params["orientation"] = {"vertical": "portrait"}.get(format, format)
        response = requests.get(
            "https://api.pexels.com/v1/videos/search",
            params=params, headers={"Authorization": key}, timeout=timeout,
        )
        response.raise_for_status()
        result = []
        for row in response.json().get("videos", []):
            file = _rendition(
                [f for f in row.get("video_files", []) if f.get("file_type") == "video/mp4"],
                "link",
            )
            if file:
                result.append(StockClip(
                    file["link"], source, row.get("url", "https://www.pexels.com/"),
                    (row.get("user") or {}).get("name") or "Pexels", file["width"],
                    file["height"], row.get("duration") or 0,
                ))
        return result

    if source == "pixabay":
        response = requests.get(
            "https://pixabay.com/api/videos/",
            params={"key": key, "q": query, "per_page": 8, "video_type": "film", "safesearch": "true"},
            timeout=timeout,
        )
        response.raise_for_status()
        result = []
        for row in response.json().get("hits", []):
            file = _rendition(list(row.get("videos", {}).values()), "url")
            if file:
                result.append(StockClip(
                    file["url"], source, row.get("pageURL", "https://pixabay.com/"),
                    row.get("user") or "Pixabay", file["width"], file["height"],
                    row.get("duration") or 0,
                ))
        return result

    filters = ["is_premium:false", "-is_ai_generated:true"]
    if format == "vertical":
        filters.append("is_vertical:true")
    response = requests.get(
        "https://api.coverr.co/videos",
        params={"query": query, "page_size": 8, "urls": "true", "filter": ",".join(filters)},
        headers={"Authorization": f"Bearer {key}"}, timeout=timeout,
    )
    response.raise_for_status()
    result = []
    for row in response.json().get("hits", []):
        urls = row.get("urls") or {}
        url = urls.get("mp4") or urls.get("mp4_download")
        if url and not row.get("is_premium") and not row.get("is_ai_generated"):
            result.append(StockClip(
                url, source, "https://coverr.co/", "Coverr", row.get("max_width") or 0,
                row.get("max_height") or 0, row.get("duration") or 0,
            ))
    return result


def search_clips(source: Source, query: str, format: str, budget: float = 6) -> list[StockClip]:
    cache_key = (source, query.casefold(), format if source != "pixabay" else "")
    now = monotonic()
    with _lock:
        if _unavailable.get(source, 0) > now:
            return []
        existing = _cache.get(cache_key)
        if existing and existing[0] > now:
            return existing[1]
    try:
        hits = [clip for clip in _provider_search(source, query, format, budget) if clip.url.startswith("https://")]
    except (requests.RequestException, ValueError, TypeError) as exc:
        code = getattr(getattr(exc, "response", None), "status_code", None)
        logger.warning("Stock search failed: provider=%s status=%s error=%s", source, code, type(exc).__name__)
        if code != 400:
            with _lock:
                _unavailable[source] = now + 25
        return []
    ttl = 86400 if source == "pixabay" else 1800
    with _lock:
        if len(_cache) >= 512:
            _cache.pop(next(iter(_cache)))
        _cache[cache_key] = (now + ttl, hits)
    return hits
