"""Detección, extracción y traducción de subtítulos integrados en archivos de video (via PyAV)."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional

from babelito_studio.core.exporters import default_srt_path, export_srt
from babelito_studio.core.models import JobResult, SubtitleSegment, TranscriptionOptions
from babelito_studio.core.translator import SpanishTranslator

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[float, str], None]
SegmentCallback = Callable[[SubtitleSegment], None]
CancelCheck = Callable[[], bool]

# Codecs de subtítulos basados en texto (extraíbles sin OCR)
TEXT_SUBTITLE_CODECS = {
    "subrip",
    "srt",
    "ass",
    "ssa",
    "mov_text",
    "webvtt",
    "text",
    "tx3g",
    "jacosub",
    "microdvd",
    "mpl2",
    "pjs",
    "realtext",
    "sami",
    "stl",
    "subviewer",
    "subviewer1",
    "vplayer",
}

# Mapeo ISO-639-2/B/T de metadatos de video -> código corto
ISO_LANG_MAP = {
    "eng": "en",
    "en": "en",
    "spa": "es",
    "es": "es",
    "por": "pt",
    "pt": "pt",
    "fra": "fr",
    "fre": "fr",
    "fr": "fr",
    "deu": "de",
    "ger": "de",
    "de": "de",
    "ita": "it",
    "it": "it",
    "jpn": "ja",
    "ja": "ja",
    "zho": "zh",
    "chi": "zh",
    "zh": "zh",
    "kor": "ko",
    "ko": "ko",
    "rus": "ru",
    "ru": "ru",
    "ara": "ar",
    "ar": "ar",
    "nld": "nl",
    "dut": "nl",
    "nl": "nl",
    "pol": "pl",
    "pl": "pl",
    "tur": "tr",
    "tr": "tr",
    "und": "auto",
}

LANG_DISPLAY_NAMES = {
    "en": "Inglés",
    "es": "Español",
    "pt": "Portugués",
    "fr": "Francés",
    "de": "Alemán",
    "it": "Italiano",
    "ja": "Japonés",
    "zh": "Chino",
    "ko": "Coreano",
    "ru": "Ruso",
    "ar": "Árabe",
    "nl": "Neerlandés",
    "pl": "Polaco",
    "tr": "Turco",
    "auto": "Desconocido",
}

_ASS_OVERRIDE_RE = re.compile(r"\{[^}]*\}")
_HTML_TAG_RE = re.compile(r"<[^>]+>")


@dataclass
class EmbeddedSubtitleTrack:
    """Describe una pista de subtítulos integrada dentro de un archivo de video."""

    stream_index: int
    sub_index: int
    codec: str
    language: str
    title: str
    is_text: bool

    @property
    def display_label(self) -> str:
        lang_name = LANG_DISPLAY_NAMES.get(self.language, self.language.upper() or "Desconocido")
        parts = [f"Pista {self.sub_index + 1}: {lang_name}"]
        if self.title:
            parts.append(f"({self.title})")
        elif self.codec:
            parts.append(f"[{self.codec}]")
        if not self.is_text:
            parts.append("— solo imagen")
        return " ".join(parts)


def normalize_track_language(raw_lang: Optional[str]) -> str:
    if not raw_lang:
        return "auto"
    cleaned = raw_lang.strip().lower().split("-")[0].split("_")[0]
    return ISO_LANG_MAP.get(cleaned, cleaned or "auto")


def clean_subtitle_text(raw: str) -> str:
    """Limpia etiquetas ASS/SSA, HTML y saltos escapados de una línea de subtítulo."""
    if not raw:
        return ""
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\\N", "\n").replace("\\n", "\n").replace("\\h", " ")
    text = _ASS_OVERRIDE_RE.sub("", text)
    text = _HTML_TAG_RE.sub("", text)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    return "\n".join(line for line in lines if line).strip()


def _extract_ass_dialogue_text(ass_line: str) -> str:
    """Extrae el campo de texto de una línea ASS/SSA (`Dialogue: ...`)."""
    raw = ass_line.strip()
    if raw.lower().startswith("dialogue:"):
        raw = raw[len("dialogue:") :].strip()
        # Formato estándar ASS: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text (9 comas)
        parts10 = raw.split(",", 9)
        if len(parts10) == 10:
            return parts10[9]
        return raw
    # Formato interno de PyAV: ReadOrder,Layer,Style,Name,MarginL,MarginR,MarginV,Effect,Text (8 comas)
    parts9 = raw.split(",", 8)
    if len(parts9) == 9 and re.match(r"^\d+$", parts9[0].strip()):
        return parts9[8]
    return raw


def probe_embedded_subtitles(path: Path) -> List[EmbeddedSubtitleTrack]:
    """Lista todas las pistas de subtítulos integradas en un video."""
    import av

    path = Path(path)
    tracks: List[EmbeddedSubtitleTrack] = []
    try:
        with av.open(str(path)) as container:
            for sub_idx, stream in enumerate(container.streams.subtitles):
                codec_name = (getattr(stream.codec_context, "name", "") or "").lower()
                meta = getattr(stream, "metadata", None) or {}
                raw_lang = meta.get("language") or meta.get("lang") or ""
                title = (meta.get("title") or meta.get("handler_name") or "").strip()
                is_text = codec_name in TEXT_SUBTITLE_CODECS
                tracks.append(
                    EmbeddedSubtitleTrack(
                        stream_index=stream.index,
                        sub_index=sub_idx,
                        codec=codec_name,
                        language=normalize_track_language(raw_lang),
                        title=title,
                        is_text=is_text,
                    )
                )
    except Exception as exc:
        logger.debug("No se pudieron leer pistas de subtítulos de %s: %s", path, exc)
    return tracks


def extract_embedded_subtitles(
    path: Path,
    stream_index: int,
    language_hint: str = "auto",
) -> List[SubtitleSegment]:
    """Extrae los subtítulos de texto de una pista integrada en el video."""
    import av

    path = Path(path)
    segments: List[SubtitleSegment] = []

    with av.open(str(path)) as container:
        target_stream = None
        for stream in container.streams.subtitles:
            if stream.index == stream_index:
                target_stream = stream
                break
        if target_stream is None:
            raise ValueError(f"No se encontró la pista de subtítulos #{stream_index} en {path.name}")

        codec_name = (getattr(target_stream.codec_context, "name", "") or "").lower()
        if codec_name and codec_name not in TEXT_SUBTITLE_CODECS:
            raise ValueError(
                f"La pista seleccionada usa formato de imagen ({codec_name}). "
                "Usá 'Generar subtítulos' con Whisper para transcribirla desde el audio."
            )

        time_base = float(target_stream.time_base) if target_stream.time_base is not None else 0.001
        idx = 1

        for packet in container.demux(target_stream):
            if packet.size == 0:
                continue
            try:
                sub_sets = packet.decode()
            except Exception as exc:
                logger.debug("Paquete de subtítulo omitido: %s", exc)
                continue

            base_start = float(packet.pts * time_base) if packet.pts is not None else 0.0
            pkt_dur = float(packet.duration * time_base) if packet.duration is not None else 0.0

            set_rel_start = float(getattr(sub_sets, "start_display_time", 0) or 0) / 1000.0
            set_rel_end = float(getattr(sub_sets, "end_display_time", 0) or 0) / 1000.0

            for sub_item in sub_sets:
                # Start/end display time en PyAV están en milisegundos relativos al paquete
                rel_start = float(getattr(sub_item, "start_display_time", 0) or 0) / 1000.0
                rel_end = float(getattr(sub_item, "end_display_time", 0) or 0) / 1000.0
                if rel_end <= rel_start and set_rel_end > set_rel_start:
                    rel_start, rel_end = set_rel_start, set_rel_end

                start_sec = max(0.0, base_start + rel_start)
                if rel_end > rel_start:
                    end_sec = base_start + rel_end
                elif pkt_dur > 0:
                    end_sec = start_sec + pkt_dur
                else:
                    end_sec = start_sec + 2.5

                # En PyAV 18+, packet.decode() suele devolver directamente AssSubtitle/TextSubtitle (no iterables)
                if (
                    hasattr(sub_item, "__iter__")
                    and not isinstance(sub_item, (bytes, bytearray, str))
                    and not hasattr(sub_item, "dialogue")
                    and not hasattr(sub_item, "ass")
                    and not hasattr(sub_item, "text")
                ):
                    rects = list(sub_item)
                else:
                    rects = [sub_item]

                texts: list[str] = []
                for rect in rects:
                    raw_text = ""
                    if hasattr(rect, "text") and rect.text:
                        raw_text = (
                            rect.text.decode("utf-8", errors="replace")
                            if isinstance(rect.text, (bytes, bytearray))
                            else str(rect.text)
                        )
                    elif hasattr(rect, "dialogue") and rect.dialogue:
                        raw_line = (
                            rect.dialogue.decode("utf-8", errors="replace")
                            if isinstance(rect.dialogue, (bytes, bytearray))
                            else str(rect.dialogue)
                        )
                        raw_text = _extract_ass_dialogue_text(raw_line)
                    elif hasattr(rect, "ass") and rect.ass:
                        raw_line = (
                            rect.ass.decode("utf-8", errors="replace")
                            if isinstance(rect.ass, (bytes, bytearray))
                            else str(rect.ass)
                        )
                        raw_text = _extract_ass_dialogue_text(raw_line)

                    cleaned = clean_subtitle_text(raw_text)
                    if cleaned:
                        texts.append(cleaned)

                combined = "\n".join(texts).strip()
                if not combined:
                    continue

                segments.append(
                    SubtitleSegment(
                        index=idx,
                        start=start_sec,
                        end=max(end_sec, start_sec + 0.2),
                        text_es=combined,
                        text_original=combined,
                        language=language_hint,
                    )
                )
                idx += 1

    segments.sort(key=lambda s: s.start)
    for i, seg in enumerate(segments, start=1):
        seg.index = i
    return segments


def translate_embedded_track(
    media_path: Path,
    track: EmbeddedSubtitleTrack,
    save_srt_alongside: bool = True,
    bilingual_export: bool = False,
    translator: Optional[SpanishTranslator] = None,
    on_progress: Optional[ProgressCallback] = None,
    on_segment: Optional[SegmentCallback] = None,
    is_cancelled: Optional[CancelCheck] = None,
) -> JobResult:
    """Extrae una pista de subtítulos integrada y traduce en lotes paralelos al español."""
    import time

    t0 = time.monotonic()
    trans = translator or SpanishTranslator(target="es")
    trans.reset_stats()

    def check_cancel() -> bool:
        return bool(is_cancelled and is_cancelled())

    def emit(pct: float, msg: str) -> None:
        if on_progress:
            on_progress(max(0.0, min(100.0, pct)), msg)

    emit(5.0, f"Extrayendo pista integrada ({track.display_label})...")
    raw_segments = extract_embedded_subtitles(
        media_path,
        stream_index=track.stream_index,
        language_hint=track.language,
    )

    if not raw_segments:
        emit(100.0, "La pista seleccionada no contiene líneas de texto.")
        return JobResult(media_path=media_path, detected_language=track.language, segments=[])

    if check_cancel():
        raise RuntimeError("Operación cancelada por el usuario.")

    total = len(raw_segments)
    originals = [seg.text_original for seg in raw_segments]

    if track.language != "es":
        emit(15.0, f"Traduciendo {total} líneas en lotes paralelos...")

        def _on_chunk(done: int, total_chunks: int) -> None:
            pct = 15.0 + (done / max(1, total_chunks)) * 78.0
            emit(pct, f"Traduciendo en lotes ({done}/{total_chunks}) — {total} líneas...")

        translated_texts = trans.translate_batch(
            originals,
            source_lang=track.language,
            on_chunk_done=_on_chunk,
            is_cancelled=check_cancel,
        )
    else:
        translated_texts = originals

    results: List[SubtitleSegment] = []
    for i, (seg, es_text) in enumerate(zip(raw_segments, translated_texts), start=1):
        translated_seg = SubtitleSegment(
            index=i,
            start=seg.start,
            end=seg.end,
            text_es=es_text,
            text_original=seg.text_original,
            language=track.language,
        )
        results.append(translated_seg)
        if on_segment:
            on_segment(translated_seg)

    saved_path = None
    if save_srt_alongside and results:
        saved_path = export_srt(results, default_srt_path(media_path), bilingual=bilingual_export)

    elapsed = time.monotonic() - t0
    if track.language != "es" and trans.failed_count > 0:
        emit(
            100.0,
            f"Aviso: {trans.failed_count} línea(s) no se pudieron traducir "
            f"({trans.last_error or 'sin conexión'}).",
        )
    else:
        emit(100.0, f"Listo en {elapsed:.1f}s — {len(results)} subtítulos traducidos al español.")

    return JobResult(
        media_path=media_path,
        detected_language=track.language,
        segments=results,
        saved_srt_path=saved_path,
        failed_translations=trans.failed_count,
        translation_error=trans.last_error or "",
    )
