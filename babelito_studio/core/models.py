"""Modelos de datos y catálogos de idiomas/modelos para Babelito Studio."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

SUPPORTED_MEDIA_EXTENSIONS = {
    ".mp4", ".mkv", ".mov", ".avi", ".webm", ".flv", ".wmv", ".m4v", ".ts", ".mpg", ".mpeg",
    ".mp3", ".wav", ".m4a", ".flac", ".ogg", ".aac", ".opus", ".wma",
}

SUPPORTED_LANGUAGES: Dict[str, str] = {
    "auto": "Detección automática",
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
}

TRANSLATOR_LANG_MAP: Dict[str, str] = {
    "auto": "auto",
    "en": "en",
    "es": "es",
    "pt": "pt",
    "fr": "fr",
    "de": "de",
    "it": "it",
    "ja": "ja",
    "zh": "zh-CN",
    "ko": "ko",
    "ru": "ru",
    "ar": "ar",
    "nl": "nl",
    "pl": "pl",
    "tr": "tr",
}

WHISPER_MODELS: Dict[str, str] = {
    "tiny": "Tiny — Ultra rápido (~75 MB)",
    "base": "Base — Ligero (~145 MB)",
    "small": "Small — Recomendado (~480 MB)",
    "medium": "Medium — Alta calidad (~1.5 GB)",
    "large-v3-turbo": "Large v3 Turbo — Máxima precisión (~1.6 GB)",
}


@dataclass
class SubtitleSegment:
    """Segmento individual de subtítulo editable."""

    index: int
    start: float
    end: float
    text_es: str
    text_original: str = ""
    language: str = "auto"

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)


@dataclass
class TranscriptionOptions:
    """Opciones configurables desde la interfaz estilo MacWhisper."""

    media_path: Path
    model_size: str = "small"
    source_language: str = "auto"
    translate_to_spanish: bool = True
    save_srt_alongside: bool = True
    bilingual_export: bool = False
    device: str = "auto"
    compute_type: str = "auto"


@dataclass
class MediaInfo:
    """Metadatos básicos de un archivo de video o audio."""

    path: Path
    duration_sec: float
    has_audio: bool
    file_size_bytes: int


@dataclass
class JobResult:
    """Resultado final de un trabajo de subtitulado."""

    media_path: Path
    detected_language: str
    segments: List[SubtitleSegment] = field(default_factory=list)
    saved_srt_path: Optional[Path] = None
    failed_translations: int = 0
    translation_error: str = ""
