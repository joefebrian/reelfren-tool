from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console
from rich.progress import (
    BarColumn,
    DownloadColumn,
    Progress,
    SpinnerColumn,
    TextColumn,
    TimeRemainingColumn,
    TransferSpeedColumn,
)

from reelfren_tool.config import (
    DEFAULT_CONSECUTIVE_MISSES,
    DEFAULT_DELAY_SECONDS,
    DEFAULT_MAX_EPISODES,
    DEFAULT_MAX_RETRIES,
    DEFAULT_SERVER,
    browser_profile_dir,
    default_output_dir,
    ensure_data_dirs,
)
from reelfren_tool.downloader import DownloadCancelled, DownloadError, download_mp4
from reelfren_tool.logging_utils import RunLogger
from reelfren_tool.pipeline import list_series, run_download
from reelfren_tool.url_parser import UrlParseError, normalize_reelfren_url

app = typer.Typer(
    no_args_is_help=True,
    help="Download ReelFren episodes to your Mac for personal viewing.",
)
console = Console()


def _progress():
    return Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        DownloadColumn(),
        TransferSpeedColumn(),
        TimeRemainingColumn(),
        console=console,
    )


@app.command()
def discover(
    url: str = typer.Argument(..., help="ReelFren watch URL."),
    headful: bool = typer.Option(False, "--headful", help="Show the browser window."),
    user_data_dir: Path = typer.Option(
        browser_profile_dir(),
        "--user-data-dir",
        help="Persistent Chromium profile. Reused across runs.",
    ),
) -> None:
    """Open a watch page and log media URLs and API calls."""
    from reelfren_tool.extractor.playwright_extractor import discover as discover_page

    ensure_data_dirs()
    url = _normalize_input(url)
    console.print("Opening the watch page and recording network traffic.")
    path, report = discover_page(url, headful=headful, user_data_dir=user_data_dir)
    console.print(f"Discovery log: {path}")
    media = report.get("media_candidates") or []
    apis = report.get("api_candidates") or []
    if media:
        console.print("Candidate media URLs:")
        for item in media:
            console.print(f"  {item}")
    else:
        console.print("No media URL captured.")
    if apis:
        console.print("API endpoints:")
        for item in apis:
            console.print(f"  {item}")
    else:
        console.print("No video API endpoint captured.")
    if report.get("cloudflare"):
        console.print("Cloudflare was still showing a check. Re-run with --headful and complete it.")
        raise typer.Exit(1)
    if not media and not apis:
        raise typer.Exit(1)


@app.command()
def episodes(
    url: str = typer.Argument(..., help="ReelFren watch URL."),
    max_episodes: int = typer.Option(DEFAULT_MAX_EPISODES, "--max-episodes"),
    cookies: Path | None = typer.Option(None, "--cookies", help="Netscape cookies.txt."),
    headful: bool = typer.Option(False, "--headful"),
    user_data_dir: Path = typer.Option(browser_profile_dir(), "--user-data-dir"),
) -> None:
    """List episodes for a title."""
    url = _normalize_input(url)
    try:
        parsed, title, found, source = list_series(
            url,
            max_episodes=max_episodes,
            cookies_path=cookies,
            headful=headful,
            user_data_dir=user_data_dir,
        )
    except UrlParseError as exc:
        console.print(str(exc))
        raise typer.Exit(1) from exc
    console.print(f"{title}")
    console.print(f"provider={parsed.provider} id={parsed.series_id} source={source} count={len(found)}")
    if not found:
        console.print("No episodes found.")
        raise typer.Exit(1)
    for episode in found:
        state = "available" if episode.available else "missing"
        console.print(f"EP{episode.number:02d}  {state}")


@app.command()
def download(
    url: str = typer.Argument(..., help="ReelFren watch URL."),
    episodes: str = typer.Option("all", "--episodes", help="all, a number, or START-END."),
    quality: str = typer.Option("best", "--quality", help="best, auto, or mp4-only."),
    output: Path = typer.Option(default_output_dir(), "--output", "-o"),
    delay: float = typer.Option(DEFAULT_DELAY_SECONDS, "--delay", help="Seconds between episodes."),
    max_retries: int = typer.Option(DEFAULT_MAX_RETRIES, "--max-retries"),
    cookies: Path | None = typer.Option(None, "--cookies", help="Netscape cookies.txt."),
    user_data_dir: Path = typer.Option(browser_profile_dir(), "--user-data-dir"),
    headful: bool = typer.Option(False, "--headful"),
    force: bool = typer.Option(False, "--force", help="Re-download even when a complete file exists."),
    max_episodes: int = typer.Option(DEFAULT_MAX_EPISODES, "--max-episodes"),
    consecutive_misses: int = typer.Option(DEFAULT_CONSECUTIVE_MISSES, "--consecutive-misses"),
    server: str = typer.Option(DEFAULT_SERVER, "--server", help="ReelFren video API server id."),
) -> None:
    """Download one episode, a range, or the whole title."""
    url = _normalize_input(url)
    logger = RunLogger()
    console.print(f"Log: {logger.path}")
    task_id = None
    try:
        with _progress() as progress:
            task_id = progress.add_task("download", total=None)

            def on_progress(done: int, total: int | None) -> None:
                progress.update(task_id, completed=done, total=total)

            summary = run_download(
                url,
                episodes=episodes,
                quality=quality,
                output=output,
                delay=delay,
                max_retries=max_retries,
                cookies_path=cookies,
                user_data_dir=user_data_dir,
                headful=headful,
                force=force,
                max_episodes=max_episodes,
                consecutive_misses=consecutive_misses,
                server=server,
                log=logger,
                progress=on_progress,
            )
    except DownloadCancelled:
        logger("Cancelled.")
        raise typer.Exit(1)
    except (UrlParseError, ValueError) as exc:
        logger(str(exc))
        raise typer.Exit(1) from exc
    console.print(
        f"downloaded={summary.successful_downloads} "
        f"skipped={summary.skipped_existing} "
        f"failed={summary.failed_episodes} "
        f"missing={summary.missing_episodes}"
    )
    console.print(f"Folder: {summary.output_folder}")
    if summary.failed_episodes or (
        summary.successful_downloads == 0 and summary.skipped_existing == 0
    ):
        raise typer.Exit(1)


@app.command()
def direct(
    url: str = typer.Argument(..., help="Direct MP4 URL."),
    output: Path = typer.Option(..., "--output", "-o", help="Destination MP4 path."),
    referer: str = typer.Option("https://reelfren.net/", "--referer"),
    cookies: Path | None = typer.Option(None, "--cookies"),
    force: bool = typer.Option(False, "--force"),
    max_retries: int = typer.Option(DEFAULT_MAX_RETRIES, "--max-retries"),
) -> None:
    """Download one direct MP4 URL with resume and progress."""
    ensure_data_dirs()
    logger = RunLogger()
    console.print(f"Log: {logger.path}")
    try:
        with _progress() as progress:
            task_id = progress.add_task(output.name, total=None)

            def on_progress(done: int, total: int | None) -> None:
                progress.update(task_id, completed=done, total=total)

            status, size = download_mp4(
                url,
                output,
                referer=referer,
                cookies_path=cookies,
                force=force,
                max_retries=max_retries,
                progress=on_progress,
            )
    except DownloadError as exc:
        logger(str(exc))
        console.print(str(exc))
        raise typer.Exit(1) from exc
    logger(f"{status} {output} ({size} bytes)")
    console.print(f"{status}: {output} ({size} bytes)")


@app.command()
def gui() -> None:
    """Open the desktop window."""
    from reelfren_tool.gui import main

    main()


def _normalize_input(url: str) -> str:
    normalized = normalize_reelfren_url(url)
    if normalized != url.strip():
        console.print(f"Using {normalized}")
    return normalized


def main() -> None:
    app()


if __name__ == "__main__":
    main()
