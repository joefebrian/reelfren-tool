from reelfren_tool.episode_resolver import resolve_episodes
from reelfren_tool.models import EpisodeInfo, EpisodeSpec, ProbeResult, VideoSource


def _source(episode: int) -> VideoSource:
    return VideoSource(url=f"https://cdn.example/ep{episode}.mp4", type="mp4", episode=episode)


def _found(episode: int, total: int | None = None) -> ProbeResult:
    return ProbeResult(
        episode=episode,
        sources=[_source(episode)],
        total_episodes=total,
        series_title="Contract Husband",
    )


def _resolve(spec: EpisodeSpec, fetch, **kwargs):
    return resolve_episodes(
        spec,
        fetch=fetch,
        fallback_episode=kwargs.get("fallback", 1),
        max_episodes=kwargs.get("max_episodes", 200),
        consecutive_misses=kwargs.get("consecutive_misses", 3),
        delay=0,
        max_retries=kwargs.get("max_retries", 1),
        sleep=lambda _seconds: None,
        retry_backoff=0,
    )


def test_official_total_builds_the_episode_list():
    def fetch(episode: int) -> ProbeResult:
        return _found(episode, total=4)

    _title, episodes, source = _resolve(EpisodeSpec(mode="all", raw="all"), fetch)
    assert source == "api"
    assert [item.number for item in episodes] == [1, 2, 3, 4]
    assert episodes[0].sources


def test_range_outside_the_official_list_is_marked_missing():
    def fetch(episode: int) -> ProbeResult:
        return _found(episode, total=3)

    _title, episodes, _source = _resolve(EpisodeSpec(mode="range", start=2, end=5, raw="2-5"), fetch)
    assert [(item.number, item.available) for item in episodes] == [
        (2, True),
        (3, True),
        (4, False),
        (5, False),
    ]


def test_page_list_is_preferred():
    def fetch(episode: int) -> ProbeResult:
        return ProbeResult(
            episode=episode,
            sources=[_source(episode)],
            total_episodes=9,
            page_episodes=[
                EpisodeInfo(number=1, available=True),
                EpisodeInfo(number=2, available=False),
            ],
        )

    _title, episodes, source = _resolve(EpisodeSpec(mode="all", raw="all"), fetch)
    assert source == "page"
    assert [item.number for item in episodes] == [1, 2]
    assert episodes[1].available is False


def test_probe_stops_after_consecutive_misses_and_retries_transient_errors():
    calls = {"2": 0}

    def fetch(episode: int) -> ProbeResult:
        if episode == 1:
            return _found(1)
        if episode == 2:
            calls["2"] += 1
            if calls["2"] == 1:
                return ProbeResult(episode=2, transient=True, error="HTTP 502")
            return _found(2)
        return ProbeResult(episode=episode, missing=True, error="missing")

    _title, episodes, source = _resolve(
        EpisodeSpec(mode="all", raw="all"),
        fetch,
        max_retries=1,
        consecutive_misses=3,
    )
    assert source == "probe"
    assert [item.number for item in episodes] == [1, 2]
    assert calls["2"] == 2
