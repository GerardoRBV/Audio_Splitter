# Audio_Splitter (`mp3-splitter` v1.1)

Aplicación web local ligera (`FastAPI` + `Wavesurfer.js v7` + `FFmpeg` + `yt-dlp`) para ingerir archivos MP3 largos (desde YouTube o desde tu PC), definir puntos de corte exactos (en vivo, por capítulos/timestamps o por detección de silencios) y exportar pistas individuales **sin pérdida de calidad** (`-c copy`) con metadatos ID3.

## Requisitos previos

- Python 3.11+
- `ffmpeg` y `ffprobe` instalados y disponibles en el `PATH` del sistema.

## Instalación y ejecución

```bash
pip install -r requirements.txt
uvicorn app.main:app --port 8000
```

Abre `http://127.0.0.1:8000` en tu navegador.

## Pruebas unitarias

```bash
python -m pytest
```
