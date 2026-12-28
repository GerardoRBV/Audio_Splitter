"""yt-dlp audio ingestion with automatic chapter extraction and description fallback."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import yt_dlp

from app.audio_processor import check_ffmpeg_available, sanitize_filename
from app.timestamp_parser import parse_timestamps, split_artist_title

_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def _strip_ansi(text: str) -> str:
    return _ANSI_ESCAPE_RE.sub("", text).strip()


def extract_tracks_from_info(
    info: dict[str, Any],
    total_duration: float | None = None,
) -> tuple[list[dict[str, Any]], str]:
    """Extract tracks from yt-dlp info dict.

    Returns (tracks, source) where source is 'chapters', 'description', or 'none'.
    """
    duration = total_duration or (
        float(info["duration"]) if info.get("duration") is not None else None
    )

    chapters = info.get("chapters") or []
    if chapters:
        tracks: list[dict[str, Any]] = []
        for idx, ch in enumerate(chapters, start=1):
            start = float(ch.get("start_time", 0.0))
            end_raw = ch.get("end_time")
            end = float(end_raw) if end_raw is not None else duration
            raw_title = str(ch.get("title") or f"Track {idx:02d}").strip()
            artist, title = split_artist_title(raw_title)
            if not title:
                title = f"Track {idx:02d}"
            label = f"{artist} - {title}" if artist else title
            tracks.append(
                {
                    "index": idx,
                    "start": round(start, 3),
                    "end": round(end, 3) if end is not None else None,
                    "artist": artist,
                    "title": title,
                    "label": label,
                }
            )
        return tracks, "chapters"

    description = str(info.get("description") or "")
    if description.strip():
        parsed = parse_timestamps(description, total_duration=duration)
        if parsed:
            return parsed, "description"

    return [], "none"


def download_audio(url: str, workspace_dir: Path) -> dict[str, Any]:
    """Download audio from a URL as MP3 into workspace_dir and extract track markers.

    Uses single-pass download with automatic format/cache fallback on transient HTTP 403.
    """
    url = url.strip()
    if not url:
        raise ValueError("La URL no puede estar vacía.")

    bins = check_ffmpeg_available()
    if not bins["ffmpeg"]:
        raise RuntimeError(
            "FFmpeg no se encontró en el PATH del sistema. "
            "Instala FFmpeg para convertir y procesar audio con yt-dlp."
        )

    workspace_dir.mkdir(parents=True, exist_ok=True)
    temp_template = str(workspace_dir / ".ytdl_%(id)s.%(ext)s")

    base_opts: dict[str, Any] = {
        "outtmpl": temp_template,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "no_color": True,
        "overwrites": True,
        "retries": 5,
        "fragment_retries": 5,
        "postprocessors": [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }
        ],
    }

    strategies: list[dict[str, Any]] = [
        {"format": "bestaudio/best"},
        {"format": "bestaudio[ext=webm]/bestaudio[ext=m4a]/bestaudio/best", "cachedir": False},
        {"format": "18/bestaudio/best", "cachedir": False},
    ]

    downloaded_info: dict[str, Any] | None = None
    last_error: Exception | None = None

    for strategy in strategies:
        opts = {**base_opts, **strategy}
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                downloaded_info = ydl.extract_info(url, download=True)
            if downloaded_info:
                break
        except Exception as exc:
            last_error = exc
            # Clean up any partial temp files before retrying
            for part_file in workspace_dir.glob(".ytdl_*.part"):
                try:
                    part_file.unlink()
                except OSError:
                    pass
            msg = str(exc)
            if "403" not in msg and "Forbidden" not in msg and "format is not available" not in msg:
                break

    if not downloaded_info:
        clean_err = _strip_ansi(str(last_error)) if last_error else "Error desconocido de yt-dlp."
        raise RuntimeError(clean_err)

    video_id = str(downloaded_info.get("id") or "audio")
    raw_title = str(downloaded_info.get("title") or video_id)
    safe_stem = sanitize_filename(raw_title, fallback=video_id)
    temp_mp3 = workspace_dir / f".ytdl_{video_id}.mp3"
    target_mp3 = workspace_dir / f"{safe_stem}.mp3"

    if not temp_mp3.exists():
        candidates = sorted(
            workspace_dir.glob(".ytdl_*.mp3"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        if not candidates:
            raise RuntimeError("La descarga finalizó pero no se encontró el archivo MP3 resultante.")
        temp_mp3 = candidates[0]

    if target_mp3.exists():
        target_mp3.unlink()
    temp_mp3.rename(target_mp3)

    duration = (
        float(downloaded_info["duration"])
        if downloaded_info.get("duration") is not None
        else None
    )
    tracks, track_source = extract_tracks_from_info(downloaded_info, total_duration=duration)

    metadata = {
        "filename": target_mp3.name,
        "title": raw_title,
        "uploader": str(downloaded_info.get("uploader") or ""),
        "source_url": url,
        "duration": duration,
        "track_source": track_source,
        "tracks": tracks,
    }

    meta_path = workspace_dir / f"{target_mp3.stem}.meta.json"
    meta_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")

    return metadata
