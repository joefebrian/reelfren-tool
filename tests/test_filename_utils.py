from reelfren_tool.filename_utils import (
    build_episode_filename,
    sanitize_component,
    title_from_slug,
)


def test_slug_becomes_a_folder_name():
    assert title_from_slug("contract-husband") == "Contract_Husband"


def test_sanitizer_strips_unsafe_characters_and_collapses_separators():
    assert sanitize_component('a/b:c*d? "e"  __f') == "a_b_c_d_e_f"
    assert sanitize_component("   ") == "untitled"
    assert sanitize_component("..") == "untitled"


def test_sanitizer_keeps_unicode_letters():
    assert sanitize_component("Café Drama") == "Café_Drama"


def test_sanitizer_avoids_windows_reserved_names_and_trailing_dots():
    assert sanitize_component("CON") == "_CON"
    assert sanitize_component("aux") == "_aux"
    assert sanitize_component("episode.") == "episode"


def test_episode_filenames():
    assert build_episode_filename(1, None) == "EP01_unknown.mp4"
    assert build_episode_filename(2, "720p") == "EP02_720p.mp4"
    assert build_episode_filename(1, "720p", season=1) == "S01E001_720p.mp4"
    assert build_episode_filename(12, "1080p") == "EP12_1080p.mp4"
