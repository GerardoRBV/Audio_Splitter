"""FastAPI application for MP3 Splitter (v1.1)."""

from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path
from typing import Any, Iterator

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.audio_processor import (
    check_ffmpeg_available,
    detect_silences,
    export_tracks,
    generate_waveform_peaks,
    get_audio_duration,
    sanitize_filename,
)
from app.downloader import download_audio
from app.timestamp_parser import parse_timestamps
from app.track_identifier import identify_track_segment

BASE_DIR = Path(__file__).resolve().parent.parent
WORKSPACE_DIR = BASE_DIR / "workspace"
EXPORTS_DIR = BASE_DIR / "exports"
STATIC_DIR = BASE_DIR / "static"

WORKSPACE_DIR.mkdir(parents=True, exist_ok=True)
EXPORTS_DIR.mkdir(parents=True, exist_ok=True)

CHUNK_SIZE = 64 * 1024  # 64 KiB for smooth HTTP Range streaming
_RANGE_RE = re.compile(r"bytes=(\d*)-(\d*)")

app = FastAPI(
    title="MP3 Splitter — AutoRockola Ingest Pipeline",
    version="1.1.0",
)

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


# ---------------------------------------------------------------------------
# Pydantic Schemas
# ---------------------------------------------------------------------------


class DownloadRequest(BaseModel):
    url: str = Field(..., min_length=5, description="URL de YouTube u origen compatible con yt-dlp")


class ParseTimestampsRequest(BaseModel):
    text: str = Field(..., description="Texto con timestamps (MM:SS o HH:MM:SS)")
    total_duration: float | None = Field(default=None, ge=0)


class SilenceDetectRequest(BaseModel):
    filename: str = Field(..., min_length=1)
    noise_db: float = Field(default=-30.0, le=-10.0, ge=-90.0)
    min_duration: float = Field(default=0.8, gt=0.1, le=30.0)
    min_track_duration: float = Field(default=45.0, ge=5.0, le=600.0)
    adaptive: bool = True


class TrackItem(BaseModel):
    start: float = Field(..., ge=0)
    end: float = Field(..., gt=0)
    artist: str = ""
    title: str = ""
    album: str = ""
    genre: str = ""
    year: str = ""


class ExportRequest(BaseModel):
    filename: str = Field(..., min_length=1)
    album: str = ""
    genre: str = ""
    year: str = ""
    output_dir: str = ""
    tracks: list[TrackItem] = Field(..., min_length=1)


class ChooseFolderRequest(BaseModel):
    initial_dir: str = ""


class IdentifyTrackRequest(BaseModel):
    filename: str = Field(..., min_length=1)
    start: float = Field(..., ge=0)
    end: float = Field(..., gt=0)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _resolve_workspace_file(filename: str) -> Path:
    """Safely resolve a filename inside WORKSPACE_DIR preventing path traversal."""
    if not filename or Path(filename).name != filename:
        raise HTTPException(status_code=400, detail="Nombre de archivo inválido.")
    target = (WORKSPACE_DIR / filename).resolve()
    if target.parent != WORKSPACE_DIR.resolve():
        raise HTTPException(status_code=400, detail="Ruta fuera del workspace.")
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail=f"Archivo no encontrado: {filename}")
    return target


def _load_sidecar_meta(mp3_path: Path) -> dict[str, Any]:
    meta_path = mp3_path.with_suffix(".meta.json")
    if not meta_path.exists():
        return {}
    try:
        return json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _file_chunk_iterator(path: Path, start: int, end: int) -> Iterator[bytes]:
    with path.open("rb") as fh:
        fh.seek(start)
        remaining = end - start + 1
        while remaining > 0:
            data = fh.read(min(CHUNK_SIZE, remaining))
            if not data:
                break
            remaining -= len(data)
            yield data


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@app.get("/", include_in_schema=False)
async def serve_index() -> FileResponse:
    index_path = STATIC_DIR / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=404, detail="Frontend no encontrado.")
    return FileResponse(index_path)


@app.get("/api/health")
async def health_check() -> dict[str, Any]:
    bins = check_ffmpeg_available()
    return {
        "status": "ok",
        "ffmpeg": bins["ffmpeg"] is not None,
        "ffprobe": bins["ffprobe"] is not None,
        "ffmpeg_path": bins["ffmpeg"],
        "ffprobe_path": bins["ffprobe"],
    }


@app.get("/api/workspace")
async def list_workspace() -> dict[str, Any]:
    WORKSPACE_DIR.mkdir(parents=True, exist_ok=True)
    items: list[dict[str, Any]] = []
    mp3_files = sorted(
        WORKSPACE_DIR.glob("*.mp3"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for mp3 in mp3_files:
        stat = mp3.stat()
        meta = _load_sidecar_meta(mp3)
        duration = meta.get("duration")
        if duration is None:
            try:
                duration = get_audio_duration(mp3)
            except Exception:
                duration = None
        items.append(
            {
                "filename": mp3.name,
                "title": meta.get("title") or mp3.stem,
                "size_bytes": stat.st_size,
                "modified_at": stat.st_mtime,
                "duration": duration,
                "track_source": meta.get("track_source", "none"),
                "tracks": meta.get("tracks", []),
            }
        )
    return {"files": items}


@app.post("/api/upload")
async def upload_audio(file: UploadFile = File(...)) -> dict[str, Any]:
    original_name = file.filename or "audio.mp3"
    if not original_name.lower().endswith(".mp3"):
        raise HTTPException(
            status_code=400,
            detail="Solo se admiten archivos .mp3 en esta versión.",
        )

    stem = sanitize_filename(Path(original_name).stem, fallback="uploaded_audio")
    dest_name = f"{stem}.mp3"
    dest_path = WORKSPACE_DIR / dest_name
    WORKSPACE_DIR.mkdir(parents=True, exist_ok=True)

    try:
        with dest_path.open("wb") as out_fh:
            while True:
                chunk = await file.read(CHUNK_SIZE)
                if not chunk:
                    break
                out_fh.write(chunk)
    finally:
        await file.close()

    duration: float | None = None
    try:
        duration = await asyncio.to_thread(get_audio_duration, dest_path)
    except Exception:
        duration = None

    return {
        "filename": dest_name,
        "title": stem,
        "size_bytes": dest_path.stat().st_size,
        "duration": duration,
        "track_source": "none",
        "tracks": [],
    }


@app.post("/api/download")
async def download_from_url(payload: DownloadRequest) -> dict[str, Any]:
    try:
        result = await asyncio.to_thread(download_audio, payload.url, WORKSPACE_DIR)
        return result
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=500, detail=f"Error al descargar audio: {exc}"
        ) from exc


@app.get("/api/audio/{filename}")
async def stream_audio(filename: str, request: Request) -> StreamingResponse:
    """Stream MP3 audio with full HTTP Range support (206 Partial Content)."""
    file_path = _resolve_workspace_file(filename)
    file_size = file_path.stat().st_size
    range_header = request.headers.get("range")

    if not range_header:
        headers = {
            "Accept-Ranges": "bytes",
            "Content-Length": str(file_size),
        }
        return StreamingResponse(
            _file_chunk_iterator(file_path, 0, max(0, file_size - 1)),
            status_code=200,
            media_type="audio/mpeg",
            headers=headers,
        )

    match = _RANGE_RE.match(range_header.strip())
    if not match:
        raise HTTPException(status_code=416, detail="Encabezado Range inválido.")

    start_str, end_str = match.groups()
    if start_str == "" and end_str == "":
        raise HTTPException(status_code=416, detail="Rango vacío.")

    if start_str == "":
        # Suffix range: bytes=-500
        suffix_len = int(end_str)
        start = max(0, file_size - suffix_len)
        end = file_size - 1
    else:
        start = int(start_str)
        end = int(end_str) if end_str else file_size - 1

    if start >= file_size or end < start:
        raise HTTPException(
            status_code=416,
            detail="Rango fuera de los límites del archivo.",
            headers={"Content-Range": f"bytes */{file_size}"},
        )

    end = min(end, file_size - 1)
    content_length = end - start + 1
    headers = {
        "Content-Range": f"bytes {start}-{end}/{file_size}",
        "Accept-Ranges": "bytes",
        "Content-Length": str(content_length),
    }

    return StreamingResponse(
        _file_chunk_iterator(file_path, start, end),
        status_code=206,
        media_type="audio/mpeg",
        headers=headers,
    )


@app.get("/api/peaks/{filename}")
async def get_audio_peaks(filename: str) -> dict[str, Any]:
    """Return server-computed waveform peaks so long MP3s never exceed WebAudio RAM."""
    file_path = _resolve_workspace_file(filename)
    try:
        result = await asyncio.to_thread(generate_waveform_peaks, file_path)
        return {
            "filename": filename,
            "duration": result["duration"],
            "peaks": result["peaks"],
        }
    except RuntimeError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/api/parse-timestamps")
async def parse_timestamps_endpoint(payload: ParseTimestampsRequest) -> dict[str, Any]:
    tracks = parse_timestamps(payload.text, total_duration=payload.total_duration)
    return {"tracks": tracks, "count": len(tracks)}


@app.post("/api/identify-track")
async def identify_track_endpoint(payload: IdentifyTrackRequest) -> dict[str, Any]:
    file_path = _resolve_workspace_file(payload.filename)
    if payload.end <= payload.start:
        raise HTTPException(status_code=400, detail="Rango de pista inválido.")
    try:
        return await identify_track_segment(file_path, payload.start, payload.end)
    except RuntimeError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Error al identificar la pista: {exc}",
        ) from exc


@app.post("/api/silence-detect")
async def silence_detect_endpoint(payload: SilenceDetectRequest) -> dict[str, Any]:
    file_path = _resolve_workspace_file(payload.filename)
    try:
        silences = await asyncio.to_thread(
            detect_silences,
            file_path,
            payload.noise_db,
            payload.min_duration,
            payload.min_track_duration,
            payload.adaptive,
        )
        return {"silences": silences, "count": len(silences)}
    except RuntimeError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _open_native_folder_dialog(initial_dir: str = "") -> str:
    """Open native OS folder picker dialog and return selected path (or empty string)."""
    import tkinter as tk
    from tkinter import filedialog

    root = tk.Tk()
    root.withdraw()
    try:
        root.attributes("-topmost", True)
    except Exception:
        pass

    start_dir = initial_dir.strip() if initial_dir else str(EXPORTS_DIR)
    if not Path(start_dir).exists():
        start_dir = str(EXPORTS_DIR)

    try:
        selected = filedialog.askdirectory(
            parent=root,
            title="Selecciona la carpeta de exportación",
            initialdir=start_dir,
            mustexist=False,
        )
        return str(Path(selected)) if selected else ""
    finally:
        root.destroy()


@app.post("/api/choose-folder")
async def choose_folder_endpoint(payload: ChooseFolderRequest | None = None) -> dict[str, Any]:
    initial = payload.initial_dir if payload else ""
    try:
        folder = await asyncio.to_thread(_open_native_folder_dialog, initial)
        return {"folder": folder}
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"No se pudo abrir el selector de carpetas: {exc}",
        ) from exc


@app.post("/api/export")
async def export_audio_endpoint(payload: ExportRequest) -> dict[str, Any]:
    file_path = _resolve_workspace_file(payload.filename)
    custom_dir = payload.output_dir.strip()
    if custom_dir:
        try:
            output_dir = Path(custom_dir).expanduser().resolve()
        except Exception as exc:
            raise HTTPException(
                status_code=400, detail=f"Carpeta de salida inválida: {custom_dir}"
            ) from exc
    else:
        folder_label = payload.album.strip() or file_path.stem
        export_folder_name = sanitize_filename(folder_label, fallback="export")
        output_dir = EXPORTS_DIR / export_folder_name

    tracks_dicts = [t.model_dump() for t in payload.tracks]
    try:
        exported = await asyncio.to_thread(
            export_tracks,
            file_path,
            output_dir,
            tracks_dicts,
            payload.album,
            payload.genre,
            payload.year,
        )
        return {
            "output_dir": str(output_dir),
            "count": len(exported),
            "exported": exported,
        }
    except (ValueError, RuntimeError, OSError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
