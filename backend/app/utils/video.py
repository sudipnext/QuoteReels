"""Small video helpers (composition uses :mod:`app.services.video.processing`)."""

from __future__ import annotations


def clamp_duration(value: float, minimum: float = 0.5, maximum: float = 120.0) -> float:
    return max(minimum, min(maximum, value))
