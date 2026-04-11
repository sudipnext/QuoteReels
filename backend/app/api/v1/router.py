"""Aggregate all v1 API routers."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1.endpoints import studio

api_router = APIRouter()
api_router.include_router(studio.router, prefix="/studio", tags=["studio"])
