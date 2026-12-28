"""yt-dlp audio ingestion with automatic chapter extraction and description fallback."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yt_dlp

from app.audio_processor import check_ffmpeg_available, sanitize_filename
from app.timestamp_parser import parse_timestamps, split_artist_title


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
    """Download audio from a URL as MP3 into workspace_dir and extract track markers."""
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

    # First extract metadata cleanly to build a safe deterministic filename
    probe_opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
    }
    with yt_dlp.YoutubeDL(probe_opts) as ydl:
        info = ydl.extract_info(url, download=False)
        if not info:
            raise RuntimeError("No se pudo obtener información del enlace proporcionado.")

    raw_title = str(info.get("title") or info.get("id") or "audio")
    video_id = str(info.get("id") or "")
    safe_stem = sanitize_filename(raw_title, fallback=video_id or "audio")
    out_template = str(workspace_dir / f"{safe_stem}.%(ext)s")
    target_mp3 = workspace_dir / f"{safe_stem}.mp3"

    dl_opts: dict[str, Any] = {
        "format": "bestaudio/best",
        "outtmpl": out_template,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "overwrites": True,
        "postprocessors": [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }
        ],
    }

    with yt_dlp.YoutubeDL(dl_opts) as ydl:
        downloaded_info = ydl.extract_info(url, download=True) or info

    if not target_mp3.exists():
        # Fallback if yt-dlp produced a slightly different sanitized filename
        candidates = sorted(
            workspace_dir.glob(f"{safe_stem}*.mp3"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        if not candidates:
            raise RuntimeError("La descarga finalizó pero no se encontró el archivo MP3 resultante.")
        target_mp3 = candidates[0]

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

    # Persist lightweight sidecar metadata so workspace reloads remember extracted tracks
    meta_path = workspace_dir / f"{target_mp3.stem}.meta.json"
    meta_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")

    return metadata
