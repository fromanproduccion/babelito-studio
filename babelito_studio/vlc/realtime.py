"""Motor en tiempo real (lookahead) para subtítulos en español sobre VLC Player."""

from __future__ import annotations

import logging
import threading
import time
import urllib.parse
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

import numpy as np

from babelito_studio.core.engine import resolve_device_and_compute
from babelito_studio.core.exporters import default_srt_path, export_srt
from babelito_studio.core.media import TARGET_SAMPLE_RATE
from babelito_studio.core.models import SubtitleSegment, SUPPORTED_LANGUAGES
from babelito_studio.core.translator import SpanishTranslator

logger = logging.getLogger(__name__)


def uri_to_local_path(uri: str) -> str:
    """Convierte un file:// URI de VLC en ruta local del sistema operativo."""
    raw = (uri or "").strip()
    if not raw.lower().startswith("file://"):
        return raw
    parsed = urllib.parse.urlparse(raw)
    path = urllib.parse.unquote(parsed.path or "")
    # Windows file:///C:/video.mp4 -> C:/video.mp4
    if len(path) >= 3 and path[0] == "/" and path[2] == ":":
        path = path[1:]
    return path


@dataclass
class RealtimeStatus:
    running: bool = False
    paused: bool = False
    playback_time_sec: float = 0.0
    detected_language: str = "auto"
    model_size: str = "small"
    current_subtitle_es: str = ""
    current_subtitle_original: str = ""
    status_message: str = "Esperando VLC..."
    cues_count: int = 0
    media_name: str = ""


class RealtimeVlcEngine:
    """Decodifica audio por adelantado desde el punto de reproducción de VLC y traduce en vivo."""

    def __init__(
        self,
        chunk_sec: float = 5.0,
        lookahead_sec: float = 24.0,
        translator: Optional[SpanishTranslator] = None,
    ) -> None:
        self.chunk_sec = chunk_sec
        self.lookahead_sec = lookahead_sec
        self._translator = translator or SpanishTranslator(target="es")

        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._worker: Optional[threading.Thread] = None

        self._model = None
        self._loaded_model_size: Optional[str] = None

        self._running = False
        self._paused = False
        self._media_path: str = ""
        self._source_lang: str = "auto"
        self._model_size: str = "small"
        self._save_srt: bool = True
        self._detected_lang: str = "auto"

        self._anchor_media_sec: float = 0.0
        self._anchor_wall_sec: float = time.monotonic()
        self._time_offset_sec: float = 0.0
        self._processed_until_sec: float = 0.0

        self._cues: List[SubtitleSegment] = []
        self._status_message: str = "Esperando VLC..."

    def current_playback_sec(self) -> float:
        with self._lock:
            base = self._anchor_media_sec
            if self._running and not self._paused:
                base += max(0.0, time.monotonic() - self._anchor_wall_sec)
            return max(0.0, base + self._time_offset_sec)

    def nudge_time(self, delta_sec: float) -> None:
        with self._lock:
            self._time_offset_sec += float(delta_sec)

    def start_session(
        self,
        uri: str,
        time_sec: float = 0.0,
        language: str = "auto",
        model_size: str = "small",
        paused: bool = False,
        save_srt: bool = True,
    ) -> None:
        self.stop_session()

        local_path = uri_to_local_path(uri)
        with self._lock:
            self._stop_event.clear()
            self._media_path = local_path
            self._source_lang = (language or "auto").strip().lower()
            self._model_size = (model_size or "small").strip()
            self._save_srt = bool(save_srt)
            self._detected_lang = self._source_lang
            self._anchor_media_sec = max(0.0, float(time_sec))
            self._anchor_wall_sec = time.monotonic()
            self._time_offset_sec = 0.0
            self._processed_until_sec = max(0.0, float(time_sec))
            self._paused = bool(paused)
            self._running = True
            self._cues = []
            self._translator.reset_stats()
            self._status_message = f"Cargando Whisper ({self._model_size})..."

        self._worker = threading.Thread(target=self._run_loop, name="vlc-realtime", daemon=True)
        self._worker.start()

    def sync(self, time_sec: float, paused: bool) -> None:
        with self._lock:
            new_time = max(0.0, float(time_sec))
            # Si el usuario saltó lejos de lo ya procesado, re-posicionar cursor
            if abs(new_time - self._processed_until_sec) > self.lookahead_sec:
                self._processed_until_sec = new_time
            elif new_time < self._processed_until_sec - self.lookahead_sec:
                self._processed_until_sec = new_time
            self._anchor_media_sec = new_time
            self._anchor_wall_sec = time.monotonic()
            self._paused = bool(paused)

    def stop_session(self) -> None:
        self._stop_event.set()
        worker = self._worker
        if worker and worker.is_alive():
            worker.join(timeout=2.0)
        with self._lock:
            self._worker = None
            self._running = False
            self._paused = False
            self._status_message = "Detenido."

    def get_status(self) -> RealtimeStatus:
        now = self.current_playback_sec()
        with self._lock:
            active_es = ""
            active_orig = ""
            for cue in reversed(self._cues):
                if cue.start <= now <= cue.end:
                    active_es = cue.text_es
                    active_orig = cue.text_original
                    break
            return RealtimeStatus(
                running=self._running,
                paused=self._paused,
                playback_time_sec=now,
                detected_language=self._detected_lang,
                model_size=self._model_size,
                current_subtitle_es=active_es,
                current_subtitle_original=active_orig,
                status_message=self._status_message,
                cues_count=len(self._cues),
                media_name=Path(self._media_path).name if self._media_path else "",
            )

    def _ensure_model(self, model_size: str) -> None:
        if self._model is not None and self._loaded_model_size == model_size:
            return
        from faster_whisper import WhisperModel

        dev, comp = resolve_device_and_compute("auto", "auto")
        self._model = WhisperModel(model_size, device=dev, compute_type=comp)
        self._loaded_model_size = model_size

    @staticmethod
    def _read_audio_chunk(media_path: str, start_sec: float, duration_sec: float) -> np.ndarray:
        import av

        chunks: list[np.ndarray] = []
        end_sec = start_sec + duration_sec

        with av.open(media_path) as container:
            if not container.streams.audio:
                return np.zeros(0, dtype=np.float32)
            stream = container.streams.audio[0]
            tb = float(stream.time_base) if stream.time_base is not None else 1.0

            if start_sec > 0.2:
                try:
                    container.seek(int(start_sec / tb), stream=stream, any_frame=False, backward=True)
                except Exception:
                    pass

            resampler = av.audio.resampler.AudioResampler(
                format="fltp",
                layout="mono",
                rate=TARGET_SAMPLE_RATE,
            )

            for frame in container.decode(stream):
                pts_sec = float(frame.pts * stream.time_base) if frame.pts is not None else start_sec
                if pts_sec + 0.5 < start_sec:
                    continue
                if pts_sec > end_sec + 0.2:
                    break
                for resampled in resampler.resample(frame):
                    arr = resampled.to_ndarray()
                    if arr.ndim == 2:
                        arr = arr[0]
                    chunks.append(np.ascontiguousarray(arr, dtype=np.float32))

        if not chunks:
            return np.zeros(0, dtype=np.float32)
        return np.concatenate(chunks)

    def _run_loop(self) -> None:
        with self._lock:
            media_path = self._media_path
            model_size = self._model_size
            source_lang = self._source_lang
            save_srt = self._save_srt

        try:
            self._ensure_model(model_size)
        except Exception as exc:
            with self._lock:
                self._status_message = f"Error cargando Whisper: {exc}"
                self._running = False
            return

        with self._lock:
            self._status_message = f"En vivo ({model_size}) — Escuchando audio..."

        lang_arg: Optional[str] = None
        if source_lang != "auto" and source_lang in SUPPORTED_LANGUAGES:
            lang_arg = source_lang

        next_idx = 1
        while not self._stop_event.is_set():
            now = self.current_playback_sec()
            with self._lock:
                cursor = self._processed_until_sec
                paused = self._paused

            if paused and cursor > now + self.chunk_sec:
                time.sleep(0.25)
                continue

            if cursor > now + self.lookahead_sec:
                time.sleep(0.25)
                continue

            try:
                audio = self._read_audio_chunk(media_path, cursor, self.chunk_sec)
            except Exception as exc:
                logger.warning("Error leyendo audio VLC: %s", exc)
                with self._lock:
                    self._status_message = f"Error leyendo audio: {exc}"
                time.sleep(1.0)
                continue

            if len(audio) < TARGET_SAMPLE_RATE // 4:
                time.sleep(0.5)
                continue

            try:
                segments_iter, info = self._model.transcribe(
                    audio,
                    language=lang_arg,
                    task="transcribe",
                    beam_size=1,
                    best_of=1,
                    vad_filter=True,
                    vad_parameters={
                        "min_silence_duration_ms": 350,
                        "speech_pad_ms": 200,
                    },
                    condition_on_previous_text=False,
                )
                detected = (getattr(info, "language", None) or lang_arg or "auto").lower()
                new_cues: List[SubtitleSegment] = []

                for seg in segments_iter:
                    if self._stop_event.is_set():
                        return
                    orig = (seg.text or "").strip()
                    if not orig:
                        continue
                    es_text = (
                        self._translator.translate(orig, source_lang=detected)
                        if detected != "es"
                        else orig
                    )
                    new_cues.append(
                        SubtitleSegment(
                            index=next_idx,
                            start=cursor + float(seg.start),
                            end=cursor + max(float(seg.end), float(seg.start) + 1.0),
                            text_es=es_text,
                            text_original=orig,
                            language=detected,
                        )
                    )
                    next_idx += 1

                with self._lock:
                    self._detected_lang = detected
                    if new_cues:
                        self._cues.extend(new_cues)
                        self._cues.sort(key=lambda c: c.start)
                    self._processed_until_sec = cursor + self.chunk_sec
                    lang_label = SUPPORTED_LANGUAGES.get(detected, detected)
                    if self._translator.failed_count > 0:
                        self._status_message = f"En vivo ({lang_label}) — aviso traducción"
                    else:
                        self._status_message = f"En vivo ({lang_label} → ES) • {len(self._cues)} líneas"
                    cues_snapshot = list(self._cues)

                if save_srt and cues_snapshot and media_path.startswith("/") or (len(media_path) > 2 and media_path[1] == ":"):
                    try:
                        p = Path(media_path)
                        if p.exists():
                            export_srt(cues_snapshot, default_srt_path(p))
                    except Exception:
                        pass
            except Exception as exc:
                logger.warning("Error transcribiendo bloque VLC: %s", exc)
                with self._lock:
                    self._status_message = f"Error en vivo: {exc}"
                time.sleep(0.5)
