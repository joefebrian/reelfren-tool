from __future__ import annotations

from reelfren_tool.models import ProbeResult

SEREAL_CDN_MARKERS = ("serealplus.com", "serealshort.com", "new-media-video")


def is_sereal_cdn(url: str) -> bool:
    host = url.lower()
    return any(marker in host for marker in SEREAL_CDN_MARKERS)


def empty_probe(episode: int, **kwargs) -> ProbeResult:
    return ProbeResult(episode=episode, **kwargs)
