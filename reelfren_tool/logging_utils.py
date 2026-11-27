from __future__ import annotations

from datetime import datetime
from pathlib import Path

from rich.console import Console

from reelfren_tool.config import ensure_data_dirs, log_dir


class RunLogger:
    """Write each run to data/logs and echo the same lines."""

    def __init__(self, console: Console | None = None) -> None:
        ensure_data_dirs()
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        self.path: Path = log_dir() / f"run-{stamp}.log"
        self.console = console or Console()
        self.path.write_text("", encoding="utf-8")

    def __call__(self, message: str) -> None:
        line = f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} {message}"
        self.console.print(message)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")
