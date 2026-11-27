# AGENTS.md

Personal-use local downloader. No upload, share, or cloud features. One episode at a time. Do not commit `.venv/`, `data/browser-profile/`, `data/discovery/`, `data/logs/`, cookies, or downloaded videos.

When asked to set this repo up on a new machine, detect the OS and do only that path. Python 3.11+. Repo is private: `gh auth login` as `joefebrian`, then `gh repo clone joefebrian/reelfren-tool`.

macOS:

```bash
brew install python@3.12 python-tk@3.12 gh
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
python -m playwright install chromium
chmod +x start.command start.sh
reelfren --help
```

GUI: `python -m reelfren_tool.gui` or `start.command`. Output: `~/Downloads/ReelFren`.

Windows, from the repo folder in Command Prompt. Python 3.12 from python.org, "Add python.exe to PATH". Tk is included.

```bat
winget install --id GitHub.cli
py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install -e .
.venv\Scripts\python.exe -m playwright install chromium
.venv\Scripts\reelfren.exe --help
```

GUI: `start.bat`. Output: `%USERPROFILE%\Downloads\ReelFren`. Quote paths that contain spaces.

Linux. Debian/Ubuntu packages: `python3 python3-venv python3-tk ffmpeg gh`. Fedora: `python3 python3-tkinter ffmpeg gh`. Arch: `python tk ffmpeg github-cli`.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
python -m playwright install chromium
python -m playwright install-deps chromium
chmod +x start.sh
reelfren --help
```

GUI: `./start.sh`. Output: `~/Downloads/ReelFren`.

Accept either a watch URL or a `/drama/` URL. Drama URLs are normalized to `/watch/` with `ep=1` and `lang=en` when those parameters are missing. Do not hand-edit them.

```bash
reelfren download "<watch-or-drama-url>" --episodes 1 --output ~/Downloads/ReelFren
reelfren download "<watch-or-drama-url>" --episodes all --delay 2
reelfren episodes "<url>"
reelfren discover "<url>" --headful
```

On Windows, call `.venv\Scripts\reelfren.exe` with the same arguments and `%USERPROFILE%\Downloads\ReelFren`.

If Cloudflare blocks the watch page, run `reelfren discover "<url>" --headful` once and let the user finish the check. Reuse `data/browser-profile`. Do not copy that profile between computers. Verify with `reelfren --help` and, if the user asked for a download, one episode before `--episodes all`.
