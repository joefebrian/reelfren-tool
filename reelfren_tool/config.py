from __future__ import annotations

import os
import platform
from pathlib import Path


def _user_agent() -> str:
    system = platform.system()
    if system == "Windows":
        token = "Windows NT 10.0; Win64; x64"
    elif system == "Linux":
        token = "X11; Linux x86_64"
    else:
        token = "Macintosh; Intel Mac OS X 10_15_7"
    return (
        f"Mozilla/5.0 ({token}) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    )


USER_AGENT = _user_agent()

API_BASE = "https://api.reelfren.net"
API_CV = "v21"
SITE_ORIGIN = "https://reelfren.net"

DEFAULT_DELAY_SECONDS = 2.0
DEFAULT_MAX_RETRIES = 3
DEFAULT_MAX_EPISODES = 200
DEFAULT_CONSECUTIVE_MISSES = 3
DEFAULT_SERVER = "1"
TRANSIENT_STATUSES = frozenset({429, 500, 502, 503, 504})


def project_root() -> Path:
    env = os.environ.get("REELFREN_HOME")
    if env:
        return Path(env).expanduser().resolve()
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "pyproject.toml").is_file() and (parent / "reelfren_tool").is_dir():
            return parent
    return Path.cwd()


def data_dir() -> Path:
    env = os.environ.get("REELFREN_DATA")
    path = Path(env).expanduser() if env else project_root() / "data"
    return path.resolve()


def browser_profile_dir() -> Path:
    return data_dir() / "browser-profile"


def discovery_dir() -> Path:
    return data_dir() / "discovery"


def log_dir() -> Path:
    return data_dir() / "logs"


def default_output_dir() -> Path:
    return Path.home() / "Downloads" / "ReelFren"


def ensure_data_dirs() -> None:
    for path in (browser_profile_dir(), discovery_dir(), log_dir()):
        path.mkdir(parents=True, exist_ok=True)
