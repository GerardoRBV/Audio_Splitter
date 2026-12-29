"""FFmpeg / FFprobe audio processing: duration, silence detection and lossless export."""

from __future__ import annotations

import array
import json
import math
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


def _run_silencedetect_pass(
    ffmpeg: str,
    file_path: Path,
    noise_db: float,
    min_duration: float,
    start_offset: float | None = None,
    segment_duration: float | None = None,
) -> list[dict[str, float]]:
    """Run a single FFmpeg silencedetect pass (optionally scoped to a time slice)."""
    cmd = [ffmpeg, "-hide_banner", "-nostats"]
    if start_offset is not None:
        cmd.extend(["-ss", f"{start_offset:.3f}"])
    cmd.extend(["-i", str(file_path)])
    if segment_duration is not None:
        cmd.extend(["-t", f"{segment_duration:.3f}"])
    cmd.extend(
        [
            "-af",
            f"silencedetect=noise={noise_db}dB:d={min_duration}",
            "-f",
            "null",
            "-",
        ]
    )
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

    offset = start_offset or 0.0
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
            start_val = (
                current_start
                if current_start is not None
                else max(0.0, end_val - dur_val)
            )
            abs_start = offset + start_val
            abs_end = offset + end_val
            silences.append(
                {
                    "start": round(abs_start, 3),
                    "end": round(abs_end, 3),
                    "duration": round(dur_val, 3),
                    "midpoint": round((abs_start + abs_end) / 2.0, 3),
                }
            )
            current_start = None

    return silences


def filter_silence_cuts(
    silences: list[dict[str, float]],
    total_duration: float,
    min_track_duration: float = 45.0,
) -> list[dict[str, float]]:
    """Filter silence candidates so resulting tracks are at least min_track_duration long.

    When multiple silences occur closer than min_track_duration, keeps the longest silence.
    """
    valid = [
        s
        for s in sorted(silences, key=lambda x: x["midpoint"])
        if s["midpoint"] >= min_track_duration
        and (total_duration - s["midpoint"]) >= min_track_duration
    ]
    if not valid:
        return []

    filtered: list[dict[str, float]] = [valid[0]]
    for candidate in valid[1:]:
        prev = filtered[-1]
        if candidate["midpoint"] - prev["midpoint"] < min_track_duration:
            if candidate["duration"] > prev["duration"]:
                filtered[-1] = candidate
        else:
            filtered.append(candidate)
    return filtered


def detect_silences(
    file_path: Path,
    noise_db: float = -30.0,
    min_duration: float = 0.8,
    min_track_duration: float = 45.0,
    adaptive: bool = True,
) -> list[dict[str, float]]:
    """Detect song-boundary silences using FFmpeg silencedetect with optional adaptive pass.

    Returns a list of dicts: {"start": float, "end": float, "duration": float, "midpoint": float}.
    """
    ffmpeg = _require_binary("ffmpeg")
    if not file_path.exists():
        raise FileNotFoundError(f"Audio file not found: {file_path}")

    total_duration = get_audio_duration(file_path)
    primary = _run_silencedetect_pass(ffmpeg, file_path, noise_db, min_duration)
    selected = filter_silence_cuts(primary, total_duration, min_track_duration)

    # Adaptive second pass: if any resulting segment is > 7 min (420s), re-scan that
    # segment with a slightly higher noise floor and shorter minimum pause to catch
    # tighter/noisier transitions (e.g., vintage compilations or tape hiss floors).
    if adaptive and total_duration > 420.0:
        boundaries = [0.0, *[s["midpoint"] for s in selected], total_duration]
        extra: list[dict[str, float]] = []
        relaxed_db = min(-22.0, noise_db + 4.0)
        relaxed_dur = max(0.45, min_duration * 0.7)

        for seg_start, seg_end in zip(boundaries[:-1], boundaries[1:]):
            seg_len = seg_end - seg_start
            if seg_len > 420.0:
                sub_silences = _run_silencedetect_pass(
                    ffmpeg,
                    file_path,
                    noise_db=relaxed_db,
                    min_duration=relaxed_dur,
                    start_offset=seg_start,
                    segment_duration=seg_len,
                )
                extra.extend(sub_silences)

        if extra:
            selected = filter_silence_cuts(
                [*selected, *extra],
                total_duration,
                min_track_duration,
            )

    return selected


def build_track_filename(
    idx: int,
    total: int,
    artist: str = "",
    title: str = "",
    album: str = "",
) -> str:
    """Build a clean MP3 filename ordered as Artist - Album - Title (no leading number)."""
    clean_artist = artist.strip()
    clean_album = album.strip()
    clean_title = title.strip() or f"Track {idx:02d}"

    parts: list[str] = []
    if clean_artist:
        parts.append(clean_artist)
    if clean_album:
        existing_lower = " ".join(parts).lower()
        if clean_album.lower() not in existing_lower:
            parts.append(clean_album)
    parts.append(clean_title)

    joined = " - ".join(parts)
    return f"{sanitize_filename(joined, fallback=f'track_{idx:02d}')}.mp3"


def export_tracks(
    source_path: Path,
    output_dir: Path,
    tracks: list[dict[str, Any]],
    album: str = "",
    genre: str = "",
    year: str = "",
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
    used_names: dict[str, int] = {}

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
        track_genre = str(track.get("genre", "") or genre or "").strip()
        track_year = str(track.get("year", "") or year or "").strip()

        safe_filename = build_track_filename(
            idx=idx,
            total=total,
            artist=artist,
            title=title,
            album=track_album,
        )
        key = safe_filename.lower()
        if key in used_names:
            used_names[key] += 1
            stem = safe_filename[:-4]
            safe_filename = f"{stem} ({used_names[key]}).mp3"
        else:
            used_names[key] = 1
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
        if track_genre:
            cmd.extend(["-metadata", f"genre={track_genre}"])
        if track_year:
            cmd.extend(["-metadata", f"date={track_year}"])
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
                "album": track_album,
                "genre": track_genre,
                "year": track_year,
            }
        )

    return exported


PEAKS_CACHE_VERSION = 2


def generate_waveform_peaks(
    file_path: Path,
    peaks_per_second: int = 10,
    min_peaks: int = 2400,
    max_peaks: int = 120000,
    sample_rate: int = 2000,
) -> dict[str, Any]:
    """Compute high-resolution normalized waveform peaks using FFmpeg.

    Scales peak density with audio duration (~10 peaks/sec) so zoomed-in waveforms
    stay dense and detailed even on 2-hour mixes. Caches in `<stem>.peaks.json`.
    """
    if not file_path.exists():
        raise FileNotFoundError(f"Audio file not found: {file_path}")

    stat = file_path.stat()
    cache_path = file_path.with_suffix(".peaks.json")
    if cache_path.exists():
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            if (
                cached.get("v") == PEAKS_CACHE_VERSION
                and cached.get("size") == stat.st_size
                and cached.get("mtime") == stat.st_mtime
                and isinstance(cached.get("peaks"), list)
                and cached.get("duration")
            ):
                return {
                    "duration": float(cached["duration"]),
                    "peaks": cached["peaks"],
                }
        except (OSError, json.JSONDecodeError, ValueError):
            pass

    ffmpeg = _require_binary("ffmpeg")
    duration = get_audio_duration(file_path)
    total_samples = max(1, int(math.ceil(duration * sample_rate)))
    target_peaks = int(math.ceil(duration * peaks_per_second))
    bucket_count = max(min_peaks, min(max_peaks, target_peaks))
    bucket_count = min(bucket_count, total_samples)
    samples_per_bucket = total_samples / bucket_count

    cmd = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(file_path),
        "-ac",
        "1",
        "-ar",
        str(sample_rate),
        "-f",
        "s16le",
        "-",
    ]
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    assert proc.stdout is not None
    assert proc.stderr is not None

    buckets = [0] * bucket_count
    sample_idx = 0
    leftover = b""

    try:
        while True:
            chunk = proc.stdout.read(65536)
            if not chunk:
                break
            data = leftover + chunk
            even_len = len(data) - (len(data) % 2)
            leftover = data[even_len:]
            if even_len == 0:
                continue

            samples = array.array("h")
            samples.frombytes(data[:even_len])
            for val in samples:
                b_idx = int(sample_idx / samples_per_bucket)
                if b_idx >= bucket_count:
                    b_idx = bucket_count - 1
                amp = -val if val < 0 else val
                if amp > buckets[b_idx]:
                    buckets[b_idx] = amp
                sample_idx += 1
    finally:
        proc.stdout.close()
        err_out = proc.stderr.read().decode("utf-8", errors="replace").strip()
        proc.stderr.close()
        ret = proc.wait()

    if ret != 0 and sample_idx == 0:
        raise RuntimeError(f"ffmpeg peak extraction failed: {err_out or 'unknown error'}")

    max_amp = max(buckets) or 1
    peaks = [round(v / max_amp, 2) for v in buckets]

    payload = {
        "v": PEAKS_CACHE_VERSION,
        "size": stat.st_size,
        "mtime": stat.st_mtime,
        "duration": round(duration, 3),
        "peaks": peaks,
    }
    try:
        cache_path.write_text(json.dumps(payload), encoding="utf-8")
    except OSError:
        pass

    return {"duration": payload["duration"], "peaks": peaks}

