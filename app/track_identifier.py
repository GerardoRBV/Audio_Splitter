"""Audio track identification via FFmpeg clip extraction and Shazam (shazamio)."""

from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path
from typing import Any

from app.audio_processor import _require_binary


def compute_sample_offsets(
    start: float,
    end: float,
    sample_seconds: float = 12.0,
) -> list[tuple[float, float]]:
    """Compute 1 or 2 (offset, duration) sample windows inside [start, end].

    First sample targets ~35% into the track (capped at +30s from start) to skip
    intros and hit vocals/chorus. For tracks > 90s, provides a fallback at ~60%.
    """
    track_dur = max(0.0, float(end) - float(start))
    if track_dur <= 1.0:
        return []

    clip_dur = min(sample_seconds, track_dur)
    if track_dur <= sample_seconds + 2.0:
        return [(round(start, 3), round(clip_dur, 3))]

    first_offset = start + min(30.0, track_dur * 0.35)
    first_offset = min(first_offset, end - clip_dur)
    windows = [(round(max(start, first_offset), 3), round(clip_dur, 3))]

    if track_dur >= 90.0:
        second_offset = start + track_dur * 0.60
        second_offset = min(second_offset, end - clip_dur)
        if second_offset - first_offset >= 15.0:
            windows.append((round(second_offset, 3), round(clip_dur, 3)))

    return windows


def extract_sample_mp3_bytes(
    source_path: Path,
    offset: float,
    duration: float,
) -> bytes:
    """Extract a short MP3 clip in memory using FFmpeg stream copy (no seekable header needed)."""
    ffmpeg = _require_binary("ffmpeg")
    if not source_path.exists():
        raise FileNotFoundError(f"Audio file not found: {source_path}")

    cmd = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        f"{offset:.3f}",
        "-i",
        str(source_path),
        "-t",
        f"{duration:.3f}",
        "-vn",
        "-c:a",
        "copy",
        "-f",
        "mp3",
        "pipe:1",
    ]
    proc = subprocess.run(cmd, capture_output=True, check=False)
    if proc.returncode != 0 or not proc.stdout:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"FFmpeg sample extraction failed: {err or 'empty output'}")
    return proc.stdout


def parse_shazam_response(raw: dict[str, Any] | None) -> dict[str, str] | None:
    """Extract artist, title, album, genre, and year from a shazamio recognize() payload."""
    if not raw or not isinstance(raw, dict):
        return None

    track = raw.get("track")
    if not isinstance(track, dict):
        return None

    title = str(track.get("title") or "").strip()
    artist = str(track.get("subtitle") or "").strip()
    if not title and not artist:
        return None

    genre = ""
    genres = track.get("genres")
    if isinstance(genres, dict):
        genre = str(genres.get("primary") or "").strip()

    album = ""
    year = ""
    sections = track.get("sections")
    if isinstance(sections, list):
        for section in sections:
            if not isinstance(section, dict):
                continue
            metadata = section.get("metadata")
            if not isinstance(metadata, list):
                continue
            for entry in metadata:
                if not isinstance(entry, dict):
                    continue
                key = str(entry.get("title") or "").strip().lower()
                val = str(entry.get("text") or "").strip()
                if key == "album" and not album:
                    album = val
                elif key in ("released", "year", "lanzamiento") and not year:
                    year = val[:4]

    return {
        "artist": artist,
        "title": title,
        "album": album,
        "genre": genre,
        "year": year,
    }


_shazam_instance: Any = None


def _get_shazam() -> Any:
    global _shazam_instance
    if _shazam_instance is None:
        try:
            from shazamio import Shazam
        except ImportError as exc:
            raise RuntimeError(
                "La librería 'shazamio' no está instalada. Ejecuta: pip install shazamio"
            ) from exc
        _shazam_instance = Shazam()
    return _shazam_instance


async def identify_track_segment(
    source_path: Path,
    start: float,
    end: float,
) -> dict[str, Any]:
    """Identify a single audio segment using Shazam (shazamio)."""
    shazam = _get_shazam()
    windows = compute_sample_offsets(start, end)
    if not windows:
        return {"matched": False}

    for offset, clip_dur in windows:
        mp3_bytes = await asyncio.to_thread(
            extract_sample_mp3_bytes, source_path, offset, clip_dur
        )
        raw = await shazam.recognize(mp3_bytes)
        parsed = parse_shazam_response(raw)
        if parsed:
            return {"matched": True, **parsed}

    return {"matched": False}
