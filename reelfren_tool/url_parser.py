from __future__ import annotations

import re
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from reelfren_tool.models import EpisodeSpec, ParsedWatchURL

WATCH_RE = re.compile(
    r"^https?://(?:www\.)?reelfren\.net/watch/"
    r"(?P<provider>[A-Za-z0-9_-]+)/(?P<series_id>\d+)-(?P<slug>[^/?#]+)/?",
    re.IGNORECASE,
)

EPISODE_RE = re.compile(r"^\d+$")
RANGE_RE = re.compile(r"^(\d+)\s*-\s*(\d+)$")
_REELFREN_HOSTS = {"reelfren.net", "www.reelfren.net"}


class UrlParseError(ValueError):
    pass


def normalize_reelfren_url(url: str) -> str:
    """Turn a drama page URL into a watch URL and fill ep=1 and lang=en when absent."""
    raw = (url or "").strip()
    if not raw:
        return raw
    parts = urlparse(raw)
    host = (parts.hostname or "").lower()
    if host not in _REELFREN_HOSTS:
        return raw
    segments = parts.path.split("/")
    if len(segments) < 3 or segments[1].lower() not in {"drama", "watch"}:
        return raw
    segments[1] = "watch"
    while len(segments) > 1 and segments[-1] == "":
        segments.pop()
    pairs = parse_qsl(parts.query, keep_blank_values=True)
    names = {name.lower() for name, _value in pairs}
    if "ep" not in names and "episode" not in names:
        pairs.append(("ep", "1"))
    if "lang" not in names and "language" not in names:
        pairs.append(("lang", "en"))
    return urlunparse(
        (
            parts.scheme,
            parts.netloc,
            "/".join(segments),
            parts.params,
            urlencode(pairs),
            parts.fragment,
        )
    )


def parse_watch_url(url: str) -> ParsedWatchURL:
    raw = (url or "").strip()
    match = WATCH_RE.match(raw)
    if not match:
        raise UrlParseError(
            "Expected a ReelFren watch URL like "
            "https://reelfren.net/watch/<provider>/<id>-<slug>?ep=1&lang=en"
        )
    query = dict(parse_qsl(urlparse(raw).query, keep_blank_values=True))
    episode = _optional_int(query.get("ep") or query.get("episode"))
    lang = query.get("lang") or query.get("language")
    if lang:
        lang = lang.strip() or None
    return ParsedWatchURL(
        raw=raw,
        provider=match.group("provider"),
        series_id=match.group("series_id"),
        slug=match.group("slug"),
        episode=episode,
        lang=lang,
    )


def with_episode(parsed: ParsedWatchURL, episode: int, lang: str | None = None) -> str:
    parts = urlparse(parsed.raw)
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    query["ep"] = str(episode)
    if lang:
        query["lang"] = lang
    return urlunparse(parts._replace(query=urlencode(query)))


def parse_episode_spec(value: str) -> EpisodeSpec:
    text = (value or "").strip().lower()
    if text in {"", "all", "*"}:
        return EpisodeSpec(mode="all", raw="all")
    if EPISODE_RE.match(text):
        number = int(text)
        if number < 1:
            raise UrlParseError("Episode numbers start at 1.")
        return EpisodeSpec(mode="single", start=number, end=number, raw=str(number))
    match = RANGE_RE.match(text)
    if match:
        start, end = int(match.group(1)), int(match.group(2))
        if start < 1 or end < 1:
            raise UrlParseError("Episode numbers start at 1.")
        if end < start:
            raise UrlParseError("Episode range end is before the start.")
        return EpisodeSpec(mode="range", start=start, end=end, raw=f"{start}-{end}")
    raise UrlParseError(
        "Episodes must be 'all', a number like '3', or a range like '1-10'."
    )


def _optional_int(value: str | None) -> int | None:
    if value is None or not str(value).strip():
        return None
    text = str(value).strip()
    if not text.isdigit():
        return None
    return int(text)
