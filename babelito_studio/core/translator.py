"""Traductor gratuito al español con múltiples backends, SSL certifi y caché LRU."""

from __future__ import annotations

import json
import logging
import ssl
import time
import urllib.parse
import urllib.request
from collections import OrderedDict
from typing import Callable, Optional

from babelito_studio.core.models import TRANSLATOR_LANG_MAP

logger = logging.getLogger(__name__)


def build_ssl_context() -> ssl.SSLContext:
    """Crea un contexto SSL confiable usando certifi (evita errores en macOS PyInstaller)."""
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


class SpanishTranslator:
    """Traduce texto al español sin API keys usando múltiples servicios gratuitos.

    Orden de prioridad:
      1. Google Translate GTX JSON API (rápido, sin scraping HTML)
      2. MyMemory Free Translation API (respaldo confiable)
      3. deep-translator GoogleTranslator (respaldo terciario)
    """

    def __init__(
        self,
        target: str = "es",
        cache_size: int = 4096,
        max_retries: int = 2,
        backend_fn: Optional[Callable[[str, str, str], str]] = None,
    ) -> None:
        self.target = target
        self.cache_size = cache_size
        self.max_retries = max_retries
        self._cache: OrderedDict[tuple[str, str], str] = OrderedDict()
        self._ssl_ctx = build_ssl_context()
        self._backend_fn = backend_fn or self._multi_translate
        self.last_error: Optional[str] = None
        self.failed_count: int = 0
        self.success_count: int = 0

    def reset_stats(self) -> None:
        self.last_error = None
        self.failed_count = 0
        self.success_count = 0

    def _normalize_source(self, source_lang: Optional[str]) -> str:
        if not source_lang:
            return "auto"
        cleaned = source_lang.strip().lower()
        return TRANSLATOR_LANG_MAP.get(cleaned, cleaned or "auto")

    def _google_gtx_translate(self, text: str, source: str, target: str) -> str:
        url = (
            "https://translate.googleapis.com/translate_a/single?"
            + urllib.parse.urlencode(
                {"client": "gtx", "sl": source, "tl": target, "dt": "t", "q": text}
            )
        )
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
                )
            },
        )
        with urllib.request.urlopen(req, timeout=8.0, context=self._ssl_ctx) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        parts = [seg[0] for seg in (data[0] or []) if seg and seg[0]]
        translated = "".join(parts).strip()
        if not translated:
            raise RuntimeError("Respuesta vacía de Google GTX")
        return translated

    def _mymemory_translate(self, text: str, source: str, target: str) -> str:
        src = "en" if source == "auto" else source
        url = (
            "https://api.mymemory.translated.net/get?"
            + urllib.parse.urlencode({"q": text, "langpair": f"{src}|{target}"})
        )
        req = urllib.request.Request(url, headers={"User-Agent": "BabelitoStudio/1.1"})
        with urllib.request.urlopen(req, timeout=8.0, context=self._ssl_ctx) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        if int(payload.get("responseStatus", 0)) != 200:
            raise RuntimeError(f"MyMemory HTTP {payload.get('responseStatus')}")
        translated = (payload.get("responseData", {}).get("translatedText") or "").strip()
        if not translated or translated.upper().startswith("MYMEMORY WARNING"):
            raise RuntimeError("Respuesta vacía o límite alcanzado en MyMemory")
        return translated

    @staticmethod
    def _deep_google_translate(text: str, source: str, target: str) -> str:
        from deep_translator import GoogleTranslator

        translated = GoogleTranslator(source=source, target=target).translate(text)
        result = (translated or "").strip()
        if not result:
            raise RuntimeError("Respuesta vacía de deep-translator")
        return result

    def _multi_translate(self, text: str, source: str, target: str) -> str:
        errors: list[str] = []
        for fn in (
            self._google_gtx_translate,
            self._mymemory_translate,
            self._deep_google_translate,
        ):
            try:
                out = fn(text, source, target)
                if out:
                    return out
            except Exception as exc:
                errors.append(f"{fn.__name__}: {exc}")
        raise RuntimeError(" | ".join(errors))

    def translate(self, text: str, source_lang: Optional[str] = "auto") -> str:
        cleaned = (text or "").strip()
        if not cleaned:
            return ""

        src = self._normalize_source(source_lang)
        if src == self.target:
            return cleaned

        cache_key = (src, cleaned)
        if cache_key in self._cache:
            self._cache.move_to_end(cache_key)
            return self._cache[cache_key]

        last_err: Optional[Exception] = None
        for attempt in range(self.max_retries + 1):
            try:
                result = (self._backend_fn(cleaned, src, self.target) or "").strip()
                if not result:
                    raise RuntimeError("Traducción vacía")
                self._store_cache(cache_key, result)
                self.success_count += 1
                self.last_error = None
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
                    time.sleep(0.35 * (attempt + 1))

        self.failed_count += 1
        self.last_error = str(last_err) if last_err else "Error desconocido de traducción"
        logger.warning("No se pudo traducir segmento (%s -> %s): %s", src, self.target, self.last_error)
        return cleaned

    def _store_cache(self, key: tuple[str, str], value: str) -> None:
        self._cache[key] = value
        self._cache.move_to_end(key)
        while len(self._cache) > self.cache_size:
            self._cache.popitem(last=False)
