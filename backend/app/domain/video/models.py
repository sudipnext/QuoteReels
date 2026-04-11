"""Video composition domain (resolution, aspect)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class VideoTarget:
    width: int = 1080
    height: int = 1920
