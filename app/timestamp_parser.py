"""Pure-regex parser for YouTube tracklists and timestamps."""

from __future__ import annotations

import re
from typing import Any

# Matches HH:MM:SS, H:MM:SS, MM:SS, M:SS (optionally wrapped in [] or ())
# Ensures it is not embedded inside a larger number or URL clock/port.
_TIMESTAMP_RE = re.compile(
    r"(?<![\d:])(?P<wrap_open>[\[\(])?"
    r"(?P<ts>(?:\d{1,2}:)?\d{1,2}:\d{2})"
    r"(?P<wrap_close>[\]\)])?(?![\d:])"
)

# Leading numbering like "01. ", "1) ", "#3 ", "12 - "
_LEADING_INDEX_RE = re.compile(r"^\s*(?:#?\d{1,3}\s*[\.\)\-–—:]|\(\d{1,3}\)|\[\d{1,3}\])\s*")

# Leading or trailing punctuation separators left after stripping the timestamp
_EDGE_SEPARATORS_RE = re.compile(r"^[\s\-–—:|•·/]+|[\s\-–—:|•·/]+$")

# Artist - Title separator (requires spaces around hyphen/dash to avoid splitting hyphenated words)
_ARTIST_TITLE_RE = re.compile(r"\s+[-–—]\s+")

# Lines that are purely URLs or decorative dividers
_URL_ONLY_RE = re.compile(r"^\s*https?://\S+\s*$", re.IGNORECASE)


def timestamp_to_seconds(ts: str) -> float:
    """Convert a MM:SS or HH:MM:SS string to seconds.

    Raises ValueError if the format or minute/second bounds are invalid.
    """
    parts = ts.strip().split(":")
    if len(parts) == 2:
        minutes, seconds = int(parts[0]), int(parts[1])
        if seconds >= 60:
            raise ValueError(f"Invalid seconds in timestamp: {ts!r}")
        return float(minutes * 60 + seconds)
    if len(parts) == 3:
        hours, minutes, seconds = int(parts[0]), int(parts[1]), int(parts[2])
        if minutes >= 60 or seconds >= 60:
            raise ValueError(f"Invalid minutes/seconds in timestamp: {ts!r}")
        return float(hours * 3600 + minutes * 60 + seconds)
    raise ValueError(f"Unsupported timestamp format: {ts!r}")


def seconds_to_timestamp(seconds: float) -> str:
    """Format seconds as MM:SS or HH:MM:SS."""
    total = max(0, int(round(seconds)))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def split_artist_title(label: str) -> tuple[str, str]:
    """Split a cleaned track label into (artist, title).

    Splits on the first spaced dash (' - ', ' – ', ' — ').
    If no separator is present, returns ('', cleaned_label).
    """
    cleaned = _EDGE_SEPARATORS_RE.sub("", label.strip())
    if not cleaned:
        return "", ""
    parts = _ARTIST_TITLE_RE.split(cleaned, maxsplit=1)
    if len(parts) == 2:
        artist = parts[0].strip()
        title = parts[1].strip()
        if artist and title:
            return artist, title
    return "", cleaned


def _extract_line_track(line: str) -> tuple[float, str] | None:
    """Extract (start_seconds, raw_label) from a single line, or None if junk."""
    stripped = line.strip()
    if not stripped or _URL_ONLY_RE.match(stripped):
        return None

    # Ignore URLs inside lines when scanning for timestamps
    line_without_urls = re.sub(r"https?://\S+", "", stripped)

    match: re.Match[str] | None = None
    start_seconds: float | None = None
    for candidate in _TIMESTAMP_RE.finditer(line_without_urls):
        try:
            start_seconds = timestamp_to_seconds(candidate.group("ts"))
            match = candidate
            break
        except ValueError:
            continue

    if match is None or start_seconds is None:
        return None

    # Remove the matched timestamp (and any matching brackets) from the line
    before = line_without_urls[: match.start()]
    after = line_without_urls[match.end() :]

    # If the timestamp is followed by a range like "00:00 - 03:45 Title", strip the end timestamp too
    range_match = re.match(r"^\s*[-–—~to]+\s*[\[\(]?(?:\d{1,2}:)?\d{1,2}:\d{2}[\]\)]?", after, re.IGNORECASE)
    if range_match:
        after = after[range_match.end() :]

    raw_label = f"{before} {after}".strip()
    raw_label = _LEADING_INDEX_RE.sub("", raw_label)
    raw_label = _EDGE_SEPARATORS_RE.sub("", raw_label)
    raw_label = re.sub(r"\s{2,}", " ", raw_label).strip()
    return start_seconds, raw_label


def parse_timestamps(
    text: str,
    total_duration: float | None = None,
) -> list[dict[str, Any]]:
    """Parse YouTube description or pasted tracklist text into structured tracks.

    Returns a list of dicts sorted by start time:
        {
            "index": int,          # 1-based track index
            "start": float,        # start time in seconds
            "end": float | None,   # end time in seconds (next start or total_duration)
            "artist": str,
            "title": str,
            "label": str,          # combined display label
        }
    """
    if not text or not text.strip():
        return []

    raw_entries: list[tuple[float, str]] = []
    seen_starts: set[float] = set()

    for line in text.splitlines():
        extracted = _extract_line_track(line)
        if extracted is None:
            continue
        start_sec, raw_label = extracted
        if total_duration is not None and start_sec >= total_duration:
            continue
        if start_sec in seen_starts:
            continue
        seen_starts.add(start_sec)
        raw_entries.append((start_sec, raw_label))

    raw_entries.sort(key=lambda item: item[0])

    tracks: list[dict[str, Any]] = []
    for idx, (start_sec, raw_label) in enumerate(raw_entries, start=1):
        artist, title = split_artist_title(raw_label)
        if not title:
            title = f"Track {idx:02d}"
        label = f"{artist} - {title}" if artist else title

        if idx < len(raw_entries):
            end_sec: float | None = raw_entries[idx][0]
        elif total_duration is not None and total_duration > start_sec:
            end_sec = float(total_duration)
        else:
            end_sec = None

        tracks.append(
            {
                "index": idx,
                "start": start_sec,
                "end": end_sec,
                "artist": artist,
                "title": title,
                "label": label,
            }
        )

    return tracks
