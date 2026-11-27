from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Callable

import httpx

from reelfren_tool.config import TRANSIENT_STATUSES, USER_AGENT
from reelfren_tool.cookies import cookie_header_for_url, load_netscape_cookies

ProgressFn = Callable[[int, int | None], None]
CancelFn = Callable[[], bool]

_RANGE_TOTAL = re.compile(r"/(\d+)\s*$")


class DownloadError(Exception):
    pass


class DownloadCancelled(DownloadError):
    pass


def probe_media_length(
    url: str,
    *,
    referer: str | None = None,
    cookies_path: Path | None = None,
    extra_headers: dict[str, str] | None = None,
    client: httpx.Client | None = None,
    timeout: float = 30.0,
) -> int | None:
    headers = _base_headers(url, referer, cookies_path, extra_headers)
    own_client = client is None
    http = client or httpx.Client(follow_redirects=True, timeout=timeout)
    try:
        return _probe_length(http, url, headers)
    finally:
        if own_client:
            http.close()


def download_mp4(
    url: str,
    dest: Path,
    *,
    referer: str | None = None,
    cookies_path: Path | None = None,
    extra_headers: dict[str, str] | None = None,
    force: bool = False,
    max_retries: int = 3,
    timeout: float = 120.0,
    client: httpx.Client | None = None,
    progress: ProgressFn | None = None,
    cancel_check: CancelFn | None = None,
    impersonate_on_403: bool = True,
    retry_backoff: float = 1.0,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[str, int]:
    """Stream a direct MP4 to `dest`.

    Returns ("downloaded"|"skipped", size). Writes `dest.with_suffix(dest.suffix + ".part")`
    and renames it only after the byte count matches the expected length when one is known.
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    headers = _base_headers(url, referer, cookies_path, extra_headers)
    own_client = client is None
    http = client or httpx.Client(follow_redirects=True, timeout=timeout)
    try:
        expected = _probe_length(http, url, headers)
        if dest.exists() and not force and expected is not None and dest.stat().st_size == expected:
            if progress:
                progress(expected, expected)
            return "skipped", expected
        if dest.exists() and force:
            dest.unlink()

        part = dest.with_name(dest.name + ".part")
        if force and part.exists():
            part.unlink()

        attempt = 0
        while True:
            _raise_if_cancelled(cancel_check)
            try:
                size = _stream_once(
                    http,
                    url,
                    part,
                    headers,
                    expected,
                    progress,
                    cancel_check,
                )
                if expected is not None and size != expected:
                    raise DownloadError(
                        f"Downloaded {size} bytes, expected {expected}."
                    )
                part.replace(dest)
                return "downloaded", size
            except DownloadCancelled:
                raise
            except httpx.HTTPError as exc:
                if attempt >= max_retries:
                    raise DownloadError(f"Network error: {exc}") from exc
                sleep(retry_backoff * (2**attempt))
                attempt += 1
                continue
            except DownloadError as exc:
                status = getattr(exc, "status_code", None)
                if status == 403 and impersonate_on_403 and client is None:
                    size = _download_with_curl_cffi(
                        url,
                        part,
                        headers,
                        expected,
                        progress,
                        cancel_check,
                        timeout,
                        max_retries,
                        retry_backoff,
                        sleep,
                    )
                    if expected is not None and size != expected:
                        raise DownloadError(
                            f"Downloaded {size} bytes, expected {expected}."
                        ) from exc
                    part.replace(dest)
                    return "downloaded", size
                transient = bool(getattr(exc, "transient", False)) or _is_transient_message(exc)
                if not transient or attempt >= max_retries:
                    raise
                sleep(retry_backoff * (2**attempt))
                attempt += 1
    finally:
        if own_client:
            http.close()


def _stream_once(
    client: httpx.Client,
    url: str,
    part: Path,
    headers: dict[str, str],
    expected: int | None,
    progress: ProgressFn | None,
    cancel_check: CancelFn | None,
) -> int:
    existing = part.stat().st_size if part.exists() else 0
    if expected is not None and existing > expected:
        existing = 0
    if expected is not None and existing == expected and existing > 0:
        if progress:
            progress(existing, expected)
        return existing

    request_headers = dict(headers)
    if existing:
        request_headers["Range"] = f"bytes={existing}-"

    with client.stream("GET", url, headers=request_headers) as response:
        status = response.status_code
        if status in TRANSIENT_STATUSES:
            raise _transient(f"HTTP {status} from media host.", status)
        if status == 403:
            error = DownloadError("HTTP 403 from media host.")
            error.status_code = 403  # type: ignore[attr-defined]
            raise error
        if status == 416 and expected is not None and existing >= expected:
            return existing
        if status not in (200, 206):
            raise DownloadError(f"HTTP {status} from media host.")

        if status == 200 and existing:
            existing = 0
        mode = "ab" if status == 206 and existing else "wb"
        total = expected or _total_from_response(response, existing)
        downloaded = existing if mode == "ab" else 0
        with part.open(mode) as handle:
            for chunk in response.iter_bytes(256 * 1024):
                _raise_if_cancelled(cancel_check)
                if not chunk:
                    continue
                handle.write(chunk)
                downloaded += len(chunk)
                if progress:
                    progress(downloaded, total)
        return part.stat().st_size


def _download_with_curl_cffi(
    url: str,
    part: Path,
    headers: dict[str, str],
    expected: int | None,
    progress: ProgressFn | None,
    cancel_check: CancelFn | None,
    timeout: float,
    max_retries: int,
    retry_backoff: float,
    sleep: Callable[[float], None],
) -> int:
    try:
        from curl_cffi import requests as curl_requests
    except ImportError as exc:
        raise DownloadError(
            "HTTP 403 and curl_cffi is not installed. "
            "Install the package or pass a browser session."
        ) from exc

    attempt = 0
    while True:
        _raise_if_cancelled(cancel_check)
        existing = part.stat().st_size if part.exists() else 0
        if expected is not None and existing > expected:
            existing = 0
        request_headers = dict(headers)
        if existing:
            request_headers["Range"] = f"bytes={existing}-"
        try:
            response = curl_requests.get(
                url,
                headers=request_headers,
                timeout=timeout,
                impersonate="chrome",
                stream=True,
                allow_redirects=True,
            )
        except Exception as exc:
            if attempt >= max_retries:
                raise DownloadError(f"Chrome-impersonation download failed: {exc}") from exc
            sleep(retry_backoff * (2**attempt))
            attempt += 1
            continue
        status = response.status_code
        if status in TRANSIENT_STATUSES:
            response.close()
            if attempt >= max_retries:
                raise DownloadError(f"HTTP {status} from media host.")
            sleep(retry_backoff * (2**attempt))
            attempt += 1
            continue
        if status == 403:
            response.close()
            raise DownloadError("HTTP 403 from media host after Chrome impersonation.")
        if status not in (200, 206):
            response.close()
            raise DownloadError(f"HTTP {status} from media host.")
        if status == 200 and existing:
            existing = 0
        mode = "ab" if status == 206 and existing else "wb"
        downloaded = existing if mode == "ab" else 0
        with part.open(mode) as handle:
            for chunk in response.iter_content(chunk_size=256 * 1024):
                _raise_if_cancelled(cancel_check)
                if not chunk:
                    continue
                handle.write(chunk)
                downloaded += len(chunk)
                if progress:
                    progress(downloaded, expected)
        response.close()
        return part.stat().st_size


def _probe_length(client: httpx.Client, url: str, headers: dict[str, str]) -> int | None:
    try:
        response = client.head(url, headers=headers)
    except httpx.HTTPError:
        response = None
    if response is not None and response.status_code == 200:
        length = _content_length(response.headers)
        if length:
            return length
    probe_headers = dict(headers)
    probe_headers["Range"] = "bytes=0-0"
    try:
        with client.stream("GET", url, headers=probe_headers) as response:
            if response.status_code in (200, 206):
                total = _total_from_response(response, 0)
                if total:
                    return total
                return _content_length(response.headers)
    except httpx.HTTPError:
        return None
    return None


def _base_headers(
    url: str,
    referer: str | None,
    cookies_path: Path | None,
    extra_headers: dict[str, str] | None,
) -> dict[str, str]:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "*/*",
        "Accept-Encoding": "identity",
    }
    if referer:
        headers["Referer"] = referer
    if extra_headers:
        headers.update(extra_headers)
    if cookies_path:
        jar = load_netscape_cookies(cookies_path)
        cookie = cookie_header_for_url(jar, url)
        if cookie:
            headers["Cookie"] = cookie
    return headers


def _total_from_response(response: httpx.Response, existing: int) -> int | None:
    content_range = response.headers.get("content-range")
    if content_range:
        match = _RANGE_TOTAL.search(content_range)
        if match:
            return int(match.group(1))
    length = _content_length(response.headers)
    if length is None:
        return None
    if response.status_code == 206:
        return existing + length
    return length


def _content_length(headers) -> int | None:
    raw = headers.get("content-length")
    if raw and str(raw).isdigit():
        return int(raw)
    return None


def _raise_if_cancelled(cancel_check: CancelFn | None) -> None:
    if cancel_check and cancel_check():
        raise DownloadCancelled("Download cancelled.")


def _transient(message: str, status: int) -> DownloadError:
    error = DownloadError(message)
    error.transient = True  # type: ignore[attr-defined]
    error.status_code = status  # type: ignore[attr-defined]
    return error


def _is_transient_message(exc: Exception) -> bool:
    if getattr(exc, "transient", False):
        return True
    if isinstance(exc, (httpx.TimeoutException, httpx.TransportError)):
        return True
    text = str(exc)
    return text.startswith("Downloaded ") and "expected" in text
