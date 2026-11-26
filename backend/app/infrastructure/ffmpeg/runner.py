"""Run ffmpeg and inspect local media."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess


def run_ffmpeg(
    args: list[str], *, cwd: Path | None = None, timeout: float = 180,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *args],
        check=True, capture_output=True, text=True, cwd=cwd, timeout=timeout,
    )


def media_duration(path: Path, kind: str) -> float:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,duration:format=duration",
         "-of", "json", str(path)],
        check=True, capture_output=True, text=True, timeout=10,
    )
    data = json.loads(result.stdout)
    for stream in data.get("streams", []):
        if stream.get("codec_type") == kind:
            for value in (stream.get("duration"), data.get("format", {}).get("duration")):
                if value not in (None, "N/A") and float(value) > 0:
                    return float(value)
    raise ValueError(f"Media has no playable {kind} stream")
