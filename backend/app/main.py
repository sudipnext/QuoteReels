"""
FastAPI application factory and ASGI entrypoint.

From the ``backend`` directory (or use ``uv run --directory backend`` from the repo root)::

    uv run uvicorn asgi:app --reload --host 0.0.0.0 --port 8000

Or, with the working directory set to ``backend``::

    uv run python -m app
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.v1.router import api_router
from app.core.logging import configure_logging
from app.core.settings import get_settings


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.api_title,
        version=settings.api_version,
        docs_url=settings.docs_url,
        redoc_url=settings.redoc_url,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(api_router, prefix=settings.api_v1_prefix)

    dist = settings.resolved_frontend_dist
    if dist.is_dir():
        app.mount(
            settings.studio_ui_mount_path,
            StaticFiles(directory=str(dist), html=True),
            name="studio_ui",
        )

    return app


app = create_app()
