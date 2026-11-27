from __future__ import annotations

from reelfren_tool.extractor.base import is_sereal_cdn
from reelfren_tool.models import ProbeResult, VideoSource


def refine(probe: ProbeResult) -> ProbeResult:
    """Prefer Sereal CDN URLs when the watch URL is a Sereal title."""
    if not probe.sources:
        return probe
    for source in probe.sources:
        if is_sereal_cdn(source.url) and not source.server_name:
            source.server_name = source.server_name or "sereal"
    cdn = [source for source in probe.sources if is_sereal_cdn(source.url)]
    if cdn:
        probe.sources = _dedupe(cdn)
    return probe


def _dedupe(sources: list[VideoSource]) -> list[VideoSource]:
    seen: set[str] = set()
    unique: list[VideoSource] = []
    for source in sources:
        if source.identity() in seen:
            continue
        seen.add(source.identity())
        unique.append(source)
    return unique
