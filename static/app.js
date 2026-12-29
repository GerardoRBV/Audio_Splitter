// MP3 Splitter v1.1 — Wavesurfer.js v7 controller, keyboard shortcuts & state
import WaveSurfer from "https://unpkg.com/wavesurfer.js@7/dist/wavesurfer.esm.js";
import RegionsPlugin from "https://unpkg.com/wavesurfer.js@7/dist/plugins/regions.esm.js";
import TimelinePlugin from "https://unpkg.com/wavesurfer.js@7/dist/plugins/timeline.esm.js";

const REGION_PALETTE = [
  "rgba(56, 189, 248, 0.20)",
  "rgba(34, 197, 94, 0.20)",
  "rgba(245, 158, 11, 0.22)",
  "rgba(168, 85, 247, 0.22)",
  "rgba(244, 114, 182, 0.20)",
  "rgba(45, 212, 191, 0.20)",
];

const state = {
  filename: null,
  title: "",
  duration: 0,
  tracks: [], // [{ id, start, end, artist, title }]
  workspaceFiles: [],
  zoom: 0,
  isReady: false,
  ffmpegReady: false,
};

// DOM references
const els = {
  ffmpegBadge: document.getElementById("ffmpeg-badge"),
  globalAlert: document.getElementById("global-alert"),
  downloadForm: document.getElementById("download-form"),
  urlInput: document.getElementById("url-input"),
  downloadBtn: document.getElementById("download-btn"),
  fileUpload: document.getElementById("file-upload"),
  uploadTriggerBtn: document.getElementById("upload-trigger-btn"),
  workspaceSelect: document.getElementById("workspace-select"),
  refreshWorkspaceBtn: document.getElementById("refresh-workspace-btn"),
  activeFileLabel: document.getElementById("active-file-label"),
  currentTime: document.getElementById("current-time"),
  totalDuration: document.getElementById("total-duration"),
  playPauseBtn: document.getElementById("play-pause-btn"),
  seekBackBtn: document.getElementById("seek-back-btn"),
  seekFwdBtn: document.getElementById("seek-fwd-btn"),
  splitPlayheadBtn: document.getElementById("split-playhead-btn"),
  openTimestampsBtn: document.getElementById("open-timestamps-btn"),
  silencePresetSelect: document.getElementById("silence-preset-select"),
  silenceDetectBtn: document.getElementById("silence-detect-btn"),
  identifyTracksBtn: document.getElementById("identify-tracks-btn"),
  zoomSlider: document.getElementById("zoom-slider"),
  zoomOutBtn: document.getElementById("zoom-out-btn"),
  zoomInBtn: document.getElementById("zoom-in-btn"),
  tracksCount: document.getElementById("tracks-count"),
  albumInput: document.getElementById("album-input"),
  genreInput: document.getElementById("genre-input"),
  yearInput: document.getElementById("year-input"),
  outputDirInput: document.getElementById("output-dir-input"),
  chooseFolderBtn: document.getElementById("choose-folder-btn"),
  resetRegionsBtn: document.getElementById("reset-regions-btn"),
  exportBtn: document.getElementById("export-btn"),
  tracksTbody: document.getElementById("tracks-tbody"),
  exportStatus: document.getElementById("export-status"),
  timestampModal: document.getElementById("timestamp-modal"),
  timestampForm: document.getElementById("timestamp-form"),
  timestampTextarea: document.getElementById("timestamp-textarea"),
  closeModalBtn: document.getElementById("close-modal-btn"),
  cancelModalBtn: document.getElementById("cancel-modal-btn"),
};

let wavesurfer = null;
let regionsPlugin = null;
let audioElement = null;
let trackSeq = 1;
let identifyCancelRequested = false;
let isIdentifying = false;

// ---------------------------------------------------------------------------
// Formatting & Alerts
// ---------------------------------------------------------------------------

function formatTime(sec) {
  const safe = Math.max(0, Number(sec) || 0);
  const total = Math.floor(safe);
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  if (h > 0) {
    return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  }
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

function showAlert(message, type = "error") {
  els.globalAlert.textContent = message;
  els.globalAlert.classList.remove("hidden", "info");
  if (type === "info") {
    els.globalAlert.classList.add("info");
  }
}

function clearAlert() {
  els.globalAlert.classList.add("hidden");
  els.globalAlert.textContent = "";
}

function setControlsEnabled(enabled) {
  const controls = [
    els.playPauseBtn,
    els.seekBackBtn,
    els.seekFwdBtn,
    els.splitPlayheadBtn,
    els.openTimestampsBtn,
    els.silencePresetSelect,
    els.silenceDetectBtn,
    els.identifyTracksBtn,
    els.zoomSlider,
    els.zoomOutBtn,
    els.zoomInBtn,
    els.resetRegionsBtn,
    els.exportBtn,
  ];
  controls.forEach((el) => {
    el.disabled = !enabled;
  });
}

// ---------------------------------------------------------------------------
// Wavesurfer v7 Initialization
// ---------------------------------------------------------------------------

function initWaveSurfer(options = {}) {
  if (wavesurfer) {
    wavesurfer.destroy();
    wavesurfer = null;
  }
  if (audioElement) {
    audioElement.pause();
    audioElement.removeAttribute("src");
    audioElement.load();
    audioElement = null;
  }

  regionsPlugin = RegionsPlugin.create();
  const timelinePlugin = TimelinePlugin.create({
    container: "#waveform-timeline",
    height: 22,
    style: {
      fontSize: "11px",
      color: "#9fb1c6",
    },
  });

  const wsConfig = {
    container: "#waveform",
    waveColor: "#334155",
    progressColor: "#38bdf8",
    cursorColor: "#f59e0b",
    cursorWidth: 3,
    dragToSeek: true,
    autoCenter: true,
    height: 136,
    barWidth: 2,
    barGap: 1,
    barRadius: 2,
    normalize: true,
    minPxPerSec: state.zoom,
    plugins: [regionsPlugin, timelinePlugin],
  };

  if (options.media) {
    audioElement = options.media;
    wsConfig.media = options.media;
  }
  if (options.peaks) {
    wsConfig.peaks = options.peaks;
  }
  if (options.duration) {
    wsConfig.duration = options.duration;
  }

  wavesurfer = WaveSurfer.create(wsConfig);

  let readyHandled = false;
  const onReady = (duration) => {
    if (readyHandled) return;
    const resolvedDuration = Number(duration) || Number(options.duration) || 0;
    if (resolvedDuration <= 0) return;
    readyHandled = true;
    state.duration = resolvedDuration;
    state.isReady = true;
    els.totalDuration.textContent = formatTime(resolvedDuration);
    els.currentTime.textContent = formatTime(wavesurfer?.getCurrentTime?.() || 0);
    setControlsEnabled(true);

    if (state.tracks.length === 0) {
      setTracks([
        {
          start: 0,
          end: resolvedDuration,
          artist: "",
          title: state.title || "Track 01",
        },
      ]);
    } else {
      const normalized = state.tracks.map((t, idx, arr) => ({
        ...t,
        end:
          t.end != null && t.end <= resolvedDuration
            ? t.end
            : idx < arr.length - 1
            ? arr[idx + 1].start
            : resolvedDuration,
      }));
      setTracks(normalized);
    }
  };

  wavesurfer.on("ready", onReady);

  wavesurfer.on("timeupdate", (currentTime) => {
    els.currentTime.textContent = formatTime(currentTime);
  });

  wavesurfer.on("play", () => {
    els.playPauseBtn.textContent = "⏸ Pausar";
  });

  wavesurfer.on("pause", () => {
    els.playPauseBtn.textContent = "▶ Reproducir";
  });

  wavesurfer.on("error", (err) => {
    showAlert(`Error al cargar la forma de onda: ${err?.message || err}`);
  });

  regionsPlugin.on("region-updated", (region) => {
    const item = state.tracks.find((t) => t.id === region.id);
    if (!item) return;
    item.start = Number(region.start.toFixed(3));
    item.end = Number(region.end.toFixed(3));
    state.tracks.sort((a, b) => a.start - b.start);
    renderTracksTable();
  });

  regionsPlugin.on("region-double-clicked", (region, e) => {
    e.stopPropagation();
    region.play();
  });

  // When precomputed peaks + duration are provided with an HTML5 <audio> element,
  // ensure controls unlock immediately even before full media buffering completes.
  if (options.peaks && options.duration) {
    onReady(options.duration);
  }
}

// ---------------------------------------------------------------------------
// Track & Region State Management
// ---------------------------------------------------------------------------

function makeTrackId() {
  trackSeq += 1;
  return `trk-${trackSeq}`;
}

function setTracks(rawTracks) {
  state.tracks = rawTracks
    .filter((t) => t.end == null || t.end > t.start)
    .sort((a, b) => a.start - b.start)
    .map((t, idx) => ({
      id: t.id || makeTrackId(),
      start: Number(t.start),
      end: Number(t.end ?? state.duration),
      artist: (t.artist || "").trim(),
      title: (t.title || `Track ${String(idx + 1).padStart(2, "0")}`).trim(),
      genre: (t.genre || "").trim(),
      identifyStatus: t.identifyStatus || "idle",
      identifyNote: t.identifyNote || "",
    }));

  syncRegionsFromState();
  renderTracksTable();
}

function syncRegionsFromState() {
  if (!regionsPlugin) return;
  regionsPlugin.clearRegions();
  state.tracks.forEach((track, idx) => {
    const label = track.artist ? `${track.artist} - ${track.title}` : track.title;
    regionsPlugin.addRegion({
      id: track.id,
      start: track.start,
      end: track.end,
      color: REGION_PALETTE[idx % REGION_PALETTE.length],
      content: `${idx + 1}. ${label}`,
      drag: false,
      resize: true,
    });
  });
}

function splitAtPlayhead() {
  if (!wavesurfer || !state.isReady) return;
  const cursor = Number(wavesurfer.getCurrentTime().toFixed(3));
  if (cursor <= 0.1 || cursor >= state.duration - 0.1) {
    showAlert("Mueve el cursor dentro del audio para crear un corte.", "info");
    return;
  }
  clearAlert();

  const targetIdx = state.tracks.findIndex(
    (t) => cursor > t.start + 0.15 && cursor < t.end - 0.15
  );

  if (targetIdx === -1) {
    // Add a new segment from cursor to end if outside existing regions
    const nextStart =
      state.tracks.find((t) => t.start > cursor)?.start ?? state.duration;
    state.tracks.push({
      id: makeTrackId(),
      start: cursor,
      end: nextStart,
      artist: "",
      title: `Track ${String(state.tracks.length + 1).padStart(2, "0")}`,
    });
  } else {
    const original = state.tracks[targetIdx];
    const secondHalf = {
      id: makeTrackId(),
      start: cursor,
      end: original.end,
      artist: original.artist,
      title: `Track ${String(state.tracks.length + 1).padStart(2, "0")}`,
    };
    original.end = cursor;
    state.tracks.splice(targetIdx + 1, 0, secondHalf);
  }

  syncRegionsFromState();
  renderTracksTable();
}

function renderTracksTable() {
  els.tracksCount.textContent = String(state.tracks.length);

  if (state.tracks.length === 0) {
    els.tracksTbody.innerHTML = `<tr class="empty-row"><td colspan="9">No hay pistas definidas.</td></tr>`;
    return;
  }

  els.tracksTbody.innerHTML = "";
  state.tracks.forEach((track, idx) => {
    const tr = document.createElement("tr");
    if (track.identifyStatus === "identifying") {
      tr.className = "row-identifying";
    }

    const numTd = document.createElement("td");
    numTd.className = "mono";
    numTd.textContent = String(idx + 1).padStart(2, "0");

    const startTd = document.createElement("td");
    startTd.className = "mono";
    startTd.textContent = formatTime(track.start);

    const endTd = document.createElement("td");
    endTd.className = "mono";
    endTd.textContent = formatTime(track.end);

    const durTd = document.createElement("td");
    durTd.className = "mono";
    durTd.textContent = formatTime(Math.max(0, track.end - track.start));

    const artistTd = document.createElement("td");
    const artistInput = document.createElement("input");
    artistInput.type = "text";
    artistInput.value = track.artist;
    artistInput.placeholder = "Artista";
    artistInput.setAttribute("aria-label", `Artista pista ${idx + 1}`);
    artistInput.addEventListener("input", (e) => {
      track.artist = e.target.value;
      updateRegionLabel(track, idx);
    });
    artistTd.appendChild(artistInput);

    const titleTd = document.createElement("td");
    const titleInput = document.createElement("input");
    titleInput.type = "text";
    titleInput.value = track.title;
    titleInput.placeholder = `Track ${String(idx + 1).padStart(2, "0")}`;
    titleInput.setAttribute("aria-label", `Título pista ${idx + 1}`);
    titleInput.addEventListener("input", (e) => {
      track.title = e.target.value;
      updateRegionLabel(track, idx);
    });
    titleTd.appendChild(titleInput);

    const genreTd = document.createElement("td");
    const genreInput = document.createElement("input");
    genreInput.type = "text";
    genreInput.setAttribute("list", "genre-suggestions");
    genreInput.value = track.genre || "";
    genreInput.placeholder = els.genreInput.value.trim() || "Hereda global";
    genreInput.setAttribute("aria-label", `Género pista ${idx + 1}`);
    genreInput.addEventListener("input", (e) => {
      track.genre = e.target.value;
    });
    genreTd.appendChild(genreInput);

    const actionsTd = document.createElement("td");
    const actionWrap = document.createElement("div");
    actionWrap.className = "row-actions";

    const playBtn = document.createElement("button");
    playBtn.type = "button";
    playBtn.className = "btn btn-ghost btn-sm";
    playBtn.textContent = "▶";
    playBtn.title = "Reproducir pista";
    playBtn.setAttribute("aria-label", `Reproducir pista ${idx + 1}`);
    playBtn.addEventListener("click", () => {
      const region = regionsPlugin?.getRegions().find((r) => r.id === track.id);
      if (region) {
        region.play();
      } else if (wavesurfer) {
        wavesurfer.setTime(track.start);
        wavesurfer.play();
      }
    });

    const idBtn = document.createElement("button");
    idBtn.type = "button";
    idBtn.className = "btn btn-ghost btn-sm";
    idBtn.textContent = "🔍";
    idBtn.title = "Identificar esta pista con Shazam";
    idBtn.setAttribute("aria-label", `Identificar pista ${idx + 1}`);
    idBtn.addEventListener("click", async () => {
      if (!state.filename) return;
      track.identifyStatus = "identifying";
      track.identifyNote = "";
      renderTracksTable();
      try {
        const matched = await identifyOneTrack(track, idx);
        track.identifyStatus = matched ? "matched" : "unmatched";
        track.identifyNote = matched
          ? `Identificada: ${track.artist} - ${track.title}`
          : "Sin coincidencia en Shazam";
        renderTracksTable();
        if (matched) {
          showAlert(`Pista ${idx + 1} identificada: ${track.artist} - ${track.title}`, "info");
        } else {
          showAlert(`No se encontró coincidencia para la pista ${idx + 1}.`, "info");
        }
      } catch (err) {
        track.identifyStatus = "error";
        track.identifyNote = err.message;
        renderTracksTable();
        showAlert(err.message);
      }
    });

    const delBtn = document.createElement("button");
    delBtn.type = "button";
    delBtn.className = "btn btn-danger-ghost";
    delBtn.textContent = "✕";
    delBtn.title = "Eliminar pista";
    delBtn.setAttribute("aria-label", `Eliminar pista ${idx + 1}`);
    delBtn.addEventListener("click", () => {
      state.tracks = state.tracks.filter((t) => t.id !== track.id);
      syncRegionsFromState();
      renderTracksTable();
    });

    actionWrap.append(playBtn, idBtn, delBtn);
    actionsTd.appendChild(actionWrap);

    const statusTd = document.createElement("td");
    statusTd.className = "col-status";
    const badge = document.createElement("span");
    const status = track.identifyStatus || "idle";
    badge.className = `id-badge ${status}`;
    if (status === "identifying") {
      badge.title = "Identificando…";
      badge.setAttribute("aria-label", `Pista ${idx + 1} identificando`);
    } else if (status === "matched") {
      badge.textContent = "✓";
      badge.title = track.identifyNote || "Identificada";
      badge.setAttribute("aria-label", `Pista ${idx + 1} identificada`);
    } else if (status === "unmatched") {
      badge.textContent = "?";
      badge.title = track.identifyNote || "Sin coincidencia en Shazam";
      badge.setAttribute("aria-label", `Pista ${idx + 1} sin coincidencia`);
    } else if (status === "error") {
      badge.textContent = "!";
      badge.title = track.identifyNote || "Error al identificar";
      badge.setAttribute("aria-label", `Error al identificar pista ${idx + 1}`);
    } else {
      badge.textContent = "—";
      badge.title = "Pendiente";
      badge.setAttribute("aria-label", `Pista ${idx + 1} pendiente`);
    }
    statusTd.appendChild(badge);

    tr.append(numTd, startTd, endTd, durTd, artistTd, titleTd, genreTd, actionsTd, statusTd);
    els.tracksTbody.appendChild(tr);
  });
}

function updateRegionLabel(track, idx) {
  const region = regionsPlugin?.getRegions().find((r) => r.id === track.id);
  if (!region) return;
  const label = track.artist ? `${track.artist} - ${track.title}` : track.title;
  region.setOptions({ content: `${idx + 1}. ${label}` });
}

// ---------------------------------------------------------------------------
// API Interactions
// ---------------------------------------------------------------------------

async function checkHealth() {
  try {
    const res = await fetch("/api/health");
    const data = await res.json();
    state.ffmpegReady = Boolean(data.ffmpeg && data.ffprobe);
    if (state.ffmpegReady) {
      els.ffmpegBadge.textContent = "FFmpeg + FFprobe listos";
      els.ffmpegBadge.classList.add("ok");
    } else {
      els.ffmpegBadge.textContent = "FFmpeg no detectado en PATH";
      els.ffmpegBadge.classList.add("warn");
      showAlert(
        "Aviso: FFmpeg y/o FFprobe no están en el PATH del sistema. Puedes cargar y reproducir MP3 locales, pero la descarga yt-dlp, detección de silencios y exportación requieren FFmpeg en el PATH."
      );
    }
  } catch {
    els.ffmpegBadge.textContent = "Sin conexión al backend";
    els.ffmpegBadge.classList.add("warn");
  }
}

async function refreshWorkspace(selectFilename = null) {
  try {
    const res = await fetch("/api/workspace");
    const data = await res.json();
    state.workspaceFiles = data.files || [];

    els.workspaceSelect.innerHTML = `<option value="">— Selecciona un MP3 (${state.workspaceFiles.length}) —</option>`;
    state.workspaceFiles.forEach((f) => {
      const opt = document.createElement("option");
      opt.value = f.filename;
      const durLabel = f.duration ? ` (${formatTime(f.duration)})` : "";
      opt.textContent = `${f.filename}${durLabel}`;
      els.workspaceSelect.appendChild(opt);
    });

    if (selectFilename) {
      els.workspaceSelect.value = selectFilename;
    }
  } catch (err) {
    showAlert(`No se pudo cargar el workspace: ${err.message}`);
  }
}

async function loadAudioIntoEditor(fileMeta) {
  clearAlert();
  els.exportStatus.classList.add("hidden");
  state.filename = fileMeta.filename;
  state.title = fileMeta.title || fileMeta.filename.replace(/\.mp3$/i, "");
  state.isReady = false;
  state.zoom = 0;
  els.zoomSlider.value = "0";
  state.tracks = (fileMeta.tracks || []).map((t) => ({
    id: makeTrackId(),
    start: t.start,
    end: t.end,
    artist: t.artist || "",
    title: t.title || "",
  }));

  els.activeFileLabel.textContent = `${fileMeta.filename} — generando forma de onda…`;
  els.albumInput.value = state.title;
  els.playPauseBtn.textContent = "▶ Reproducir";
  setControlsEnabled(false);

  const audioUrl = `/api/audio/${encodeURIComponent(fileMeta.filename)}`;
  const media = new Audio();
  media.preload = "metadata";
  media.src = audioUrl;

  try {
    const peaksRes = await fetch(`/api/peaks/${encodeURIComponent(fileMeta.filename)}`);
    if (peaksRes.ok) {
      const peaksData = await peaksRes.json();
      els.activeFileLabel.textContent = fileMeta.filename;
      initWaveSurfer({
        media,
        peaks: [peaksData.peaks],
        duration: peaksData.duration,
      });
      return;
    }
  } catch {
    // Fallback to direct media loading below
  }

  els.activeFileLabel.textContent = fileMeta.filename;
  initWaveSurfer({ media });
}

async function handleDownload(e) {
  e.preventDefault();
  const url = els.urlInput.value.trim();
  if (!url) return;

  clearAlert();
  els.downloadBtn.disabled = true;
  els.downloadBtn.textContent = "Descargando…";

  try {
    const res = await fetch("/api/download", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
    });
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || "Error al descargar.");
    }
    await refreshWorkspace(data.filename);
    loadAudioIntoEditor(data);
    els.urlInput.value = "";
    if (data.tracks?.length > 0) {
      showAlert(
        `Descargado: ${data.filename}. Se cargaron ${data.tracks.length} pistas desde ${data.track_source}.`,
        "info"
      );
    }
  } catch (err) {
    showAlert(err.message);
  } finally {
    els.downloadBtn.disabled = false;
    els.downloadBtn.textContent = "Descargar MP3";
  }
}

async function handleUpload() {
  const file = els.fileUpload.files?.[0];
  if (!file) {
    els.fileUpload.click();
    return;
  }

  clearAlert();
  els.uploadTriggerBtn.disabled = true;
  els.uploadTriggerBtn.textContent = "Subiendo…";

  try {
    const formData = new FormData();
    formData.append("file", file);
    const res = await fetch("/api/upload", {
      method: "POST",
      body: formData,
    });
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || "Error al subir el archivo.");
    }
    await refreshWorkspace(data.filename);
    loadAudioIntoEditor(data);
    els.fileUpload.value = "";
  } catch (err) {
    showAlert(err.message);
  } finally {
    els.uploadTriggerBtn.disabled = false;
    els.uploadTriggerBtn.textContent = "Subir MP3";
  }
}

async function handleSilenceDetect() {
  if (!state.filename || !state.isReady) return;
  clearAlert();
  els.silenceDetectBtn.disabled = true;
  els.silenceDetectBtn.textContent = "Analizando…";

  const presets = {
    balanced: { noise_db: -30, min_duration: 0.8, min_track_duration: 45, adaptive: true },
    sensitive: { noise_db: -26, min_duration: 0.55, min_track_duration: 40, adaptive: true },
    strict: { noise_db: -36, min_duration: 1.4, min_track_duration: 45, adaptive: false },
  };
  const cfg = presets[els.silencePresetSelect?.value] || presets.balanced;

  try {
    const res = await fetch("/api/silence-detect", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        filename: state.filename,
        ...cfg,
      }),
    });
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || "Error en detección de silencios.");
    }

    const points = (data.silences || [])
      .map((s) => s.midpoint)
      .filter((p) => p > 2 && p < state.duration - 2);

    if (points.length === 0) {
      showAlert(
        `No se detectaron silencios con el perfil actual (${cfg.noise_db}dB / ${cfg.min_duration}s). Prueba el modo "Sensible".`,
        "info"
      );
      return;
    }

    const boundaries = [0, ...points, state.duration];
    const generated = [];
    for (let i = 0; i < boundaries.length - 1; i += 1) {
      generated.push({
        start: boundaries[i],
        end: boundaries[i + 1],
        artist: "",
        title: `Track ${String(i + 1).padStart(2, "0")}`,
      });
    }
    setTracks(generated);
    showAlert(`Se generaron ${generated.length} pistas usando ${points.length} silencios detectados.`, "info");
  } catch (err) {
    showAlert(err.message);
  } finally {
    els.silenceDetectBtn.disabled = false;
    els.silenceDetectBtn.textContent = "🔇 Detectar silencios";
  }
}

async function identifyOneTrack(track, idx) {
  const res = await fetch("/api/identify-track", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      filename: state.filename,
      start: track.start,
      end: track.end,
    }),
  });
  const data = await res.json();
  if (!res.ok) {
    throw new Error(data.detail || "Error al identificar la pista.");
  }
  if (!data.matched) {
    return false;
  }

  if (data.artist) track.artist = data.artist;
  if (data.title) track.title = data.title;
  if (data.genre && !track.genre) track.genre = data.genre;
  if (data.year && !els.yearInput.value.trim()) {
    els.yearInput.value = data.year;
  }
  if (data.genre && !els.genreInput.value.trim()) {
    els.genreInput.value = data.genre;
  }
  updateRegionLabel(track, idx);
  return true;
}

async function handleIdentifyAllTracks() {
  if (!state.filename || state.tracks.length === 0) return;

  if (isIdentifying) {
    identifyCancelRequested = true;
    els.identifyTracksBtn.textContent = "Deteniendo…";
    return;
  }

  clearAlert();
  isIdentifying = true;
  identifyCancelRequested = false;

  const total = state.tracks.length;
  let matchedCount = 0;
  let errorCount = 0;

  try {
    for (let i = 0; i < total; i += 1) {
      if (identifyCancelRequested) break;
      const track = state.tracks[i];
      track.identifyStatus = "identifying";
      track.identifyNote = "";
      els.identifyTracksBtn.textContent = `⏹ Identificando ${i + 1}/${total}…`;
      renderTracksTable();
      try {
        const matched = await identifyOneTrack(track, i);
        if (matched) {
          matchedCount += 1;
          track.identifyStatus = "matched";
          track.identifyNote = `Identificada: ${track.artist} - ${track.title}`;
        } else {
          track.identifyStatus = "unmatched";
          track.identifyNote = "Sin coincidencia en Shazam";
        }
      } catch (err) {
        errorCount += 1;
        track.identifyStatus = "error";
        track.identifyNote = err.message;
        showAlert(`Pista ${i + 1}: ${err.message}`);
      }
      renderTracksTable();
      if (i < total - 1 && !identifyCancelRequested) {
        await new Promise((resolve) => setTimeout(resolve, 750));
      }
    }

    const errSuffix = errorCount > 0 ? ` (${errorCount} con error)` : "";
    if (identifyCancelRequested) {
      showAlert(
        `Identificación detenida: ${matchedCount} de ${total} pistas identificadas${errSuffix}.`,
        "info"
      );
    } else {
      showAlert(
        `Identificación completada: ${matchedCount} de ${total} pistas reconocidas${errSuffix}.`,
        "info"
      );
    }
  } finally {
    isIdentifying = false;
    identifyCancelRequested = false;
    els.identifyTracksBtn.textContent = "🎵 Identificar pistas";
  }
}

async function handleApplyTimestamps(e) {
  e.preventDefault();
  const text = els.timestampTextarea.value.trim();
  if (!text) return;

  try {
    const res = await fetch("/api/parse-timestamps", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        text,
        total_duration: state.duration || null,
      }),
    });
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || "No se pudieron parsear los timestamps.");
    }
    if (!data.tracks || data.tracks.length === 0) {
      showAlert("No se encontraron timestamps válidos en el texto pegado.", "info");
      return;
    }
    setTracks(data.tracks);
    els.timestampModal.close();
    showAlert(`Se aplicaron ${data.tracks.length} pistas desde timestamps.`, "info");
  } catch (err) {
    showAlert(err.message);
  }
}

async function handleChooseFolder() {
  clearAlert();
  els.chooseFolderBtn.disabled = true;
  els.chooseFolderBtn.textContent = "Abriendo…";

  try {
    const res = await fetch("/api/choose-folder", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        initial_dir: els.outputDirInput.value.trim(),
      }),
    });
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || "No se pudo seleccionar la carpeta.");
    }
    if (data.folder) {
      els.outputDirInput.value = data.folder;
      localStorage.setItem("mp3splitter.outputDir", data.folder);
    }
  } catch (err) {
    showAlert(err.message);
  } finally {
    els.chooseFolderBtn.disabled = false;
    els.chooseFolderBtn.textContent = "📁 Elegir…";
  }
}

async function handleExport() {
  if (!state.filename || state.tracks.length === 0) return;
  clearAlert();
  els.exportStatus.classList.add("hidden");
  els.exportBtn.disabled = true;
  els.exportBtn.textContent = "Exportando…";

  try {
    const outputDir = els.outputDirInput.value.trim();
    if (outputDir) {
      localStorage.setItem("mp3splitter.outputDir", outputDir);
    } else {
      localStorage.removeItem("mp3splitter.outputDir");
    }

    const payload = {
      filename: state.filename,
      album: els.albumInput.value.trim(),
      genre: els.genreInput.value.trim(),
      year: els.yearInput.value.trim(),
      output_dir: outputDir,
      tracks: state.tracks.map((t) => ({
        start: t.start,
        end: t.end,
        artist: t.artist,
        title: t.title,
        genre: t.genre || "",
      })),
    };
    const res = await fetch("/api/export", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || "Error al exportar pistas.");
    }

    els.exportStatus.innerHTML = "";
    const summary = document.createElement("div");
    summary.textContent = `Exportación completada: ${data.count} pista(s) guardada(s) en ${data.output_dir}`;
    els.exportStatus.appendChild(summary);

    if (Array.isArray(data.exported) && data.exported.length > 0) {
      const list = document.createElement("ul");
      list.className = "export-list";
      data.exported.forEach((item) => {
        const li = document.createElement("li");
        li.textContent = item.filename;
        list.appendChild(li);
      });
      els.exportStatus.appendChild(list);
    }
    els.exportStatus.classList.remove("hidden");
  } catch (err) {
    showAlert(err.message);
  } finally {
    els.exportBtn.disabled = false;
    els.exportBtn.textContent = "⬇ Exportar MP3s (-c copy)";
  }
}

// ---------------------------------------------------------------------------
// Zoom & Keyboard Shortcuts (guarded against inputs/modals)
// ---------------------------------------------------------------------------

function applyZoom(newZoom) {
  const clamped = Math.max(0, Math.min(120, Number(newZoom) || 0));
  state.zoom = clamped;
  els.zoomSlider.value = String(clamped);
  if (wavesurfer && state.isReady) {
    wavesurfer.zoom(clamped);
  }
}

function isEditableTarget(target) {
  if (!target) return false;
  const tag = target.tagName?.toUpperCase();
  return (
    tag === "INPUT" ||
    tag === "TEXTAREA" ||
    tag === "SELECT" ||
    target.isContentEditable
  );
}

document.addEventListener("keydown", (e) => {
  if (els.timestampModal.open || isEditableTarget(e.target)) return;
  if (!wavesurfer || !state.isReady) return;

  if (e.code === "Space") {
    e.preventDefault();
    wavesurfer.playPause();
  } else if (e.key === "s" || e.key === "S" || e.key === "m" || e.key === "M") {
    e.preventDefault();
    splitAtPlayhead();
  } else if (e.key === "ArrowLeft") {
    e.preventDefault();
    wavesurfer.setTime(Math.max(0, wavesurfer.getCurrentTime() - 5));
  } else if (e.key === "ArrowRight") {
    e.preventDefault();
    wavesurfer.setTime(Math.min(state.duration, wavesurfer.getCurrentTime() + 5));
  } else if (e.key === "+" || e.key === "=") {
    e.preventDefault();
    applyZoom(state.zoom + 15);
  } else if (e.key === "-" || e.key === "_") {
    e.preventDefault();
    applyZoom(state.zoom - 15);
  }
});

// ---------------------------------------------------------------------------
// Event Wiring
// ---------------------------------------------------------------------------

els.downloadForm.addEventListener("submit", handleDownload);
els.uploadTriggerBtn.addEventListener("click", handleUpload);
els.fileUpload.addEventListener("change", () => {
  if (els.fileUpload.files?.length) handleUpload();
});

els.refreshWorkspaceBtn.addEventListener("click", () => refreshWorkspace(state.filename));
els.workspaceSelect.addEventListener("change", () => {
  const selected = els.workspaceSelect.value;
  if (!selected) return;
  const meta = state.workspaceFiles.find((f) => f.filename === selected);
  if (meta) loadAudioIntoEditor(meta);
});

els.playPauseBtn.addEventListener("click", () => wavesurfer?.playPause());
els.seekBackBtn.addEventListener("click", () => {
  if (wavesurfer) wavesurfer.setTime(Math.max(0, wavesurfer.getCurrentTime() - 5));
});
els.seekFwdBtn.addEventListener("click", () => {
  if (wavesurfer) wavesurfer.setTime(Math.min(state.duration, wavesurfer.getCurrentTime() + 5));
});

els.splitPlayheadBtn.addEventListener("click", splitAtPlayhead);
els.silenceDetectBtn.addEventListener("click", handleSilenceDetect);
els.identifyTracksBtn.addEventListener("click", handleIdentifyAllTracks);
els.chooseFolderBtn.addEventListener("click", handleChooseFolder);
els.outputDirInput.addEventListener("change", () => {
  const val = els.outputDirInput.value.trim();
  if (val) {
    localStorage.setItem("mp3splitter.outputDir", val);
  } else {
    localStorage.removeItem("mp3splitter.outputDir");
  }
});
els.exportBtn.addEventListener("click", handleExport);

els.resetRegionsBtn.addEventListener("click", () => {
  if (!state.isReady) return;
  setTracks([
    {
      start: 0,
      end: state.duration,
      artist: "",
      title: state.title || "Track 01",
    },
  ]);
});

els.zoomSlider.addEventListener("input", (e) => applyZoom(e.target.value));
els.zoomOutBtn.addEventListener("click", () => applyZoom(state.zoom - 15));
els.zoomInBtn.addEventListener("click", () => applyZoom(state.zoom + 15));

els.openTimestampsBtn.addEventListener("click", () => {
  els.timestampModal.showModal();
  els.timestampTextarea.focus();
});
els.closeModalBtn.addEventListener("click", () => els.timestampModal.close());
els.cancelModalBtn.addEventListener("click", () => els.timestampModal.close());
els.timestampForm.addEventListener("submit", handleApplyTimestamps);

// Restore preferred export folder if previously chosen
const savedOutputDir = localStorage.getItem("mp3splitter.outputDir");
if (savedOutputDir) {
  els.outputDirInput.value = savedOutputDir;
}

// Boot
checkHealth();
refreshWorkspace();
