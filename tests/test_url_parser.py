import pytest

from reelfren_tool.api import video_api_url
from reelfren_tool.url_parser import (
    UrlParseError,
    normalize_reelfren_url,
    parse_episode_spec,
    parse_watch_url,
    with_episode,
)

SAMPLE = (
    "https://reelfren.net/watch/sereal/"
    "448123651494248448-contract-husband?ep=1&lang=id"
)


def test_parse_watch_url_extracts_provider_id_slug_episode_and_lang():
    parsed = parse_watch_url(SAMPLE)
    assert parsed.provider == "sereal"
    assert parsed.series_id == "448123651494248448"
    assert parsed.slug == "contract-husband"
    assert parsed.episode == 1
    assert parsed.lang == "id"


def test_parse_watch_url_allows_missing_episode_and_lang():
    parsed = parse_watch_url(
        "https://reelfren.net/watch/sereal/448123651494248448-contract-husband"
    )
    assert parsed.episode is None
    assert parsed.lang is None


def test_parse_watch_url_rejects_explore_pages():
    with pytest.raises(UrlParseError):
        parse_watch_url("https://reelfren.net/explore?provider=sereal&lang=en")


def test_with_episode_replaces_ep_and_keeps_lang():
    parsed = parse_watch_url(SAMPLE)
    updated = with_episode(parsed, 4)
    assert "ep=4" in updated
    assert "lang=id" in updated


@pytest.mark.parametrize(
    ("raw", "mode", "start", "end"),
    [
        ("all", "all", None, None),
        ("ALL", "all", None, None),
        ("3", "single", 3, 3),
        ("1-10", "range", 1, 10),
        ("01-03", "range", 1, 3),
    ],
)
def test_episode_spec_parser(raw, mode, start, end):
    spec = parse_episode_spec(raw)
    assert spec.mode == mode
    assert spec.start == start
    assert spec.end == end
    if mode == "range":
        assert spec.includes(start)
        assert spec.includes(end)
        assert not spec.includes(end + 1)


def test_episode_spec_rejects_garbage():
    with pytest.raises(UrlParseError):
        parse_episode_spec("1,2")
    with pytest.raises(UrlParseError):
        parse_episode_spec("10-2")


DRAMA = "https://reelfren.net/drama/sereal/230283581916983296-dragon-king-s-sanctuary"
WATCH_ID = "230283581916983296-dragon-king-s-sanctuary"


def test_normalize_drama_url_with_lang():
    normalized = normalize_reelfren_url(f"{DRAMA}?lang=en")
    assert f"/watch/sereal/{WATCH_ID}" in normalized
    assert "ep=1" in normalized
    assert "lang=en" in normalized
    assert normalized.count("lang=") == 1
    assert normalized.count("ep=") == 1
    parsed = parse_watch_url(normalized)
    assert parsed.provider == "sereal"
    assert parsed.series_id == "230283581916983296"
    assert parsed.slug == "dragon-king-s-sanctuary"
    assert parsed.episode == 1
    assert parsed.lang == "en"


def test_normalize_drama_url_without_query_adds_ep_and_lang():
    normalized = normalize_reelfren_url(DRAMA)
    assert f"/watch/sereal/{WATCH_ID}" in normalized
    assert "ep=1" in normalized
    assert "lang=en" in normalized


def test_normalize_keeps_complete_watch_url():
    original = (
        "https://reelfren.net/watch/sereal/"
        "448123651494248448-contract-husband?ep=5&lang=id"
    )
    assert normalize_reelfren_url(original) == original


def test_normalize_watch_url_without_episode_adds_ep_and_keeps_lang():
    normalized = normalize_reelfren_url(
        "https://reelfren.net/watch/sereal/448123651494248448-contract-husband?lang=id"
    )
    assert normalized == (
        "https://reelfren.net/watch/sereal/"
        "448123651494248448-contract-husband?lang=id&ep=1"
    )
    assert "lang=id" in normalized
    assert normalized.count("lang=") == 1


def test_normalize_drama_url_with_trailing_slash():
    normalized = normalize_reelfren_url(f"{DRAMA}/?lang=en")
    assert f"/watch/sereal/{WATCH_ID}" in normalized
    assert not normalized.split("?", 1)[0].endswith("/")
    assert "lang=en" in normalized
    assert "ep=1" in normalized
    parsed = parse_watch_url(normalized)
    assert parsed.series_id == "230283581916983296"
    assert parsed.slug == "dragon-king-s-sanctuary"
    assert parsed.lang == "en"


def test_video_api_url_matches_the_watch_page_client():
    parsed = parse_watch_url(SAMPLE)
    assert video_api_url(parsed.provider, parsed.series_id, 1, parsed.lang) == (
        "https://api.reelfren.net/api/video?provider=sereal"
        "&id=448123651494248448&ep=1&lang=id&server=1&cv=v21"
    )
