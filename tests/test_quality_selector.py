from reelfren_tool.models import VideoSource
from reelfren_tool.quality_selector import display_quality, select_source


def _source(url, kind, label=None, height=None, bitrate=None, filesize=None):
    return VideoSource(
        url=url,
        type=kind,
        quality_label=label,
        height=height,
        bitrate=bitrate,
        filesize=filesize,
    )


def test_selects_highest_explicit_resolution():
    sources = [
        _source("https://cdn.example/480.mp4", "mp4", "480p"),
        _source("https://cdn.example/1080.mp4", "mp4", "1080p"),
        _source("https://cdn.example/720.mp4", "mp4", "720p"),
    ]
    chosen = select_source(sources, "best")
    assert chosen is not None
    assert chosen.quality_label == "1080p"


def test_prefers_mp4_when_resolution_matches():
    sources = [
        _source("https://cdn.example/a.m3u8", "hls", "720p"),
        _source("https://cdn.example/a.mp4", "mp4", "720p"),
    ]
    chosen = select_source(sources, "best")
    assert chosen is not None
    assert chosen.type == "mp4"


def test_keeps_higher_hls_over_lower_mp4():
    sources = [
        _source("https://cdn.example/low.mp4", "mp4", "480p"),
        _source("https://cdn.example/high.m3u8", "hls", "1080p"),
    ]
    chosen = select_source(sources, "best")
    assert chosen is not None
    assert chosen.type == "hls"


def test_mp4_only_drops_hls():
    sources = [
        _source("https://cdn.example/high.m3u8", "hls", "1080p"),
        _source("https://cdn.example/low.mp4", "mp4", "480p"),
    ]
    chosen = select_source(sources, "mp4-only")
    assert chosen is not None
    assert chosen.url.endswith("low.mp4")


def test_brand_label_is_not_treated_as_resolution():
    sources = [
        _source("https://cdn.example/only.mp4", "mp4", None),
        _source("https://cdn.example/brand.mp4", "mp4", "Sereal+"),
        _source("https://cdn.example/real.mp4", "mp4", "720p"),
    ]
    chosen = select_source(sources, "best")
    assert chosen is not None
    assert chosen.quality_label == "720p"
    lone = _source("https://cdn.example/only.mp4", "mp4", "Sereal+")
    assert display_quality(lone) == "unknown"


def test_uses_bitrate_when_resolution_is_absent():
    sources = [
        _source("https://cdn.example/slow.mp4", "mp4", bitrate=400_000, filesize=1_000),
        _source("https://cdn.example/fast.mp4", "mp4", bitrate=2_000_000, filesize=9_000),
    ]
    chosen = select_source(sources, "best")
    assert chosen is not None
    assert chosen.url.endswith("fast.mp4")
