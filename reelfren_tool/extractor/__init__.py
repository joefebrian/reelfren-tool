from __future__ import annotations

from pathlib import Path

import httpx

from reelfren_tool.extractor.http_extractor import fetch_episode
from reelfren_tool.extractor.playwright_extractor import capture_episode
from reelfren_tool.extractor.sereal import refine
from reelfren_tool.models import ParsedWatchURL, ProbeResult
from reelfren_tool.url_parser import with_episode


def extract_episode(
    parsed: ParsedWatchURL,
    episode: int,
    *,
    server: str = "1",
    cookies_path: Path | None = None,
    client: httpx.Client | None = None,
    fetch_page: bool = False,
    allow_browser: bool = True,
    headful: bool = False,
    user_data_dir: Path | None = None,
) -> ProbeResult:
    """Resolve one episode. Uses the video API first, then Playwright if the API is blocked."""
    probe = fetch_episode(
        parsed,
        episode,
        server=server,
        cookies_path=cookies_path,
        client=client,
        fetch_page=fetch_page,
    )
    probe = _refine(parsed, probe)
    if probe.sources or probe.missing or not probe.blocked or not allow_browser or user_data_dir is None:
        return probe
    browser_probe = capture_episode(
        with_episode(parsed, episode, parsed.lang),
        episode,
        headful=headful,
        user_data_dir=user_data_dir,
    )
    if probe.total_episodes and not browser_probe.total_episodes:
        browser_probe.total_episodes = probe.total_episodes
    if probe.series_title and not browser_probe.series_title:
        browser_probe.series_title = probe.series_title
    return _refine(parsed, browser_probe)


def _refine(parsed: ParsedWatchURL, probe: ProbeResult) -> ProbeResult:
    if parsed.provider.lower() == "sereal":
        return refine(probe)
    return probe
