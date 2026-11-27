from __future__ import annotations

from urllib.parse import urlencode

from reelfren_tool.config import API_BASE, API_CV, DEFAULT_SERVER


def video_api_url(
    provider: str,
    series_id: str,
    episode: int,
    lang: str | None,
    server: str = DEFAULT_SERVER,
) -> str:
    query = urlencode(
        [
            ("provider", provider),
            ("id", series_id),
            ("ep", str(episode)),
            ("lang", lang or "en"),
            ("server", server or DEFAULT_SERVER),
            ("cv", API_CV),
        ]
    )
    return f"{API_BASE}/api/video?{query}"
