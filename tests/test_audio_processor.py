"""Unit tests for track filename construction and silence filtering in app.audio_processor."""

from app.audio_processor import build_track_filename, filter_silence_cuts


def test_single_track_filename_uses_artist_album_title():
    name = build_track_filename(
        idx=1,
        total=1,
        artist="Sergio Vega",
        title="El Cóndor",
        album="Puros Corridos",
    )
    assert name == "Sergio Vega - Puros Corridos - El Cóndor.mp3"


def test_single_track_avoids_duplicate_album():
    name = build_track_filename(
        idx=1,
        total=1,
        artist="Sergio Vega - Puros Corridos",
        title="El Cóndor",
        album="Puros Corridos",
    )
    assert name == "Sergio Vega - Puros Corridos - El Cóndor.mp3"


def test_multi_track_omits_leading_index():
    name = build_track_filename(
        idx=2,
        total=10,
        artist="Los Cadetes de Linares",
        title="Las Tres Tumbas",
        album="Los Corridos Más Bravos de la Historia Norteña",
    )
    assert (
        name
        == "Los Cadetes de Linares - Los Corridos Más Bravos de la Historia Norteña - Las Tres Tumbas.mp3"
    )


def test_filter_silence_cuts_merges_close_pauses_keeping_longest():
    silences = [
        {"start": 10.0, "end": 11.0, "duration": 1.0, "midpoint": 10.5},  # too near start
        {"start": 180.0, "end": 180.8, "duration": 0.8, "midpoint": 180.4},
        {"start": 195.0, "end": 197.0, "duration": 2.0, "midpoint": 196.0},  # longer within 45s
        {"start": 400.0, "end": 401.2, "duration": 1.2, "midpoint": 400.6},
        {"start": 590.0, "end": 591.5, "duration": 1.5, "midpoint": 590.75},  # too near end
    ]
    cuts = filter_silence_cuts(silences, total_duration=600.0, min_track_duration=45.0)
    assert len(cuts) == 2
    assert cuts[0]["midpoint"] == 196.0
    assert cuts[1]["midpoint"] == 400.6
