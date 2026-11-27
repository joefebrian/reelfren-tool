from __future__ import annotations

import json
import re
from html import unescape
from urllib.parse import urljoin

from reelfren_tool.models import EpisodeInfo, VideoSource

_MEDIA_RE = re.compile(
    r"https?://[^\s\"'<>\\]+?\.(?:mp4|m3u8|ts|m4s)(?:\?[^\s\"'<>\\]*)?",
    re.IGNORECASE,
)
_HEIGHT_RE = re.compile(r"(?<!\d)(2160|1440|1080|720|540|480|360|240)\s*p\b", re.I)
_SOURCE_KEYS = {
    "url",
    "src",
    "playurl",
    "videourl",
    "source",
    "file",
    "mp4",
    "m3u8",
    "play_url",
    "video_url",
    "fileurl",
    "streamurl",
    "stream_url",
    "downloadurl",
    "download_url",
    "fallbackurl",
}
_TITLE_RE = re.compile(r"<title>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_EPISODE_TITLE_RE = re.compile(
    r"\s+episode\s+\d+.*$",
    re.IGNORECASE,
)


def media_type_for(url: str, fmt: str | None = None) -> str:
    kind = (fmt or "").lower()
    path = url.lower().split("?", 1)[0].split("#", 1)[0]
    if "m3u8" in kind or "mpegurl" in kind or path.endswith(".m3u8"):
        return "hls"
    if path.endswith(".ts") or path.endswith(".m4s"):
        return "segment"
    if "mp4" in kind or path.endswith(".mp4"):
        return "mp4"
    if path.startswith("http"):
        return "unknown"
    return "unknown"


def quality_and_server(label: str | None) -> tuple[str | None, str | None]:
    if not label:
        return None, None
    text = label.strip()
    if not text:
        return None, None
    if _HEIGHT_RE.search(text) or text.lower() in {"sd", "hd", "fhd", "uhd", "4k"}:
        if _HEIGHT_RE.search(text):
            match = _HEIGHT_RE.search(text)
            assert match is not None
            return f"{match.group(1)}p", None
        return text.lower(), None
    return None, text


def source_from_url(
    url: str,
    *,
    fmt: str | None = None,
    label: str | None = None,
    height: int | None = None,
    bitrate: int | None = None,
    filesize: int | None = None,
    server_name: str | None = None,
    headers: dict[str, str] | None = None,
    episode: int | None = None,
) -> VideoSource:
    quality, brand = quality_and_server(label)
    if height is None and quality and quality.endswith("p") and quality[:-1].isdigit():
        height = int(quality[:-1])
    return VideoSource(
        url=url,
        type=media_type_for(url, fmt),
        quality_label=quality,
        height=height,
        bitrate=bitrate,
        filesize=filesize,
        server_name=server_name or brand,
        headers=dict(headers or {}),
        episode=episode,
    )


def dedupe_sources(sources: list[VideoSource]) -> list[VideoSource]:
    seen: set[str] = set()
    unique: list[VideoSource] = []
    for source in sources:
        key = source.identity()
        if not key or key in seen:
            continue
        seen.add(key)
        unique.append(source)
    return unique


def sources_from_video_payload(data: dict, *, headers: dict[str, str] | None = None) -> list[VideoSource]:
    sources: list[VideoSource] = []
    episode = _as_int(data.get("episodeNumber") or data.get("episode"))
    for item in data.get("qualityList") or []:
        if not isinstance(item, dict):
            continue
        label = _as_str(item.get("label") or item.get("quality") or item.get("resolution"))
        fmt = _as_str(item.get("format") or item.get("type"))
        height = _as_int(item.get("height"))
        bitrate = _as_int(item.get("bitrate") or item.get("bandwidth"))
        filesize = _as_int(item.get("filesize") or item.get("size"))
        for key in ("url", "fallbackUrl", "src"):
            raw = item.get(key)
            if isinstance(raw, str) and raw.startswith("http"):
                sources.append(
                    source_from_url(
                        raw,
                        fmt=fmt,
                        label=label,
                        height=height,
                        bitrate=bitrate,
                        filesize=filesize,
                        headers=headers,
                        episode=episode,
                    )
                )
    video_url = data.get("videoUrl") or data.get("playUrl") or data.get("url")
    if isinstance(video_url, str) and video_url.startswith("http"):
        sources.append(
            source_from_url(
                video_url,
                fmt=_as_str(data.get("format")),
                label=_as_str(data.get("quality") or data.get("qualityLabel")),
                height=_as_int(data.get("height")),
                headers=headers,
                episode=episode,
            )
        )
    return dedupe_sources(sources)


def walk_sources(node, *, base_url: str | None = None, headers: dict[str, str] | None = None) -> list[VideoSource]:
    found: list[VideoSource] = []

    def visit(value, label: str | None = None, fmt: str | None = None, height: int | None = None):
        if isinstance(value, dict):
            local_label = _as_str(
                value.get("label")
                or value.get("quality")
                or value.get("qualityLabel")
                or value.get("resolution")
                or value.get("definition")
            )
            local_fmt = _as_str(value.get("format") or value.get("type") or value.get("mime"))
            local_height = _as_int(value.get("height") or value.get("videoHeight"))
            for key, item in value.items():
                normalized = key.lower().replace("-", "").replace("_", "")
                if normalized in _SOURCE_KEYS and isinstance(item, str):
                    url = _absolute(item, base_url)
                    if url:
                        found.append(
                            source_from_url(
                                url,
                                fmt=local_fmt or fmt,
                                label=local_label or label,
                                height=local_height or height,
                                headers=headers,
                            )
                        )
                else:
                    visit(item, local_label or label, local_fmt or fmt, local_height or height)
        elif isinstance(value, list):
            for item in value:
                visit(item, label, fmt, height)
        elif isinstance(value, str):
            for match in _MEDIA_RE.findall(value):
                found.append(source_from_url(match, fmt=fmt, label=label, height=height, headers=headers))

    visit(node)
    return dedupe_sources(found)


def parse_series_html(html: str) -> tuple[str | None, list[EpisodeInfo], int | None]:
    """Pull the series title and episode list out of a watch-page payload."""
    if not html or "Just a moment" in html[:500]:
        return None, [], None
    text = html.replace('\\"', '"').replace("\\/", "/")
    title = _title_from_document(html) or _title_from_document(text)
    detail = _find_detail_object(text)
    episodes: list[EpisodeInfo] = []
    total: int | None = None
    if detail:
        detail_title = _as_str(detail.get("title"))
        if detail_title and not detail_title.lower().startswith("episode "):
            title = detail_title
        total = _as_int(detail.get("episodes") or detail.get("totalEpisodes"))
        videos = detail.get("videos") or detail.get("episodeList") or []
        if isinstance(videos, list):
            for item in videos:
                if not isinstance(item, dict):
                    continue
                number = _as_int(item.get("episode") or item.get("episodeNumber") or item.get("ep"))
                if not number:
                    continue
                available = item.get("available")
                episodes.append(
                    EpisodeInfo(
                        number=number,
                        title=_as_str(item.get("title")),
                        available=True if available is None else bool(available),
                        vid=_as_str(item.get("vid")),
                    )
                )
        if total is None and episodes:
            total = max(item.number for item in episodes)
    return title, episodes, total


def _find_detail_object(text: str) -> dict | None:
    key = '"detail":'
    start = 0
    while True:
        index = text.find(key, start)
        if index < 0:
            return None
        obj = _json_object_at(text, text.find("{", index))
        start = index + len(key)
        if isinstance(obj, dict) and ("videos" in obj or "title" in obj or "episodes" in obj):
            return obj
    return None


def _json_object_at(text: str, start: int) -> dict | None:
    if start < 0 or start >= len(text) or text[start] != "{":
        return None
    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                blob = text[start : index + 1]
                try:
                    value = json.loads(blob)
                except json.JSONDecodeError:
                    return None
                return value if isinstance(value, dict) else None
    return None


def _title_from_document(html: str) -> str | None:
    match = _TITLE_RE.search(html)
    if not match:
        return None
    title = unescape(match.group(1)).strip()
    title = _EPISODE_TITLE_RE.sub("", title)
    title = re.sub(r"\s*\|\s*ReelFren\s*$", "", title, flags=re.IGNORECASE).strip()
    if not title or title.lower() in {"just a moment...", "reelfren"}:
        return None
    return title


def _absolute(value: str, base_url: str | None) -> str | None:
    text = value.strip()
    if text.startswith("http://") or text.startswith("https://"):
        return text
    if base_url and text.startswith("/"):
        return urljoin(base_url, text)
    return None


def _as_int(value) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def _as_str(value) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None
