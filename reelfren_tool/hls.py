from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from reelfren_tool.config import USER_AGENT


class HlsError(Exception):
    pass


def download_hls(
    url: str,
    dest: Path,
    *,
    referer: str | None = None,
    cookies_path: Path | None = None,
    extra_headers: dict[str, str] | None = None,
) -> None:
    """Mux an HLS playlist into a local MP4. Tries yt-dlp, then ffmpeg."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    headers = {
        "User-Agent": USER_AGENT,
        "Referer": referer or "https://reelfren.net/",
    }
    if extra_headers:
        headers.update(extra_headers)
    errors: list[str] = []
    try:
        _download_with_ytdlp(url, dest, headers, cookies_path)
        if dest.exists() and dest.stat().st_size > 0:
            return
        errors.append("yt-dlp finished without an output file.")
    except Exception as exc:
        errors.append(f"yt-dlp: {exc}")
    try:
        _download_with_ffmpeg(url, dest, headers)
        if dest.exists() and dest.stat().st_size > 0:
            return
        errors.append("ffmpeg finished without an output file.")
    except Exception as exc:
        errors.append(f"ffmpeg: {exc}")
    detail = " ".join(errors) if errors else "no downloader available"
    raise HlsError(f"Could not mux HLS into MP4. {detail}")


def _download_with_ytdlp(
    url: str,
    dest: Path,
    headers: dict[str, str],
    cookies_path: Path | None,
) -> None:
    import yt_dlp

    outtmpl = str(dest.with_suffix("")) + ".%(ext)s"
    options: dict = {
        "outtmpl": outtmpl,
        "format": "best[ext=mp4]/best",
        "merge_output_format": "mp4",
        "retries": 3,
        "http_headers": headers,
        "quiet": True,
        "no_warnings": True,
        "overwrites": True,
    }
    if cookies_path:
        options["cookiefile"] = str(cookies_path)
    with yt_dlp.YoutubeDL(options) as ydl:
        ydl.download([url])
    produced = dest.with_suffix(".mp4")
    if produced != dest and produced.exists():
        produced.replace(dest)
    elif not dest.exists():
        matches = list(dest.parent.glob(dest.stem + ".*"))
        mp4s = [path for path in matches if path.suffix.lower() == ".mp4"]
        if mp4s:
            mp4s[0].replace(dest)


def _download_with_ffmpeg(url: str, dest: Path, headers: dict[str, str]) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise HlsError("ffmpeg is not installed.")
    header_blob = "".join(f"{key}: {value}\r\n" for key, value in headers.items())
    command = [
        ffmpeg,
        "-y",
        "-headers",
        header_blob,
        "-i",
        url,
        "-c",
        "copy",
        "-bsf:a",
        "aac_adtstoasc",
        str(dest),
    ]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        tail = (result.stderr or result.stdout or "").strip().splitlines()
        detail = tail[-1] if tail else f"exit {result.returncode}"
        raise HlsError(detail)
