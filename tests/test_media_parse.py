from reelfren_tool.media_parse import parse_series_html, sources_from_video_payload
from reelfren_tool.quality_selector import select_source


def test_video_payload_keeps_each_quality_and_ignores_brand_as_resolution():
    payload = {
        "title": "Episode 1",
        "episodeNumber": 1,
        "totalEpisodes": 60,
        "locked": False,
        "videoUrl": "https://cdn.example/ep1-sd.mp4",
        "qualityList": [
            {"label": "Sereal+", "url": "https://cdn.example/ep1-sd.mp4", "format": "mp4"},
            {"label": "1080p", "url": "https://cdn.example/ep1-1080.mp4", "format": "mp4"},
            {"label": "720p", "url": "https://cdn.example/ep1-720.m3u8", "format": "hls"},
        ],
        "sourceServer": "1",
    }
    sources = sources_from_video_payload(payload)
    chosen = select_source(sources, "best")
    assert chosen is not None
    assert chosen.url.endswith("ep1-1080.mp4")
    assert chosen.quality_label == "1080p"
    sd = next(source for source in sources if source.url.endswith("ep1-sd.mp4"))
    assert sd.quality_label is None
    assert sd.server_name == "Sereal+"


def test_series_html_reads_title_and_episode_list():
    html = """
    <title>Contract Husband Episode 1 | ReelFren</title>
    <script>self.__next_f.push([1,"{\\"detail\\":{\\"id\\":\\"448\\",\\"provider\\":\\"sereal\\",\\"title\\":\\"Contract Husband\\",\\"episodes\\":2,\\"videos\\":[{\\"episode\\":1,\\"available\\":true},{\\"episode\\":2,\\"available\\":false}]}}"])</script>
    """
    title, episodes, total = parse_series_html(html)
    assert title == "Contract Husband"
    assert total == 2
    assert [item.number for item in episodes] == [1, 2]
    assert episodes[1].available is False
