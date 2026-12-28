"""Unit tests for track filename construction in app.audio_processor."""

from app.audio_processor import build_track_filename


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


def test_multi_track_prefixes_index_with_artist_album_title():
    name = build_track_filename(
        idx=2,
        total=10,
        artist="Soda Stereo",
        title="De Música Ligera",
        album="Canción Animal",
    )
    assert name == "02 - Soda Stereo - Canción Animal - De Música Ligera.mp3"
