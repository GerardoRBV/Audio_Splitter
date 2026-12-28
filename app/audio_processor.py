"""FFmpeg / FFprobe audio processing: duration, silence detection and lossless export."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

_SILENCE_START_RE = re.compile(r"silence_start:\s*([0-9.]+)")
_SILENCE_END_RE = re.compile(
    r"silence_end:\s*([0-9.]+)\s*\|\s*silence_duration:\s*([0-9.]+)"
)
_ILLEGAL_FILENAME_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def check_ffmpeg_available() -> dict[str, str | None]:
    """Return resolved executable paths for ffmpeg and ffprobe (or None if missing)."""
    return {
        "ffmpeg": shutil.which("ffmpeg"),
        "ffprobe": shutil.which("ffprobe"),
    }


def _require_binary(name: str) -> str:
    binary = shutil.which(name)
    if not binary:
        raise RuntimeError(
            f"'{name}' no se encontró en el PATH del sistema. "
            "Instala FFmpeg y agrégalo al PATH para habilitar el procesamiento de audio."
        )
    return binary


def sanitize_filename(name: str, fallback: str = "track") -> str:
    """Sanitize a string into a safe cross-platform filename component."""
    cleaned = _ILLEGAL_FILENAME_RE.sub("", name).strip()
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    return cleaned[:140] if cleaned else fallback


def get_audio_duration(file_path: Path) -> float:
    """Return audio duration in seconds using ffprobe."""
    ffprobe = _require_binary("ffprobe")
    if not file_path.exists():
        raise FileNotFoundError(f"Audio file not found: {file_path}")

    cmd = [
        ffprobe,
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(file_path),
    ]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe error: {proc.stderr.strip() or 'unknown error'}")

    raw = proc.stdout.strip()
    try:
        return float(raw)
    except ValueError as exc:
        raise RuntimeError(f"Invalid duration returned by ffprobe: {raw!r}") from exc


def detect_silences(
    file_path: Path,
    noise_db: float = -35.0,
    min_duration: float = 1.5,
) -> list[dict[str, float]]:
    """Detect silence intervals using FFmpeg's silencedetect filter.

    Returns a list of dicts: {"start": float, "end": float, "duration": float, "midpoint": float}.
    """
    ffmpeg = _require_binary("ffmpeg")
    if not file_path.exists():
        raise FileNotFoundError(f"Audio file not found: {file_path}")

    cmd = [
        ffmpeg,
        "-hide_banner",
        "-nostats",
        "-i",
        str(file_path),
        "-af",
        f"silencedetect=noise={noise_db}dB:d={min_duration}",
        "-f",
        "null",
        "-",
    ]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if proc.returncode != 0 and "silence_" not in proc.stderr:
        raise RuntimeError(
            f"ffmpeg silencedetect error: {proc.stderr.strip() or 'unknown error'}"
        )

    silences: list[dict[str, float]] = []
    current_start: float | None = None

    for line in proc.stderr.splitlines():
        start_match = _SILENCE_START_RE.search(line)
        if start_match:
            current_start = float(start_match.group(1))
            continue

        end_match = _SILENCE_END_RE.search(line)
        if end_match:
            end_val = float(end_match.group(1))
            dur_val = float(end_match.group(2))
            start_val = current_start if current_start is not None else max(0.0, end_val - dur_val)
            silences.append(
                {
                    "start": round(start_val, 3),
                    "end": round(end_val, 3),
                    "duration": round(dur_val, 3),
                    "midpoint": round((start_val + end_val) / 2.0, 3),
                }
            )
            current_start = None

    return silences


def export_tracks(
    source_path: Path,
    output_dir: Path,
    tracks: list[dict[str, Any]],
    album: str = "",
) -> list[dict[str, Any]]:
    """Export tracks losslessly using FFmpeg `-c copy` and ID3v2.3 metadata."""
    ffmpeg = _require_binary("ffmpeg")
    if not source_path.exists():
        raise FileNotFoundError(f"Source audio not found: {source_path}")
    if not tracks:
        raise ValueError("No tracks provided for export.")

    output_dir.mkdir(parents=True, exist_ok=True)
    total = len(tracks)
    exported: list[dict[str, Any]] = []

    for idx, track in enumerate(tracks, start=1):
        start = float(track["start"])
        end = float(track["end"])
        if start < 0 or end <= start:
            raise ValueError(
                f"Invalid track range at index {idx}: start={start}, end={end}"
            )
        duration = end - start

        artist = str(track.get("artist", "") or "").strip()
        title = str(track.get("title", "") or "").strip() or f"Track {idx:02d}"
        track_album = str(track.get("album", "") or album or "").strip()

        base_name = f"{idx:02d} - {artist} - {title}" if artist else f"{idx:02d} - {title}"
        safe_filename = f"{sanitize_filename(base_name, fallback=f'track_{idx:02d}')}.mp3"
        out_path = output_dir / safe_filename

        cmd = [
            ffmpeg,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            f"{start:.3f}",
            "-i",
            str(source_path),
            "-t",
            f"{duration:.3f}",
            "-c",
            "copy",
            "-id3v2_version",
            "3",
            "-metadata",
            f"title={title}",
            "-metadata",
            f"track={idx}/{total}",
        ]
        if artist:
            cmd.extend(["-metadata", f"artist={artist}"])
        if track_album:
            cmd.extend(["-metadata", f"album={track_album}"])
        cmd.append(str(out_path))

        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"FFmpeg failed exporting track {idx} ({safe_filename}): "
                f"{proc.stderr.strip() or 'unknown error'}"
            )

        exported.append(
            {
                "index": idx,
                "filename": safe_filename,
                "path": str(out_path),
                "size_bytes": out_path.stat().st_size if out_path.exists() else 0,
                "start": round(start, 3),
                "end": round(end, 3),
                "artist": artist,
                "title": title,
            }
        )

    return exported
