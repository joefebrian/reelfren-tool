# ReelFren Downloader

Personal-use macOS tool. Give it a ReelFren watch URL and it saves the episodes for that title on your Mac.

It does not upload, share, or sync files. Requests run one episode at a time, with a pause between episodes.

## Install on another Mac

Repo: https://github.com/joefebrian/reelfren-tool (private). Sign in to the same GitHub account on that Mac, then:

```bash
brew install python@3.12 python-tk@3.12 gh
gh auth login
gh repo clone joefebrian/reelfren-tool
cd reelfren-tool
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
python -m playwright install chromium
chmod +x start.command
reelfren --help
```

`ffmpeg` is only needed when a provider offers HLS (`.m3u8`) and yt-dlp cannot mux it. `ffprobe`, if installed, labels the real video height after a download. The GUI needs Tk (`brew install python-tk@3.12`). Open it with `python -m reelfren_tool.gui` or by double-clicking `start.command`.

Downloads, logs, and the browser profile stay on each Mac. They are not in git. If Cloudflare asks for a check, run `reelfren discover "<watch-url>" --headful` once on that Mac.

## Install from this folder

```bash
cd "/Users/joefebrian/Downloads/Working Desk/reelfren-tool"
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
python -m playwright install chromium
reelfren --help
```

Use Python 3.11 or newer. Homebrew Python 3.12 works. The GUI needs Tk. On Homebrew that is `brew install python-tk@3.12`. `ffmpeg` is only needed when a provider offers HLS (`.m3u8`) and yt-dlp cannot mux it. `ffprobe`, if installed, labels the real video height after a download.

## Download one episode

```bash
reelfren download \
  "https://reelfren.net/watch/sereal/448123651494248448-contract-husband?ep=1&lang=id" \
  --episodes 1 \
  --quality best \
  --output ~/Downloads/ReelFren
```

## Download every episode

```bash
reelfren download \
  "https://reelfren.net/watch/sereal/448123651494248448-contract-husband?ep=1&lang=id" \
  --episodes all \
  --delay 2 \
  --output ~/Downloads/ReelFren
```

`--episodes` accepts `all`, a single number (`4`), or a range (`1-10`).

A drama page URL is accepted as-is. `/drama/` is rewritten to `/watch/`, and `ep=1` plus `lang=en` are added only when those parameters are missing:

```bash
reelfren download \
  "https://reelfren.net/drama/sereal/230283581916983296-dragon-king-s-sanctuary?lang=en" \
  --episodes all \
  --output ~/Downloads/ReelFren
```

The same paste works in the desktop window. An existing watch URL such as `...?ep=1&lang=id` is left unchanged.

Files land in a folder named from the series title, or from the URL slug when the title is not on the page:

```text
~/Downloads/ReelFren/Contract_Husband/EP01_unknown.mp4
~/Downloads/ReelFren/Contract_Husband/download_summary.json
```

A file that already has the same size as the server's `Content-Length` is skipped. `--force` downloads it again. Incomplete downloads stay as `.mp4.part` and resume with HTTP `Range` requests.

## Other commands

```bash
reelfren episodes "<watch-url>" --max-episodes 200
reelfren discover "<watch-url>" --headful
reelfren direct "<direct-mp4-url>" -o ~/Downloads/ReelFren/clip.mp4 --referer https://reelfren.net/
```

`discover` opens Chromium, writes `data/discovery/<timestamp>.json`, and prints media URLs plus JSON API calls. Add `--headful` when you want to watch the page or complete a check.

The desktop window uses the same download code:

```bash
python -m reelfren_tool.gui
```

Or double-click `start.command` after `chmod +x start.command`.

## How a watch URL is resolved

A watch URL like `https://reelfren.net/watch/sereal/<id>-<slug>?ep=1&lang=id` is split into provider, series id, slug, episode, and language. A `/drama/<provider>/<id>-<slug>` link is normalized to that watch form first.

The tool then calls the site video API:

```text
https://api.reelfren.net/api/video?provider=sereal&id=<id>&ep=<n>&lang=<lang>&server=1&cv=v21
```

That response carries `videoUrl`, `qualityList`, and `totalEpisodes`. Each episode gets a fresh media URL. The sample MP4 in the project notes is only a smoke-test fixture. CDN links expire.

When the API does not return a count, the tool can read the episode list embedded in the watch page. If that list is missing too, it probes `ep=1`, `ep=2`, and so on, waits between checks, and stops after 3 confirmed misses (change that with `--consecutive-misses`). Timeouts and HTTP 429/502 are retried. They do not count as a missing episode.

Direct MP4 is preferred when the quality is the same as HLS. `1080p` beats `720p`. A label such as `Sereal+` is a server name, not a resolution, so the file stays `unknown` unless the metadata or `ffprobe` reports a height. Portrait episodes are labeled by pixel height, so a 720×1280 file becomes `1280p`. HLS, when it is the only usable source, is muxed to MP4 with yt-dlp or ffmpeg and marked `hls_muxed` in the summary.

## Cookies and Cloudflare

The video API often answers without a login. The watch page itself sits behind Cloudflare.

- `--cookies cookies.txt` reads a Netscape cookie file for HTTP downloads.
- `--user-data-dir data/browser-profile` keeps a Chromium profile. Run `reelfren discover "<watch-url>" --headful` once, complete the check if it appears, and later runs reuse that profile.
- If a CDN returns 403 to the normal HTTP client, the downloader retries with curl_cffi Chrome impersonation.

## Where logs go

| What | Path |
| --- | --- |
| Run log | `data/logs/run-<timestamp>.log` |
| Discovery capture | `data/discovery/<timestamp>.json` |
| Browser profile | `data/browser-profile/` |
| Per-title summary | `~/Downloads/ReelFren/<Title>/download_summary.json` |

The summary lists the input URL, provider, series id, title, requested episodes, successes, skips, failures, missing episodes, and the output folder.

## Tests

```bash
source .venv/bin/activate
pytest
```

These tests stay offline. `scripts/live_sereal_smoke.sh` hits the live site and is optional. Do not run it in CI. The site and CDN change.

## When something fails

- **403 on the watch page.** Run `reelfren discover "<url>" --headful` and finish the Cloudflare check. The profile is saved for the next run.
- **403 on the MP4.** The tool retries with a Chrome-like client. If it still fails, export fresh cookies and pass `--cookies`.
- **Expired media URL.** Run the download again. The tool requests a new URL for that episode. Do not reuse an old CDN link.
- **502 or timeouts.** They are retried with backoff. A string of them on one episode is a failure, and the next episode still runs.
- **Provider markup changed.** Run `discover` and inspect `data/discovery/*.json` for the new API or media host, then adjust the provider adapter.
- **Only an `.m3u8` was found.** Install ffmpeg or rely on yt-dlp. The summary field `hls_muxed` is true when the mux works. A mux error is recorded and the rest of the episodes continue.
