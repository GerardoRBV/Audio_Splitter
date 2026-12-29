"""Unit tests for app.track_identifier."""

from app.track_identifier import compute_sample_offsets, parse_shazam_response


def test_compute_sample_offsets_short_and_long_tracks():
    # Very short track (< 14s) returns single full clip
    short = compute_sample_offsets(10.0, 20.0, sample_seconds=12.0)
    assert short == [(10.0, 10.0)]

    # Standard 3.5-minute song returns 2 windows (primary + fallback)
    long_track = compute_sample_offsets(100.0, 310.0, sample_seconds=12.0)
    assert len(long_track) == 2
    assert long_track[0] == (130.0, 12.0)
    assert long_track[1][0] > long_track[0][0] + 15.0
    assert long_track[1][1] == 12.0


def test_parse_shazam_response_full_metadata():
    sample_payload = {
        "track": {
            "title": "El Asesino",
            "subtitle": "Los Cadetes de Linares",
            "genres": {"primary": "Música Mexicana"},
            "sections": [
                {
                    "type": "SONG",
                    "metadata": [
                        {"title": "Album", "text": "Puros Corridos"},
                        {"title": "Released", "text": "1982"},
                    ],
                }
            ],
        }
    }
    parsed = parse_shazam_response(sample_payload)
    assert parsed == {
        "artist": "Los Cadetes de Linares",
        "title": "El Asesino",
        "album": "Puros Corridos",
        "genre": "Música Mexicana",
        "year": "1982",
    }


def test_parse_shazam_response_no_match():
    assert parse_shazam_response({}) is None
    assert parse_shazam_response({"matches": []}) is None
    assert parse_shazam_response(None) is None
