from __future__ import annotations

import shutil
import subprocess
from pathlib import Path


def probe_video_height(path: Path) -> int | None:
    """Return the video height when ffprobe can read the file."""
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return None
    try:
        result = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=height",
                "-of",
                "csv=p=0",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    line = (result.stdout or "").strip().splitlines()
    if not line:
        return None
    token = line[0].strip()
    if token.isdigit():
        height = int(token)
        return height if height > 0 else None
    return None
