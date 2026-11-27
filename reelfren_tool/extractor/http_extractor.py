from __future__ import annotations

from pathlib import Path

import httpx

from reelfren_tool.api import video_api_url
from reelfren_tool.config import SITE_ORIGIN, TRANSIENT_STATUSES, USER_AGENT
from reelfren_tool.cookies import cookie_header_for_url, load_netscape_cookies
from reelfren_tool.media_parse import parse_series_html, sources_from_video_payload
from reelfren_tool.models import ParsedWatchURL, ProbeResult
from reelfren_tool.url_parser import with_episode


def fetch_episode(
    parsed: ParsedWatchURL,
    episode: int,
    *,
    server: str = "1",
    cookies_path: Path | None = None,
    client: httpx.Client | None = None,
    fetch_page: bool = False,
    timeout: float = 30.0,
) -> ProbeResult:
    """Ask the ReelFren video API for one episode. Optionally read the watch page."""
    lang = parsed.lang or "en"
    watch_url = with_episode(parsed, episode, lang)
    headers = _headers(watch_url, cookies_path)
    own_client = client is None
    http = client or httpx.Client(follow_redirects=True, timeout=timeout)
    try:
        api_url = video_api_url(parsed.provider, parsed.series_id, episode, lang, server)
        try:
            response = http.get(api_url, headers=headers)
        except httpx.HTTPError as exc:
            return ProbeResult(episode=episode, transient=True, error=f"Network error: {exc}")
        probe = _probe_from_response(episode, response, headers)
        if fetch_page and probe.series_title is None:
            _attach_page(http, watch_url, headers, probe)
        return probe
    finally:
        if own_client:
            http.close()


def _probe_from_response(
    episode: int,
    response: httpx.Response,
    headers: dict[str, str],
) -> ProbeResult:
    status = response.status_code
    if status in TRANSIENT_STATUSES:
        return ProbeResult(episode=episode, transient=True, error=f"HTTP {status} from video API.")
    if status == 403:
        return ProbeResult(
            episode=episode,
            blocked=True,
            error="Video API returned HTTP 403.",
        )
    if status == 404:
        return ProbeResult(episode=episode, missing=True, error="Episode was not found.")
    if status == 400:
        return ProbeResult(episode=episode, missing=True, error=_error_message(response) or "Episode was not found.")
    if status != 200:
        return ProbeResult(episode=episode, error=f"HTTP {status} from video API.")
    try:
        payload = response.json()
    except ValueError:
        return ProbeResult(episode=episode, error="Video API did not return JSON.")
    if not isinstance(payload, dict):
        return ProbeResult(episode=episode, error="Video API returned an unexpected payload.")
    if payload.get("error") and not (payload.get("videoUrl") or payload.get("qualityList")):
        return ProbeResult(
            episode=episode,
            missing=True,
            error=str(payload.get("error")),
        )
    sources = sources_from_video_payload(payload, headers={"Referer": headers.get("Referer", SITE_ORIGIN)})
    total = payload.get("totalEpisodes")
    total_episodes = int(total) if isinstance(total, int) else None
    locked = bool(payload.get("locked")) and not sources
    if locked or not sources:
        return ProbeResult(
            episode=episode,
            missing=True,
            locked=locked,
            total_episodes=total_episodes,
            error="Episode is locked." if locked else "No downloadable media URL in the video API response.",
        )
    return ProbeResult(
        episode=episode,
        sources=sources,
        total_episodes=total_episodes,
        series_title=_series_title(payload),
    )


def _attach_page(client: httpx.Client, watch_url: str, headers: dict[str, str], probe: ProbeResult) -> None:
    try:
        response = client.get(watch_url, headers={**headers, "Accept": "text/html"})
    except httpx.HTTPError:
        return
    if response.status_code != 200:
        return
    title, episodes, total = parse_series_html(response.text)
    if title:
        probe.series_title = title
    if episodes:
        probe.page_episodes = episodes
    if total and not probe.total_episodes:
        probe.total_episodes = total


def _headers(watch_url: str, cookies_path: Path | None) -> dict[str, str]:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
        "Referer": watch_url,
        "Origin": SITE_ORIGIN,
    }
    if cookies_path:
        cookie = cookie_header_for_url(load_netscape_cookies(cookies_path), watch_url)
        if cookie:
            headers["Cookie"] = cookie
    return headers


def _series_title(payload: dict) -> str | None:
    for key in ("seriesTitle", "dramaTitle", "bookName", "seriesName"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip() and not value.lower().startswith("episode "):
            return value.strip()
    return None


def _error_message(response: httpx.Response) -> str | None:
    try:
        payload = response.json()
    except ValueError:
        return None
    if isinstance(payload, dict) and payload.get("error"):
        return str(payload["error"])
    return None
