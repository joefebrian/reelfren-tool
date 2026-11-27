from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from reelfren_tool.config import USER_AGENT, discovery_dir, ensure_data_dirs
from reelfren_tool.media_parse import parse_series_html, sources_from_video_payload, walk_sources
from reelfren_tool.models import ProbeResult, VideoSource

_MEDIA_HINTS = (".mp4", ".m3u8", ".ts", ".m4s")
_REDACT = {"cookie", "authorization", "set-cookie", "proxy-authorization"}
_MAX_BODY = 100_000


def discover(
    url: str,
    *,
    headful: bool = False,
    user_data_dir: Path,
    wait_ms: int = 8000,
) -> tuple[Path, dict]:
    """Open a watch URL, log network traffic, and return the discovery report path."""
    ensure_data_dirs()
    report = _capture(url, headful=headful, user_data_dir=user_data_dir, wait_ms=wait_ms)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = discovery_dir() / f"{stamp}.json"
    saved = {key: value for key, value in report.items() if key != "html"}
    path.write_text(json.dumps(saved, indent=2), encoding="utf-8")
    return path, report


def capture_episode(
    url: str,
    episode: int,
    *,
    headful: bool = False,
    user_data_dir: Path,
    wait_ms: int = 8000,
) -> ProbeResult:
    report = _capture(url, headful=headful, user_data_dir=user_data_dir, wait_ms=wait_ms)
    sources = _sources_from_report(report)
    title, episodes, total = parse_series_html(report.get("html") or "")
    blocked = bool(report.get("cloudflare")) and not sources
    missing = not sources and not blocked and not report.get("cloudflare")
    return ProbeResult(
        episode=episode,
        sources=sources,
        missing=missing and not sources,
        blocked=blocked,
        error="Cloudflare check blocked the watch page." if blocked else None,
        total_episodes=total,
        series_title=title,
        page_episodes=episodes,
    )


def _capture(url: str, *, headful: bool, user_data_dir: Path, wait_ms: int) -> dict:
    from playwright.sync_api import sync_playwright

    user_data_dir.mkdir(parents=True, exist_ok=True)
    records: list[dict] = []
    with sync_playwright() as playwright:
        context = _launch(playwright, user_data_dir, headful)
        context.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
        )
        page = context.pages[0] if context.pages else context.new_page()

        def on_response(response):
            record = _record_response(response)
            if record:
                records.append(record)

        page.on("response", on_response)
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=60000)
        except Exception as exc:
            records.append({"url": url, "error": str(exc), "phase": "navigation"})
        page.wait_for_timeout(1500)
        if _is_challenge(page):
            _click_turnstile(page)
            page.wait_for_timeout(max(wait_ms, 4000))
        else:
            page.wait_for_timeout(wait_ms)
        if not _has_media(records):
            _nudge_player(page)
            page.wait_for_timeout(3000)
        html = ""
        try:
            html = page.content()
        except Exception:
            html = ""
        title = ""
        try:
            title = page.title()
        except Exception:
            title = ""
        final_url = page.url
        context.close()
    media, apis = _classify(records)
    return {
        "url": url,
        "final_url": final_url,
        "title": title,
        "captured_at": datetime.now().isoformat(timespec="seconds"),
        "headful": headful,
        "cloudflare": _html_is_challenge(html, title),
        "media_candidates": media,
        "api_candidates": apis,
        "requests": records,
        "html": html if not _html_is_challenge(html, title) else "",
    }


def _launch(playwright, user_data_dir: Path, headful: bool):
    kwargs = dict(
        user_data_dir=str(user_data_dir),
        headless=not headful,
        viewport={"width": 1280, "height": 900},
        user_agent=USER_AGENT,
        ignore_default_args=["--enable-automation"],
        args=["--disable-blink-features=AutomationControlled"],
    )
    try:
        return playwright.chromium.launch_persistent_context(channel="chrome", **kwargs)
    except Exception:
        return playwright.chromium.launch_persistent_context(**kwargs)


def _record_response(response) -> dict | None:
    try:
        url = response.url
        headers = {k.lower(): v for k, v in (response.headers or {}).items()}
    except Exception:
        return None
    content_type = headers.get("content-type", "")
    record = {
        "url": url,
        "status": response.status,
        "content_type": content_type,
        "resource_type": getattr(response.request, "resource_type", ""),
        "method": getattr(response.request, "method", "GET"),
    }
    request_headers = {}
    try:
        request_headers = {
            key: value
            for key, value in response.request.headers.items()
            if key.lower() not in _REDACT
        }
    except Exception:
        request_headers = {}
    record["request_headers"] = request_headers
    if _should_read_body(url, content_type, headers):
        try:
            body = response.text()
        except Exception:
            body = ""
        if body:
            record["body"] = body[:_MAX_BODY]
    return record


def _should_read_body(url: str, content_type: str, headers: dict) -> bool:
    lowered = url.lower()
    if any(hint in lowered for hint in _MEDIA_HINTS):
        return False
    if "json" in content_type or "api.reelfren.net" in lowered:
        length = headers.get("content-length")
        if length and length.isdigit() and int(length) > _MAX_BODY:
            return False
        return True
    return False


def _classify(records: list[dict]) -> tuple[list[str], list[str]]:
    media: list[str] = []
    apis: list[str] = []
    for record in records:
        url = record.get("url") or ""
        lowered = url.lower()
        if any(hint in lowered for hint in _MEDIA_HINTS):
            media.append(url)
        body = record.get("body") or ""
        content_type = record.get("content_type") or ""
        if "api.reelfren.net" in lowered or ("json" in content_type and _looks_like_video_json(body)):
            apis.append(url)
            for source in _sources_from_body(body):
                if source.url not in media:
                    media.append(source.url)
    return _unique(media), _unique(apis)


def _sources_from_report(report: dict) -> list[VideoSource]:
    sources: list[VideoSource] = []
    for record in report.get("requests") or []:
        sources.extend(_sources_from_body(record.get("body") or ""))
        url = record.get("url") or ""
        if any(hint in url.lower() for hint in (".mp4", ".m3u8")):
            sources.extend(walk_sources(url))
    if report.get("html"):
        sources.extend(walk_sources(report["html"]))
    seen: set[str] = set()
    unique: list[VideoSource] = []
    for source in sources:
        if source.identity() in seen:
            continue
        seen.add(source.identity())
        unique.append(source)
    return unique


def _sources_from_body(body: str) -> list[VideoSource]:
    if not body:
        return []
    sources = walk_sources(body)
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        return sources
    if isinstance(payload, dict):
        sources.extend(sources_from_video_payload(payload))
        sources.extend(walk_sources(payload))
    seen: set[str] = set()
    unique: list[VideoSource] = []
    for source in sources:
        if source.identity() in seen:
            continue
        seen.add(source.identity())
        unique.append(source)
    return unique


def _looks_like_video_json(body: str) -> bool:
    lowered = body.lower()
    return any(token in lowered for token in ("videourl", "playurl", "qualitylist", ".m3u8", ".mp4"))


def _has_media(records: list[dict]) -> bool:
    media, _apis = _classify(records)
    return bool(media)


def _is_challenge(page) -> bool:
    try:
        title = page.title()
        html = page.content()
    except Exception:
        return False
    return _html_is_challenge(html, title)


def _html_is_challenge(html: str, title: str) -> bool:
    blob = f"{title}\n{html[:2000]}".lower()
    return "just a moment" in blob or "performing security verification" in blob or "cf-challenge" in blob


def _click_turnstile(page) -> None:
    for _ in range(4):
        clicked = False
        for frame in page.frames:
            if "challenges.cloudflare.com" not in (frame.url or ""):
                continue
            try:
                box = frame.frame_element().bounding_box()
            except Exception:
                box = None
            if not box:
                continue
            page.mouse.click(box["x"] + 28, box["y"] + box["height"] / 2)
            clicked = True
        page.wait_for_timeout(2500)
        if not _is_challenge(page):
            return
        if not clicked:
            return


def _nudge_player(page) -> None:
    for selector in ("video", "button[aria-label*='play' i]", ".vjs-big-play-button"):
        try:
            locator = page.locator(selector).first
            if locator.count():
                locator.click(timeout=1500)
                return
        except Exception:
            continue


def _unique(values: list[str]) -> list[str]:
    seen: set[str] = set()
    unique: list[str] = []
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        unique.append(value)
    return unique
