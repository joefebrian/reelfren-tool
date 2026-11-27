from __future__ import annotations

from pathlib import Path
from urllib.parse import urlparse


def load_netscape_cookies(path: Path) -> list[dict[str, str]]:
    """Load a Netscape cookies.txt file. Blank lines and comments are ignored."""
    cookies: list[dict[str, str]] = []
    text = path.read_text(encoding="utf-8", errors="replace")
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) < 7:
            continue
        domain, _flag, cookie_path, secure, _expires, name, value = parts[:7]
        cookies.append(
            {
                "domain": domain.strip(),
                "path": cookie_path.strip() or "/",
                "secure": secure.strip().upper() == "TRUE",
                "name": name.strip(),
                "value": value.strip(),
            }
        )
    return cookies


def cookie_header_for_url(cookies: list[dict[str, str]], url: str) -> str:
    host = urlparse(url).hostname or ""
    pairs: list[str] = []
    for cookie in cookies:
        domain = cookie["domain"].lstrip(".").lower()
        if not domain:
            continue
        if host == domain or host.endswith("." + domain):
            pairs.append(f"{cookie['name']}={cookie['value']}")
    return "; ".join(pairs)
