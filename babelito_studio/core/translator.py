"""Traductor gratuito al español con caché en memoria y reintentos."""

from __future__ import annotations

import logging
import time
from typing import Dict, Optional

from babelito_studio.core.models import TRANSLATOR_LANG_MAP

logger = logging.getLogger(__name__)


class SpanishTranslator:
    """Traduce texto de cualquier idioma soportado al español sin API keys."""

    def __init__(self, target: str = "es", max_retries: int = 2) -> None:
        self.target = target
        self.max_retries = max_retries
        self._cache: Dict[tuple[str, str], str] = {}

    def _normalize_source(self, source_lang: Optional[str]) -> str:
        if not source_lang:
            return "auto"
        cleaned = source_lang.strip().lower()
        return TRANSLATOR_LANG_MAP.get(cleaned, "auto")

    def translate(self, text: str, source_lang: Optional[str] = "auto") -> str:
        cleaned = (text or "").strip()
        if not cleaned:
            return ""

        src = self._normalize_source(source_lang)
        if src == "es":
            return cleaned

        cache_key = (src, cleaned)
        if cache_key in self._cache:
            return self._cache[cache_key]

        last_err: Optional[Exception] = None
        for attempt in range(self.max_retries + 1):
            try:
                from deep_translator import GoogleTranslator

                translated = GoogleTranslator(source=src, target=self.target).translate(cleaned)
                result = (translated or cleaned).strip()
                self._cache[cache_key] = result
                return result
            except Exception as exc:
                last_err = exc
                logger.warning(
                    "Reintento de traducción (%d/%d) fallido: %s",
                    attempt + 1,
                    self.max_retries + 1,
                    exc,
                )
                if attempt < self.max_retries:
                    time.sleep(0.5 * (attempt + 1))

        logger.warning("No se pudo traducir segmento, devolviendo original: %s", last_err)
        return cleaned
