import re, sys
from pathlib import Path

try:
    import httpx
except ImportError:
    print("Run: pip install httpx")
    sys.exit(1)

URL = "https://reelfren.net/watch/toonshort/12518-traded-to-his-enemy-pregnant-with-his-heir?ep=1&lang=en"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"

def main():
    headers = {
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }

    outdir = Path("tests/fixtures")
    outdir.mkdir(parents=True, exist_ok=True)

    with httpx.Client(headers=headers, follow_redirects=True, timeout=30.0) as client:
        r = client.get(URL)

    (outdir / "watch.html").write_text(r.text, encoding="utf-8")
    (outdir / "watch_headers.txt").write_text(str(r.headers), encoding="utf-8")

    print("status:", r.status_code)
    print("final_url:", str(r.url))
    print("content_type:", r.headers.get("content-type"))

    html = r.text

    media = sorted(set(re.findall(
        r'https?://[^"\'\s<>]+?\.(?:mp4|m3u8|webm)(?:\?[^"\'\s<>]*)?',
        html
    )))

    api_paths = sorted(set(re.findall(r'["\'](/api/[^"\']+)', html)))
    state_markers = sorted(set(re.findall(r'window\.__[A-Z_]+__', html)))

    print("media_urls:", media[:20])
    print("api_paths:", api_paths[:50])
    print("state_markers:", state_markers)

if __name__ == "__main__":
    main()
