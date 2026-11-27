from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Callable

import httpx

from reelfren_tool.config import ensure_data_dirs
from reelfren_tool.downloader import (
    DownloadCancelled,
    DownloadError,
    download_mp4,
    probe_media_length,
)
from reelfren_tool.episode_resolver import resolve_episodes
from reelfren_tool.extractor import extract_episode
from reelfren_tool.filename_utils import (
    build_episode_filename,
    human_title_from_slug,
    sanitize_component,
    unique_path,
)
from reelfren_tool.hls import HlsError, download_hls
from reelfren_tool.models import (
    EpisodeInfo,
    EpisodeRecord,
    EpisodeSpec,
    ParsedWatchURL,
    ProbeResult,
    RunSummary,
    VideoSource,
)
from reelfren_tool.probe import probe_video_height
from reelfren_tool.quality_selector import display_quality, rank_sources
from reelfren_tool.url_parser import parse_episode_spec, parse_watch_url, with_episode

LogFn = Callable[[str], None]
ProgressFn = Callable[[int, int | None], None]
CancelFn = Callable[[], bool]


def list_series(
    url: str,
    *,
    max_episodes: int = 200,
    server: str = "1",
    cookies_path: Path | None = None,
    headful: bool = False,
    user_data_dir: Path | None = None,
) -> tuple[ParsedWatchURL, str, list[EpisodeInfo], str]:
    parsed = parse_watch_url(url)
    spec = EpisodeSpec(mode="all", raw="all")

    def fetch(episode: int) -> ProbeResult:
        return extract_episode(
            parsed,
            episode,
            server=server,
            cookies_path=cookies_path,
            fetch_page=True,
            allow_browser=user_data_dir is not None,
            headful=headful,
            user_data_dir=user_data_dir,
        )

    title, episodes, source = resolve_episodes(
        spec,
        fetch=fetch,
        fallback_episode=parsed.episode,
        max_episodes=max_episodes,
        consecutive_misses=3,
        delay=0,
        max_retries=2,
        retry_backoff=0.5,
    )
    folder_title = title or human_title_from_slug(parsed.slug)
    return parsed, folder_title, episodes, source


def run_download(
    url: str,
    *,
    episodes: str = "all",
    quality: str = "best",
    output: Path,
    delay: float = 2.0,
    max_retries: int = 3,
    cookies_path: Path | None = None,
    user_data_dir: Path | None = None,
    headful: bool = False,
    force: bool = False,
    max_episodes: int = 200,
    consecutive_misses: int = 3,
    server: str = "1",
    log: LogFn | None = None,
    progress: ProgressFn | None = None,
    cancel_check: CancelFn | None = None,
) -> RunSummary:
    ensure_data_dirs()
    parsed = parse_watch_url(url)
    spec = parse_episode_spec(episodes)
    mode = _quality_mode(quality)
    logger = log or (lambda _message: None)
    output.mkdir(parents=True, exist_ok=True)

    logger(f"Watch URL provider={parsed.provider} id={parsed.series_id} ep={parsed.episode or 1}")
    with httpx.Client(follow_redirects=True, timeout=30.0) as client:
        def fetch(episode: int) -> ProbeResult:
            _raise_if_cancelled(cancel_check)
            return extract_episode(
                parsed,
                episode,
                server=server,
                cookies_path=cookies_path,
                client=client,
                fetch_page=episode == (parsed.episode or spec.start or 1),
                allow_browser=True,
                headful=headful,
                user_data_dir=user_data_dir,
            )

        title, planned, list_source = resolve_episodes(
            spec,
            fetch=fetch,
            fallback_episode=parsed.episode,
            max_episodes=max_episodes,
            consecutive_misses=consecutive_misses,
            delay=delay,
            max_retries=max_retries,
        )
    series_title = title or human_title_from_slug(parsed.slug)
    folder = output / sanitize_component(series_title)
    folder.mkdir(parents=True, exist_ok=True)
    logger(f"Title: {series_title}")
    logger(f"Episode list source: {list_source}. Queued {len(planned)} episode(s).")
    logger(f"Output: {folder}")

    records: list[EpisodeRecord] = []
    try:
        for index, episode in enumerate(planned):
            _raise_if_cancelled(cancel_check)
            if index:
                logger(f"Waiting {delay:g}s before the next episode.")
                _sleep_cancellable(delay, cancel_check)
            logger(f"Episode {episode.number} ({index + 1}/{len(planned)})")
            records.append(
                _process_episode(
                    parsed,
                    episode,
                    folder=folder,
                    mode=mode,
                    server=server,
                    cookies_path=cookies_path,
                    headful=headful,
                    user_data_dir=user_data_dir,
                    force=force,
                    max_retries=max_retries,
                    log=logger,
                    progress=progress,
                    cancel_check=cancel_check,
                )
            )
    except DownloadCancelled:
        logger("Cancelled. Writing a summary for the episodes that finished.")

    summary = _build_summary(parsed, series_title, spec.raw, folder, records)
    summary_path = folder / "download_summary.json"
    summary_path.write_text(json.dumps(summary.to_dict(), indent=2), encoding="utf-8")
    logger(f"Summary written to {summary_path}")
    return summary


def _process_episode(
    parsed: ParsedWatchURL,
    episode: EpisodeInfo,
    *,
    folder: Path,
    mode: str,
    server: str,
    cookies_path: Path | None,
    headful: bool,
    user_data_dir: Path | None,
    force: bool,
    max_retries: int,
    log: LogFn,
    progress: ProgressFn | None,
    cancel_check: CancelFn | None,
) -> EpisodeRecord:
    if not episode.available:
        log(f"EP{episode.number:02d} is not in the episode list.")
        return EpisodeRecord(
            episode=episode.number,
            status="missing",
            error="Episode is not available.",
        )
    sources = list(episode.sources)
    if not sources:
        probe = _extract_with_retry(
            parsed,
            episode.number,
            server=server,
            cookies_path=cookies_path,
            headful=headful,
            user_data_dir=user_data_dir,
            max_retries=max_retries,
            cancel_check=cancel_check,
        )
        if probe.transient:
            log(f"EP{episode.number:02d} failed: {probe.error}")
            return EpisodeRecord(
                episode=episode.number,
                status="failed",
                error=probe.error,
            )
        if probe.missing or not probe.sources:
            log(f"EP{episode.number:02d} is missing. {probe.error or ''}".strip())
            return EpisodeRecord(
                episode=episode.number,
                status="missing",
                error=probe.error or "No media URL.",
            )
        sources = probe.sources

    ranked = rank_sources(sources, mode)
    if not ranked:
        message = "No MP4 source matched --quality mp4-only." if mode == "mp4-only" else "No downloadable source."
        log(f"EP{episode.number:02d} {message}")
        return EpisodeRecord(episode=episode.number, status="failed", error=message)

    referer = with_episode(parsed, episode.number, parsed.lang)
    errors: list[str] = []
    for source in ranked if mode == "auto" else ranked[:1]:
        quality = display_quality(source)
        filename = build_episode_filename(episode.number, quality, episode.season)
        dest = folder / filename
        try:
            outcome, final_path, size, hls_muxed, quality = _download_source(
                source,
                dest,
                referer=referer,
                cookies_path=cookies_path,
                force=force,
                max_retries=max_retries,
                progress=progress,
                cancel_check=cancel_check,
                log=log,
            )
        except DownloadCancelled:
            raise
        except (DownloadError, HlsError, OSError) as exc:
            errors.append(str(exc))
            log(f"EP{episode.number:02d} source failed: {exc}")
            if mode != "auto":
                break
            continue
        log(f"EP{episode.number:02d} {outcome} {final_path.name} ({size} bytes, {quality})")
        return EpisodeRecord(
            episode=episode.number,
            status=outcome,
            quality=quality,
            source_type="hls" if hls_muxed else source.type,
            file_path=str(final_path),
            size=size,
            hls_muxed=hls_muxed,
        )
    return EpisodeRecord(
        episode=episode.number,
        status="failed",
        error="; ".join(errors) or "Download failed.",
    )


def _download_source(
    source: VideoSource,
    dest: Path,
    *,
    referer: str,
    cookies_path: Path | None,
    force: bool,
    max_retries: int,
    progress: ProgressFn | None,
    cancel_check: CancelFn | None,
    log: LogFn,
) -> tuple[str, Path, int, bool, str]:
    quality = display_quality(source)
    headers = dict(source.headers)
    headers.setdefault("Referer", referer)
    if source.type == "hls":
        if dest.exists() and not force and dest.stat().st_size > 0:
            return "skipped", dest, dest.stat().st_size, True, quality
        target = dest if not dest.exists() else unique_path(dest)
        log(f"Muxing HLS into {target.name}")
        download_hls(
            source.url,
            target,
            referer=referer,
            cookies_path=cookies_path,
            extra_headers=headers,
        )
        return "downloaded", target, target.stat().st_size, True, quality

    if source.type not in {"mp4", "unknown"}:
        raise DownloadError(f"Unsupported source type {source.type}.")

    if not force:
        skipped = _skip_matching_sibling(dest, source, referer, cookies_path, headers)
        if skipped is not None:
            sibling, size, sibling_quality = skipped
            if progress:
                progress(size, size)
            return "skipped", sibling, size, False, sibling_quality

    if not force and dest.exists():
        dest = unique_path(dest)

    status, size = download_mp4(
        source.url,
        dest,
        referer=referer,
        cookies_path=cookies_path,
        extra_headers=headers,
        force=force,
        max_retries=max_retries,
        progress=progress,
        cancel_check=cancel_check,
    )
    final = dest
    quality, final = _apply_probed_quality(final, quality)
    if final != dest:
        size = final.stat().st_size
    return status, final, size, False, quality


def _extract_with_retry(
    parsed: ParsedWatchURL,
    episode: int,
    *,
    server: str,
    cookies_path: Path | None,
    headful: bool,
    user_data_dir: Path | None,
    max_retries: int,
    cancel_check: CancelFn | None,
) -> ProbeResult:
    last: ProbeResult | None = None
    for attempt in range(max_retries + 1):
        _raise_if_cancelled(cancel_check)
        probe = extract_episode(
            parsed,
            episode,
            server=server,
            cookies_path=cookies_path,
            fetch_page=False,
            allow_browser=attempt == max_retries,
            headful=headful,
            user_data_dir=user_data_dir,
        )
        if not probe.transient:
            return probe
        last = probe
        if attempt < max_retries:
            _sleep_cancellable(2**attempt, cancel_check)
    assert last is not None
    return last


def _skip_matching_sibling(
    dest: Path,
    source: VideoSource,
    referer: str,
    cookies_path: Path | None,
    headers: dict[str, str],
) -> tuple[Path, int, str] | None:
    prefix = dest.name.split("_", 1)[0] + "_"
    siblings = sorted(dest.parent.glob(prefix + "*.mp4"))
    if not siblings:
        return None
    expected = probe_media_length(
        source.url,
        referer=referer,
        cookies_path=cookies_path,
        extra_headers=headers,
    )
    if expected is None:
        return None
    for sibling in siblings:
        if sibling.stat().st_size == expected:
            quality = sibling.stem.split("_")[-1] or "unknown"
            return sibling, expected, quality
    return None


def _apply_probed_quality(path: Path, quality: str) -> tuple[str, Path]:
    if quality != "unknown" or not path.exists():
        return quality, path
    height = probe_video_height(path)
    if not height:
        return quality, path
    probed = f"{height}p"
    renamed = path.with_name(build_episode_filename_from_existing(path.name, probed))
    if renamed == path:
        return probed, path
    if renamed.exists():
        renamed = unique_path(renamed)
    path.replace(renamed)
    return probed, renamed


def build_episode_filename_from_existing(filename: str, quality: str) -> str:
    stem = filename[:-4] if filename.lower().endswith(".mp4") else filename
    prefix, _sep, _old = stem.rpartition("_")
    if not prefix:
        return f"{stem}_{quality}.mp4"
    return f"{prefix}_{quality}.mp4"


def _build_summary(
    parsed: ParsedWatchURL,
    title: str,
    requested: str,
    folder: Path,
    records: list[EpisodeRecord],
) -> RunSummary:
    return RunSummary(
        input_url=parsed.raw,
        provider=parsed.provider,
        series_id=parsed.series_id,
        title=title,
        requested_episodes=requested,
        processed_episodes=len(records),
        successful_downloads=sum(1 for record in records if record.status == "downloaded"),
        skipped_existing=sum(1 for record in records if record.status == "skipped"),
        failed_episodes=[record.episode for record in records if record.status == "failed"],
        missing_episodes=[record.episode for record in records if record.status == "missing"],
        output_folder=str(folder),
        episodes=records,
    )


def _quality_mode(value: str) -> str:
    text = (value or "best").strip().lower().replace(" ", "-")
    aliases = {
        "best": "best",
        "best-available": "best",
        "auto": "auto",
        "mp4-only": "mp4-only",
        "mp4": "mp4-only",
    }
    if text not in aliases:
        raise ValueError("Quality must be best, auto, or mp4-only.")
    return aliases[text]


def _sleep_cancellable(seconds: float, cancel_check: CancelFn | None) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        _raise_if_cancelled(cancel_check)
        time.sleep(min(0.2, max(0, deadline - time.monotonic())))


def _raise_if_cancelled(cancel_check: CancelFn | None) -> None:
    if cancel_check and cancel_check():
        raise DownloadCancelled("Download cancelled.")
