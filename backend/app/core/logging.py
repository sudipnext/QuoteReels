"""Application logging defaults."""

from __future__ import annotations

import logging
import os


def configure_logging(level: int | None = None) -> None:
    """Idempotent basic logging setup (call from ``main`` / CLI)."""
    if level is None:
        level = logging.DEBUG if os.getenv("DEBUG", "").lower() in ("1", "true", "yes") else logging.INFO
    root = logging.getLogger()
    if root.handlers:
        return
    logging.basicConfig(
        level=level,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )
