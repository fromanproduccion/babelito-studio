"""Motor de transcripción local (Whisper optimizado) y traducción en lotes al español."""

from __future__ import annotations

import logging
import os
import time
from typing import Callable, List, Optional, Tuple

from babelito_studio.core.exporters import default_srt_path, export_srt
from babelito_studio.core.media import TARGET_SAMPLE_RATE, extract_audio_pcm16k
from babelito_studio.core.models import (
    JobResult,
    SubtitleSegment,
    SUPPORTED_LANGUAGES,
    TranscriptionOptions,
)
from babelito_studio.core.translator import SpanishTranslator

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[float, str], None]
SegmentCallback = Callable[[SubtitleSegment], None]
CancelCheck = Callable[[], bool]

_TRANSLATE_MICRO_BATCH = 16


def resolve_device_and_compute(device: str = "auto", compute_type: str = "auto") -> Tuple[str, str]:
    resolved_device = device
    resolved_compute = compute_type

    if resolved_device == "auto":
        try:
            import ctranslate2

            resolved_device = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
        except Exception:
            resolved_device = "cpu"

    if resolved_compute == "auto":
        resolved_compute = "float16" if resolved_device == "cuda" else "int8"

    return resolved_device, resolved_compute


class TranscriptionEngine:
    """Orquesta extracción de audio, Whisper rápido (multi-hilo / BatchedInferencePipeline) y traducción en lotes."""

    def __init__(self, translator: Optional[SpanishTranslator] = None) -> None:
        self._model = None
        self._batched_pipeline = None
        self._device: str = "cpu"
        self._loaded_model_size: Optional[str] = None
        self._translator = translator or SpanishTranslator(target="es")

    @property
    def translator(self) -> SpanishTranslator:
        return self._translator

    def _ensure_model(
        self,
        model_size: str,
        device: str = "auto",
        compute_type: str = "auto",
        on_progress: Optional[ProgressCallback] = None,
    ) -> None:
        if self._model is not None and self._loaded_model_size == model_size:
            return

        if on_progress:
            on_progress(5.0, f"Cargando modelo Whisper '{model_size}' (optimizado multi-hilo)...")

        from faster_whisper import WhisperModel

        dev, comp = resolve_device_and_compute(device, compute_type)
        cpu_threads = max(1, os.cpu_count() or 4)
        logger.info(
            "Cargando faster-whisper model=%s device=%s compute=%s cpu_threads=%d",
            model_size,
            dev,
            comp,
            cpu_threads,
        )
        self._model = WhisperModel(
            model_size,
            device=dev,
            compute_type=comp,
            cpu_threads=cpu_threads if dev == "cpu" else 0,
            num_workers=1,
        )
        self._device = dev
        self._loaded_model_size = model_size
        self._batched_pipeline = None

        # BatchedInferencePipeline acelera mucho en GPU CUDA; en CPU puede ser más lento y usar más RAM
        if dev == "cuda":
            try:
                from faster_whisper import BatchedInferencePipeline

                self._batched_pipeline = BatchedInferencePipeline(model=self._model)
                logger.info("BatchedInferencePipeline habilitado en CUDA.")
            except Exception as exc:
                logger.debug("BatchedInferencePipeline no disponible: %s", exc)
                self._batched_pipeline = None

    def _run_whisper(self, audio, lang_arg: Optional[str]):
        vad_params = {
            "min_silence_duration_ms": 400,
            "speech_pad_ms": 200,
        }
        if self._batched_pipeline is not None:
            try:
                batch_size = 16 if self._device == "cuda" else 8
                return self._batched_pipeline.transcribe(
                    audio,
                    language=lang_arg,
                    task="transcribe",
                    beam_size=1,
                    best_of=1,
                    batch_size=batch_size,
                    vad_filter=True,
                    vad_parameters=vad_params,
                )
            except Exception as exc:
                logger.warning("Fallo BatchedInferencePipeline (%s); usando modo estándar.", exc)

        return self._model.transcribe(
            audio,
            language=lang_arg,
            task="transcribe",
            beam_size=1,
            best_of=1,
            vad_filter=True,
            vad_parameters=vad_params,
            condition_on_previous_text=True,
        )

    def run_job(
        self,
        options: TranscriptionOptions,
        on_progress: Optional[ProgressCallback] = None,
        on_segment: Optional[SegmentCallback] = None,
        is_cancelled: Optional[CancelCheck] = None,
    ) -> JobResult:
        t0 = time.monotonic()

        def check_cancel() -> bool:
            return bool(is_cancelled and is_cancelled())

        def emit_progress(pct: float, message: str) -> None:
            if on_progress:
                on_progress(max(0.0, min(100.0, pct)), message)

        self._translator.reset_stats()
        emit_progress(2.0, "Preparando audio del video...")
        audio = extract_audio_pcm16k(options.media_path, on_cancel=check_cancel)
        total_duration = len(audio) / float(TARGET_SAMPLE_RATE) if len(audio) else 0.0

        if check_cancel():
            raise RuntimeError("Operación cancelada por el usuario.")

        if total_duration <= 0.0:
            emit_progress(100.0, "El archivo no contiene audio audible.")
            return JobResult(media_path=options.media_path, detected_language="auto", segments=[])

        self._ensure_model(
            model_size=options.model_size,
            device=options.device,
            compute_type=options.compute_type,
            on_progress=on_progress,
        )

        if check_cancel():
            raise RuntimeError("Operación cancelada por el usuario.")

        lang_arg: Optional[str] = None
        if options.source_language and options.source_language != "auto":
            if options.source_language in SUPPORTED_LANGUAGES:
                lang_arg = options.source_language

        emit_progress(10.0, "Transcribiendo audio a alta velocidad con Whisper...")
        segments_iter, info = self._run_whisper(audio, lang_arg)
        detected_lang = (getattr(info, "language", None) or lang_arg or "auto").lower()
        need_translate = bool(options.translate_to_spanish and detected_lang != "es")

        results: List[SubtitleSegment] = []
        pending_raw: List[tuple[int, float, float, str]] = []
        idx = 1

        def flush_pending() -> None:
            if not pending_raw:
                return
            originals = [item[3] for item in pending_raw]
            if need_translate:
                translated_list = self._translator.translate_batch(
                    originals,
                    source_lang=detected_lang,
                    is_cancelled=check_cancel,
                )
            else:
                translated_list = originals

            for (seg_idx, start_s, end_s, orig_s), es_s in zip(pending_raw, translated_list):
                seg = SubtitleSegment(
                    index=seg_idx,
                    start=start_s,
                    end=end_s,
                    text_es=es_s,
                    text_original=orig_s,
                    language=detected_lang,
                )
                results.append(seg)
                if on_segment:
                    on_segment(seg)
            pending_raw.clear()

        for raw_seg in segments_iter:
            if check_cancel():
                raise RuntimeError("Operación cancelada por el usuario.")

            orig_text = (raw_seg.text or "").strip()
            if not orig_text:
                continue

            pending_raw.append((idx, float(raw_seg.start), float(raw_seg.end), orig_text))
            idx += 1

            # Traducir en micro-lotes para combinar streaming en vivo con velocidad máxima
            if not need_translate or len(pending_raw) >= _TRANSLATE_MICRO_BATCH:
                flush_pending()

            pct = 10.0 + (min(float(raw_seg.end), total_duration) / total_duration) * 86.0
            lang_label = SUPPORTED_LANGUAGES.get(detected_lang, detected_lang)
            action = "Transcribiendo y traduciendo" if need_translate else "Transcribiendo"
            emit_progress(pct, f"{action} ({lang_label}) — {len(results) + len(pending_raw)} líneas")

        flush_pending()

        saved_path = None
        if options.save_srt_alongside and results:
            target = default_srt_path(options.media_path)
            saved_path = export_srt(results, target, bilingual=options.bilingual_export)

        elapsed = time.monotonic() - t0
        if need_translate and self._translator.failed_count > 0:
            emit_progress(
                100.0,
                f"Aviso: {self._translator.failed_count} línea(s) no se pudieron traducir "
                f"({self._translator.last_error or 'sin conexión'}).",
            )
        else:
            emit_progress(100.0, f"Listo en {elapsed:.1f}s — {len(results)} subtítulos generados.")
        return JobResult(
            media_path=options.media_path,
            detected_language=detected_lang,
            segments=results,
            saved_srt_path=saved_path,
            failed_translations=self._translator.failed_count,
            translation_error=self._translator.last_error or "",
        )
