"""Motor de transcripción local (Whisper) y traducción automática al español."""

from __future__ import annotations

import logging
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
    """Orquesta la extracción de audio, Whisper local y traducción al español."""

    def __init__(self, translator: Optional[SpanishTranslator] = None) -> None:
        self._model = None
        self._loaded_model_size: Optional[str] = None
        self._translator = translator or SpanishTranslator(target="es")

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
            on_progress(5.0, f"Cargando modelo Whisper '{model_size}' (la primera vez se descarga)...")

        from faster_whisper import WhisperModel

        dev, comp = resolve_device_and_compute(device, compute_type)
        logger.info("Cargando faster-whisper model=%s device=%s compute=%s", model_size, dev, comp)
        self._model = WhisperModel(model_size, device=dev, compute_type=comp)
        self._loaded_model_size = model_size

    def run_job(
        self,
        options: TranscriptionOptions,
        on_progress: Optional[ProgressCallback] = None,
        on_segment: Optional[SegmentCallback] = None,
        is_cancelled: Optional[CancelCheck] = None,
    ) -> JobResult:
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

        emit_progress(10.0, "Transcribiendo audio localmente con Whisper...")
        segments_iter, info = self._model.transcribe(
            audio,
            language=lang_arg,
            task="transcribe",
            beam_size=5,
            vad_filter=True,
            vad_parameters={
                "min_silence_duration_ms": 400,
                "speech_pad_ms": 200,
            },
            condition_on_previous_text=True,
        )

        detected_lang = (getattr(info, "language", None) or lang_arg or "auto").lower()
        results: List[SubtitleSegment] = []
        idx = 1

        for raw_seg in segments_iter:
            if check_cancel():
                raise RuntimeError("Operación cancelada por el usuario.")

            orig_text = (raw_seg.text or "").strip()
            if not orig_text:
                continue

            if options.translate_to_spanish and detected_lang != "es":
                es_text = self._translator.translate(orig_text, source_lang=detected_lang)
            else:
                es_text = orig_text

            seg = SubtitleSegment(
                index=idx,
                start=float(raw_seg.start),
                end=float(raw_seg.end),
                text_es=es_text,
                text_original=orig_text,
                language=detected_lang,
            )
            results.append(seg)
            idx += 1

            if on_segment:
                on_segment(seg)

            pct = 10.0 + (min(float(raw_seg.end), total_duration) / total_duration) * 86.0
            lang_label = SUPPORTED_LANGUAGES.get(detected_lang, detected_lang)
            action = "Traduciendo al español" if (options.translate_to_spanish and detected_lang != "es") else "Transcribiendo"
            emit_progress(pct, f"{action} ({lang_label}) — {len(results)} líneas")

        saved_path = None
        if options.save_srt_alongside and results:
            target = default_srt_path(options.media_path)
            saved_path = export_srt(results, target, bilingual=options.bilingual_export)

        if options.translate_to_spanish and detected_lang != "es" and self._translator.failed_count > 0:
            emit_progress(
                100.0,
                f"Aviso: {self._translator.failed_count} línea(s) no se pudieron traducir "
                f"({self._translator.last_error or 'sin conexión'}).",
            )
        else:
            emit_progress(100.0, f"Listo — {len(results)} subtítulos generados en español.")
        return JobResult(
            media_path=options.media_path,
            detected_language=detected_lang,
            segments=results,
            saved_srt_path=saved_path,
        )
