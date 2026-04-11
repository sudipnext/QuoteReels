"""Shared types for stock video integrations."""

from __future__ import annotations

from typing import Any, Optional, TypedDict


class StockVideoUrls(TypedDict, total=False):
    high_quality: Optional[str]
    standard: Optional[str]
    preview: Optional[str]


StockVideoResult = Optional[dict[str, Any]]
