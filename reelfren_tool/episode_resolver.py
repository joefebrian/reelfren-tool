from __future__ import annotations

import time
from typing import Callable

from reelfren_tool.models import EpisodeInfo, EpisodeSpec, ProbeResult

FetchFn = Callable[[int], ProbeResult]
SleepFn = Callable[[float], None]


def resolve_episodes(
    spec: EpisodeSpec,
    *,
    fetch: FetchFn,
    fallback_episode: int | None,
    max_episodes: int,
    consecutive_misses: int,
    delay: float,
    max_retries: int,
    sleep: SleepFn = time.sleep,
    retry_backoff: float = 1.0,
) -> tuple[str | None, list[EpisodeInfo], str]:
    """Return (series title, episode infos, list source).

    Official lists come from the watch page or from totalEpisodes on the video API.
    Sequential probing is only used when neither list is available.
    """
    anchor = _anchor(spec, fallback_episode)
    first = _fetch_with_retry(fetch, anchor, max_retries, retry_backoff, sleep)
    title = first.series_title
    official = _official_episodes(first)
    if official:
        for item in official:
            if item.number == first.episode and first.sources:
                item.sources = list(first.sources)
        source = "page" if first.page_episodes else "api"
        selected = _select_official(official, spec, max_episodes)
        return title, selected, source
    if spec.mode != "all":
        numbers = _explicit_numbers(spec, max_episodes)
        return title, _probe_numbers(
            numbers,
            fetch,
            consecutive_misses=None,
            delay=delay,
            max_retries=max_retries,
            sleep=sleep,
            retry_backoff=retry_backoff,
            known_title=title,
        )[0], "probe"
    probed, probed_title = _probe_until_gap(
        start=anchor,
        fetch=fetch,
        max_episodes=max_episodes,
        consecutive_misses=consecutive_misses,
        delay=delay,
        max_retries=max_retries,
        sleep=sleep,
        retry_backoff=retry_backoff,
        known_title=title,
        first=first,
    )
    return probed_title or title, probed, "probe"


def _anchor(spec: EpisodeSpec, fallback_episode: int | None) -> int:
    if spec.mode == "single" and spec.start:
        return spec.start
    if spec.mode == "range" and spec.start:
        return spec.start
    return fallback_episode or 1


def _official_episodes(probe: ProbeResult) -> list[EpisodeInfo]:
    if probe.page_episodes:
        return sorted(probe.page_episodes, key=lambda item: item.number)
    if probe.total_episodes and probe.total_episodes > 0:
        return [EpisodeInfo(number=number, available=True) for number in range(1, probe.total_episodes + 1)]
    return []


def _select_official(
    episodes: list[EpisodeInfo],
    spec: EpisodeSpec,
    max_episodes: int,
) -> list[EpisodeInfo]:
    chosen = [episode for episode in episodes if spec.includes(episode.number)]
    if spec.mode == "range" and spec.start is not None and spec.end is not None:
        known = {episode.number for episode in episodes}
        for number in range(spec.start, spec.end + 1):
            if number not in known:
                chosen.append(EpisodeInfo(number=number, available=False))
        chosen.sort(key=lambda item: item.number)
    if spec.mode == "single" and spec.start and not any(item.number == spec.start for item in chosen):
        chosen.append(EpisodeInfo(number=spec.start, available=False))
    return chosen[:max_episodes]


def _explicit_numbers(spec: EpisodeSpec, max_episodes: int) -> list[int]:
    if spec.mode == "single" and spec.start:
        return [spec.start]
    if spec.mode == "range" and spec.start is not None and spec.end is not None:
        return list(range(spec.start, spec.end + 1))[:max_episodes]
    return []


def _probe_until_gap(
    *,
    start: int,
    fetch: FetchFn,
    max_episodes: int,
    consecutive_misses: int,
    delay: float,
    max_retries: int,
    sleep: SleepFn,
    retry_backoff: float,
    known_title: str | None,
    first: ProbeResult,
) -> tuple[list[EpisodeInfo], str | None]:
    found: list[EpisodeInfo] = []
    misses = 0
    number = start
    title = known_title
    current = first
    while len(found) < max_episodes and number <= start + max_episodes + consecutive_misses:
        if number != start:
            if delay:
                sleep(delay)
            current = _fetch_with_retry(fetch, number, max_retries, retry_backoff, sleep)
        title = current.series_title or title
        official = _official_episodes(current)
        if official:
            selected = [episode for episode in official if episode.number >= start][:max_episodes]
            return selected, title
        if current.transient or (current.error and not current.missing and not current.sources):
            found.append(
                EpisodeInfo(number=number, available=True, title=current.error)
            )
            misses = 0
        elif current.missing or not current.sources:
            misses += 1
            if misses >= consecutive_misses:
                break
        else:
            misses = 0
            found.append(EpisodeInfo(number=number, available=True, sources=list(current.sources)))
        number += 1
    return found, title


def _probe_numbers(
    numbers: list[int],
    fetch: FetchFn,
    *,
    consecutive_misses: int | None,
    delay: float,
    max_retries: int,
    sleep: SleepFn,
    retry_backoff: float,
    known_title: str | None,
) -> tuple[list[EpisodeInfo], str | None]:
    found: list[EpisodeInfo] = []
    misses = 0
    title = known_title
    for index, number in enumerate(numbers):
        if index and delay:
            sleep(delay)
        current = _fetch_with_retry(fetch, number, max_retries, retry_backoff, sleep)
        title = current.series_title or title
        if current.sources:
            misses = 0
            found.append(EpisodeInfo(number=number, available=True, sources=list(current.sources)))
            continue
        if current.missing:
            misses += 1
            found.append(EpisodeInfo(number=number, available=False))
            if consecutive_misses is not None and misses >= consecutive_misses:
                break
            continue
        misses = 0
        found.append(EpisodeInfo(number=number, available=True, title=current.error))
    return found, title


def _fetch_with_retry(
    fetch: FetchFn,
    episode: int,
    max_retries: int,
    retry_backoff: float,
    sleep: SleepFn,
) -> ProbeResult:
    last: ProbeResult | None = None
    for attempt in range(max_retries + 1):
        try:
            result = fetch(episode)
        except Exception as exc:
            result = ProbeResult(episode=episode, transient=True, error=str(exc))
        if not result.transient:
            return result
        last = result
        if attempt < max_retries:
            sleep(retry_backoff * (2**attempt))
    assert last is not None
    return last
