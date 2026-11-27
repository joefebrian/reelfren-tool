import httpx

from reelfren_tool.downloader import download_mp4

PAYLOAD = b"abcdefghijklmnopqrstuvwxyz"


def _client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)


def _media_headers(length: int, extra: dict | None = None) -> dict[str, str]:
    headers = {
        "content-type": "video/mp4",
        "accept-ranges": "bytes",
        "content-length": str(length),
    }
    if extra:
        headers.update(extra)
    return headers


def test_download_then_skip_when_size_matches(tmp_path):
    calls = {"get": 0, "head": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "HEAD":
            calls["head"] += 1
            return httpx.Response(200, headers=_media_headers(len(PAYLOAD)))
        calls["get"] += 1
        return httpx.Response(200, content=PAYLOAD, headers=_media_headers(len(PAYLOAD)))

    dest = tmp_path / "clip.mp4"
    client = _client(handler)
    status, size = download_mp4(
        "https://cdn.example/clip.mp4",
        dest,
        referer="https://reelfren.net/",
        client=client,
        impersonate_on_403=False,
        retry_backoff=0,
    )
    assert status == "downloaded"
    assert size == len(PAYLOAD)
    assert dest.read_bytes() == PAYLOAD
    assert not dest.with_name(dest.name + ".part").exists()

    gets_after_first = calls["get"]
    status, size = download_mp4(
        "https://cdn.example/clip.mp4",
        dest,
        referer="https://reelfren.net/",
        client=client,
        impersonate_on_403=False,
        retry_backoff=0,
    )
    assert status == "skipped"
    assert size == len(PAYLOAD)
    assert calls["get"] == gets_after_first


def test_resume_uses_range_request(tmp_path):
    dest = tmp_path / "clip.mp4"
    part = dest.with_name(dest.name + ".part")
    part.write_bytes(PAYLOAD[:10])

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "HEAD":
            return httpx.Response(200, headers=_media_headers(len(PAYLOAD)))
        assert request.headers["range"] == "bytes=10-"
        body = PAYLOAD[10:]
        headers = _media_headers(
            len(body),
            {"content-range": f"bytes 10-{len(PAYLOAD) - 1}/{len(PAYLOAD)}"},
        )
        return httpx.Response(206, content=body, headers=headers)

    status, size = download_mp4(
        "https://cdn.example/clip.mp4",
        dest,
        client=_client(handler),
        impersonate_on_403=False,
        retry_backoff=0,
    )
    assert status == "downloaded"
    assert size == len(PAYLOAD)
    assert dest.read_bytes() == PAYLOAD


def test_retries_transient_status(tmp_path):
    state = {"get": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "HEAD":
            return httpx.Response(200, headers=_media_headers(len(PAYLOAD)))
        state["get"] += 1
        if state["get"] == 1:
            return httpx.Response(503, text="busy")
        return httpx.Response(200, content=PAYLOAD, headers=_media_headers(len(PAYLOAD)))

    dest = tmp_path / "clip.mp4"
    status, size = download_mp4(
        "https://cdn.example/clip.mp4",
        dest,
        client=_client(handler),
        impersonate_on_403=False,
        max_retries=2,
        retry_backoff=0,
    )
    assert status == "downloaded"
    assert dest.read_bytes() == PAYLOAD
    assert state["get"] == 2
    assert size == len(PAYLOAD)
