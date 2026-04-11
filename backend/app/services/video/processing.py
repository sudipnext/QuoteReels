"""9:16 vertical processing: crop + scale without stretching."""

from __future__ import annotations

from typing import Tuple

from moviepy import VideoFileClip


def crop_resize_vertical(
    clip: VideoFileClip,
    target_size: Tuple[int, int] = (1080, 1920),
) -> VideoFileClip:
    target_w, target_h = target_size
    target_ratio = target_w / target_h
    clip_ratio = clip.w / clip.h

    if clip_ratio > target_ratio:
        new_width = int(clip.h * target_ratio)
        x1 = int((clip.w - new_width) / 2)
        x2 = x1 + new_width
        y1, y2 = 0, clip.h
    else:
        new_height = int(clip.w / target_ratio)
        y1 = int((clip.h - new_height) / 2)
        y2 = y1 + new_height
        x1, x2 = 0, clip.w

    x1 = max(0, x1)
    y1 = max(0, y1)
    x2 = min(clip.w, x2)
    y2 = min(clip.h, y2)

    cropped = clip.cropped(x1=x1, y1=y1, x2=x2, y2=y2)
    return cropped.resized(new_size=target_size)
