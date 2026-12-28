# MP3 Splitter — Pipeline de Ingesta para AutoRockola (v1.1)

## 1. Objetivo

Aplicación web local ligera (`FastAPI` + `Wavesurfer.js v7` + `FFmpeg` +
`yt-dlp`) para obtener o cargar archivos MP3 largos (mixes o álbumes completos),
reproducirlos en el navegador, determinar puntos de corte exactos (en vivo
escuchando, por capítulos/timestamps de YouTube o por detección de silencios) y
exportar canciones individuales **sin pérdida de calidad** (`-c copy`) con
metadatos ID3.

## 2. Stack Obligatorio

- **Backend:** Python 3.11+, FastAPI, Uvicorn, Pydantic v2, `yt-dlp`,
  `python-multipart`, `pytest`.
- **Motor de Audio:** `ffmpeg` y `ffprobe` vía `subprocess` (uso estricto de
  `-c copy` al cortar para evitar recodificación).
- **Frontend:** HTML5 semántico, CSS moderno (modo oscuro de alto contraste) y
  JavaScript Vanilla (ES Modules) con **Wavesurfer.js v7** (`RegionsPlugin` +
  `TimelinePlugin`). Cero frameworks pesados.

## 3. Estructura Modular

```text
mp3-splitter/
├── app/
│   ├── __init__.py
│   ├── main.py              # API FastAPI y servidor de estáticos
│   ├── downloader.py        # Ingesta con yt-dlp (MP3 + extracción de capítulos/descripción)
│   ├── audio_processor.py   # FFmpeg: duración, silencedetect y exportación -c copy
│   └── timestamp_parser.py  # Parser Regex puro para timestamps de YouTube
├── static/
│   ├── index.html           # UI accesible y responsiva
│   ├── styles.css           # Tema oscuro, focus rings y layout limpio
│   └── app.js               # Controlador Wavesurfer, atajos de teclado y estado
├── tests/
│   └── test_timestamp_parser.py
├── workspace/               # MP3 descargados o subidos (ignorado en .gitignore)
├── exports/                 # Carpetas de salida por archivo (ignorado en .gitignore)
└── requirements.txt
```
