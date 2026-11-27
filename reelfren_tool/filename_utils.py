from __future__ import annotations

import re
import uuid

_UNSAFE = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
_REPEATED = re.compile(r"_+")
_WINDOWS_RESERVED = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{index}" for index in range(1, 10)),
    *(f"LPT{index}" for index in range(1, 10)),
}


def sanitize_component(name: str) -> str:
    """Make one path component safe on Windows, macOS, and Linux."""
    text = _UNSAFE.sub(" ", name or "")
    text = text.replace("\u00a0", " ")
    text = re.sub(r"\s+", "_", text.strip())
    text = _REPEATED.sub("_", text).strip("._ ")
    if text in {"", ".", ".."}:
        return "untitled"
    if text.upper().split(".", 1)[0] in _WINDOWS_RESERVED:
        text = f"_{text}"
    return text


def human_title_from_slug(slug: str) -> str:
    words = (slug or "").replace("-", " ").replace("_", " ")
    titled = " ".join(part.capitalize() for part in words.split())
    return titled or "Untitled"


def title_from_slug(slug: str) -> str:
    return sanitize_component(human_title_from_slug(slug))


def quality_filename_token(label: str | None) -> str:
    token = sanitize_component(label or "unknown")
    return token or "unknown"


def build_episode_filename(
    episode: int,
    quality_label: str | None,
    season: int | None = None,
) -> str:
    quality = quality_filename_token(quality_label)
    if season is not None:
        stem = f"S{season:02d}E{episode:03d}_{quality}"
    else:
        stem = f"EP{episode:02d}_{quality}"
    return f"{stem}.mp4"


def unique_path(path):
    """Return `path`, or the same name with a short suffix when it already exists."""
    if not path.exists():
        return path
    suffix = uuid.uuid4().hex[:6]
    return path.with_name(f"{path.stem}_{suffix}{path.suffix}")
