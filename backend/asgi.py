"""
ASGI entry for the FastAPI studio app.

Adds this directory to ``sys.path`` so ``app`` (FastAPI) and sibling packages
(``api``, ``coverr``, ``services``, …) import correctly.

From the ``backend`` directory::

    uv run uvicorn asgi:app --reload --host 0.0.0.0 --port 8000

From the repository root::

    uv run --directory backend uvicorn asgi:app --reload --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import sys
from pathlib import Path

_BACKEND = Path(__file__).resolve().parent
_REPO = _BACKEND.parent
for p in (_BACKEND, _REPO):
    s = str(p)
    if s not in sys.path:
        sys.path.insert(0, s)

from app.main import app  # noqa: E402

__all__ = ["app"]
