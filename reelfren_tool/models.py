from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any


@dataclass
class ParsedWatchURL:
    raw: str
    provider: str
    series_id: str
    slug: str
    episode: int | None
    lang: str | None

    @property
    def referer(self) -> str:
        return self.raw


@dataclass
class EpisodeSpec:
    """Parsed --episodes value: all, a single number, or START-END."""

    mode: str
    start: int | None = None
    end: int | None = None
    raw: str = "all"

    def includes(self, number: int) -> bool:
        if self.mode == "all":
            return True
        if self.mode == "single":
            return number == self.start
        assert self.start is not None and self.end is not None
        return self.start <= number <= self.end


@dataclass
class VideoSource:
    url: str
    type: str = "unknown"
    quality_label: str | None = None
    height: int | None = None
    bitrate: int | None = None
    filesize: int | None = None
    server_name: str | None = None
    headers: dict[str, str] = field(default_factory=dict)
    cookies: dict[str, str] | None = None
    episode: int | None = None

    def identity(self) -> str:
        return self.url.split("#", 1)[0]


@dataclass
class EpisodeInfo:
    number: int
    title: str | None = None
    watch_url: str | None = None
    available: bool = True
    season: int | None = None
    vid: str | None = None
    sources: list[VideoSource] = field(default_factory=list)


@dataclass
class SeriesInfo:
    provider: str
    series_id: str
    slug: str
    title: str
    lang: str | None
    input_url: str
    episodes: list[EpisodeInfo] = field(default_factory=list)
    total_episodes: int | None = None
    list_source: str = "unknown"


@dataclass
class ProbeResult:
    episode: int
    sources: list[VideoSource] = field(default_factory=list)
    missing: bool = False
    transient: bool = False
    blocked: bool = False
    error: str | None = None
    total_episodes: int | None = None
    series_title: str | None = None
    page_episodes: list[EpisodeInfo] = field(default_factory=list)
    locked: bool = False


@dataclass
class DownloadOutcome:
    status: str
    path: str | None = None
    size: int | None = None
    error: str | None = None
    quality: str = "unknown"
    source_type: str = "unknown"
    hls_muxed: bool = False


@dataclass
class EpisodeRecord:
    episode: int
    status: str
    quality: str | None = None
    source_type: str | None = None
    file_path: str | None = None
    size: int | None = None
    error: str | None = None
    hls_muxed: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RunSummary:
    input_url: str
    provider: str
    series_id: str
    title: str
    requested_episodes: str
    processed_episodes: int
    successful_downloads: int
    skipped_existing: int
    failed_episodes: list[int]
    missing_episodes: list[int]
    output_folder: str
    episodes: list[EpisodeRecord] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["episodes"] = [record.to_dict() for record in self.episodes]
        return data
