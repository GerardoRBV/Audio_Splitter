"""Unit tests for app.timestamp_parser."""

import pytest

from app.timestamp_parser import (
    parse_timestamps,
    seconds_to_timestamp,
    split_artist_title,
    timestamp_to_seconds,
)


def test_mm_ss_format():
    text = """
    00:00 Daft Punk - One More Time
    05:20 Daft Punk - Aerodynamic
    08:47 Digital Love
    """
    tracks = parse_timestamps(text, total_duration=700.0)
    assert len(tracks) == 3

    assert tracks[0]["start"] == 0.0
    assert tracks[0]["end"] == 320.0
    assert tracks[0]["artist"] == "Daft Punk"
    assert tracks[0]["title"] == "One More Time"

    assert tracks[1]["start"] == 320.0
    assert tracks[1]["end"] == 527.0
    assert tracks[1]["artist"] == "Daft Punk"
    assert tracks[1]["title"] == "Aerodynamic"

    assert tracks[2]["start"] == 527.0
    assert tracks[2]["end"] == 700.0
    assert tracks[2]["artist"] == ""
    assert tracks[2]["title"] == "Digital Love"


def test_hh_mm_ss_format():
    text = """
    0:00:00 Intro Mix
    00:45:10 Kraftwerk – Autobahn
    1:02:05 Underworld — Born Slippy
    """
    tracks = parse_timestamps(text, total_duration=4200.0)
    assert len(tracks) == 3

    assert tracks[0]["start"] == 0.0
    assert tracks[0]["end"] == 2710.0
    assert tracks[0]["title"] == "Intro Mix"

    assert tracks[1]["start"] == 2710.0
    assert tracks[1]["end"] == 3725.0
    assert tracks[1]["artist"] == "Kraftwerk"
    assert tracks[1]["title"] == "Autobahn"

    assert tracks[2]["start"] == 3725.0
    assert tracks[2]["end"] == 4200.0
    assert tracks[2]["artist"] == "Underworld"
    assert tracks[2]["title"] == "Born Slippy"


def test_junk_lines_urls_and_invalid_timestamps():
    text = """
    Subscribe to my channel! https://youtube.com/watch?v=12345
    ===========================================
    Tracklist:
    99:99 Not a valid timestamp
    1:75:00 Also invalid minutes

    01. [00:00] Soda Stereo - De Música Ligera
    Follow us on IG @autorockola
    02) (03:32) Caifanes - Afuera
    ---
    https://example.com/12:34/ignore-url
    03 - 07:15 - Enanitos Verdes - Lamento Boliviano
    """
    tracks = parse_timestamps(text, total_duration=600.0)
    assert len(tracks) == 3

    assert tracks[0]["artist"] == "Soda Stereo"
    assert tracks[0]["title"] == "De Música Ligera"
    assert tracks[0]["start"] == 0.0

    assert tracks[1]["artist"] == "Caifanes"
    assert tracks[1]["title"] == "Afuera"
    assert tracks[1]["start"] == 212.0

    assert tracks[2]["artist"] == "Enanitos Verdes"
    assert tracks[2]["title"] == "Lamento Boliviano"
    assert tracks[2]["start"] == 435.0
    assert tracks[2]["end"] == 600.0


def test_timestamp_at_end_of_line_and_ranges():
    text = """
    Café Tacvba - Eres 00:00
    04:28 - 08:10 Zoé - Labios Rotos
    """
    tracks = parse_timestamps(text, total_duration=500.0)
    assert len(tracks) == 2

    assert tracks[0]["artist"] == "Café Tacvba"
    assert tracks[0]["title"] == "Eres"
    assert tracks[0]["start"] == 0.0

    assert tracks[1]["artist"] == "Zoé"
    assert tracks[1]["title"] == "Labios Rotos"
    assert tracks[1]["start"] == 268.0


def test_artist_title_separation_preserves_hyphenated_words():
    artist, title = split_artist_title("Jay-Z - Empire State of Mind")
    assert artist == "Jay-Z"
    assert title == "Empire State of Mind"

    artist2, title2 = split_artist_title("Self-Control")
    assert artist2 == ""
    assert title2 == "Self-Control"


def test_sorting_deduplication_and_fallback_title():
    text = """
    05:00 Second Song
    00:00
    00:00 Duplicate Start Should Be Ignored
    """
    tracks = parse_timestamps(text)
    assert len(tracks) == 2
    assert tracks[0]["start"] == 0.0
    assert tracks[0]["title"] == "Track 01"
    assert tracks[0]["end"] == 300.0
    assert tracks[1]["start"] == 300.0
    assert tracks[1]["end"] is None


def test_timestamp_conversion_helpers():
    assert timestamp_to_seconds("03:45") == 225.0
    assert timestamp_to_seconds("1:02:03") == 3723.0
    assert seconds_to_timestamp(225) == "03:45"
    assert seconds_to_timestamp(3723) == "01:02:03"

    with pytest.raises(ValueError):
        timestamp_to_seconds("01:60")
    with pytest.raises(ValueError):
        timestamp_to_seconds("bad")
