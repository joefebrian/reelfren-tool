from __future__ import annotations

import re

from reelfren_tool.models import VideoSource

_LABEL_HEIGHT = re.compile(r"(?<!\d)(2160|1440|1080|720|540|480|360|240)\s*p\b", re.I)
_LADDER = (2160, 1440, 1080, 720, 540, 480, 360, 240)
_TYPE_RANK = {"mp4": 3, "hls": 2, "unknown": 1, "segment": 0}


def explicit_height(source: VideoSource) -> int | None:
    """Resolution only when the source says so. Brand names are not resolutions."""
    if source.height and source.height > 0:
        return int(source.height)
    if source.quality_label:
        match = _LABEL_HEIGHT.search(source.quality_label)
        if match:
            return int(match.group(1))
    return None


def resolution_bucket(height: int) -> int:
    for known in _LADDER:
        if abs(height - known) / known <= 0.08:
            return known
    return height


def display_quality(source: VideoSource) -> str:
    height = explicit_height(source)
    if source.quality_label and _LABEL_HEIGHT.search(source.quality_label):
        match = _LABEL_HEIGHT.search(source.quality_label)
        assert match is not None
        return f"{match.group(1)}p"
    if height:
        return f"{height}p"
    return "unknown"


def rank_sources(sources: list[VideoSource], mode: str = "best") -> list[VideoSource]:
    chosen = [source for source in sources if source.type != "segment" and source.url]
    if mode == "mp4-only":
        chosen = [source for source in chosen if source.type == "mp4"]
    chosen.sort(key=_score, reverse=True)
    return chosen


def select_source(sources: list[VideoSource], mode: str = "best") -> VideoSource | None:
    ranked = rank_sources(sources, mode)
    return ranked[0] if ranked else None


def _score(source: VideoSource) -> tuple:
    height = explicit_height(source) or 0
    type_rank = _TYPE_RANK.get(source.type, 0)
    bitrate = source.bitrate or 0
    filesize = source.filesize or 0
    if height:
        return (resolution_bucket(height), type_rank, bitrate, filesize)
    return (0, bitrate, filesize, type_rank)
