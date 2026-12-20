"""Traductor rápido al español con lotes (batching), paralelismo HTTP, SSL certifi y caché LRU."""

from __future__ import annotations

import json
import logging
import re
import ssl
import threading
import time
import urllib.parse
import urllib.request
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, List, Optional, Sequence

from babelito_studio.core.models import TRANSLATOR_LANG_MAP

logger = logging.getLogger(__name__)

_BATCH_SEP = "\n[[[7719]]]\n"
_BATCH_SEP_RE = re.compile(r"\s*\[\[\[\s*7719\s*\]\]\]\s*")
_NEWLINE_TOKEN = " [[[7720]]] "
_NEWLINE_TOKEN_RE = re.compile(r"\s*\[\[\[\s*7720\s*\]\]\]\s*")


def build_ssl_context() -> ssl.SSLContext:
    """Crea un contexto SSL confiable usando certifi (evita errores en macOS PyInstaller)."""
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


class SpanishTranslator:
    """Traduce texto al español sin API keys usando lotes paralelos y múltiples backends.

    Orden de prioridad:
      1. Google Translate GTX JSON API (ultrarrápido, soporta lotes de ~3500 caracteres)
      2. MyMemory Free Translation API (respaldo confiable)
      3. deep-translator GoogleTranslator (respaldo terciario)
    """

    def __init__(
        self,
        target: str = "es",
        cache_size: int = 8192,
        max_retries: int = 2,
        max_workers: int = 4,
        batch_char_limit: int = 3200,
        batch_max_items: int = 40,
        backend_fn: Optional[Callable[[str, str, str], str]] = None,
    ) -> None:
        self.target = target
        self.cache_size = cache_size
        self.max_retries = max_retries
        self.max_workers = max(1, max_workers)
        self.batch_char_limit = max(200, batch_char_limit)
        self.batch_max_items = max(1, batch_max_items)
        self._lock = threading.Lock()
        self._cache: OrderedDict[tuple[str, str], str] = OrderedDict()
        self._ssl_ctx = build_ssl_context()
        self._backend_fn = backend_fn or self._multi_translate
        self.last_error: Optional[str] = None
        self.failed_count: int = 0
        self.success_count: int = 0

    def reset_stats(self) -> None:
        with self._lock:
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
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
                )
            },
        )
        with urllib.request.urlopen(req, timeout=10.0, context=self._ssl_ctx) as resp:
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
        req = urllib.request.Request(url, headers={"User-Agent": "BabelitoStudio/2.0"})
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

    def _get_cached(self, key: tuple[str, str]) -> Optional[str]:
        with self._lock:
            val = self._cache.get(key)
            if val is not None:
                self._cache.move_to_end(key)
            return val

    def _store_cache(self, key: tuple[str, str], value: str) -> None:
        with self._lock:
            self._cache[key] = value
            self._cache.move_to_end(key)
            while len(self._cache) > self.cache_size:
                self._cache.popitem(last=False)

    def translate(self, text: str, source_lang: Optional[str] = "auto") -> str:
        cleaned = (text or "").strip()
        if not cleaned:
            return ""

        src = self._normalize_source(source_lang)
        if src == self.target:
            return cleaned

        cache_key = (src, cleaned)
        cached = self._get_cached(cache_key)
        if cached is not None:
            return cached

        last_err: Optional[Exception] = None
        for attempt in range(self.max_retries + 1):
            try:
                result = (self._backend_fn(cleaned, src, self.target) or "").strip()
                if not result:
                    raise RuntimeError("Traducción vacía")
                self._store_cache(cache_key, result)
                with self._lock:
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
                    time.sleep(0.3 * (attempt + 1))

        err_text = str(last_err) if last_err else "Error desconocido de traducción"
        with self._lock:
            self.failed_count += 1
            self.last_error = err_text
        logger.warning("No se pudo traducir segmento (%s -> %s): %s", src, self.target, err_text)
        return cleaned

    def _translate_chunk_batched(self, chunk: List[str], src: str) -> List[str]:
        """Traduce un lote de líneas en una sola petición HTTP y cae a paralelo si difiere el conteo."""
        if len(chunk) == 1:
            return [self.translate(chunk[0], source_lang=src)]

        encoded_items = [item.replace("\n", _NEWLINE_TOKEN) for item in chunk]
        joined = _BATCH_SEP.join(encoded_items)

        try:
            raw_out = self._backend_fn(joined, src, self.target)
            parts = _BATCH_SEP_RE.split((raw_out or "").strip())
            if len(parts) == len(chunk):
                results: List[str] = []
                for orig, part in zip(chunk, parts):
                    restored = _NEWLINE_TOKEN_RE.sub("\n", part).strip()
                    final = restored or orig
                    self._store_cache((src, orig), final)
                    results.append(final)
                with self._lock:
                    self.success_count += len(results)
                    self.last_error = None
                return results
            logger.debug(
                "Lote con conteo distinto (%d != %d); cayendo a traducción paralela individual.",
                len(parts),
                len(chunk),
            )
        except Exception as exc:
            logger.debug("Fallo en lote de traducción (%s); cayendo a paralelo.", exc)

        # Fallback seguro: traduce en paralelo cada línea del lote preservando el orden exacto
        with ThreadPoolExecutor(max_workers=min(self.max_workers, len(chunk))) as pool:
            return list(pool.map(lambda s: self.translate(s, source_lang=src), chunk))

    def translate_batch(
        self,
        texts: Sequence[str],
        source_lang: Optional[str] = "auto",
        on_chunk_done: Optional[Callable[[int, int], None]] = None,
        is_cancelled: Optional[Callable[[], bool]] = None,
    ) -> List[str]:
        """Traduce muchas líneas hasta 20x-40x más rápido agrupándolas en lotes paralelos."""
        if not texts:
            return []

        src = self._normalize_source(source_lang)
        cleaned_list = [(t or "").strip() for t in texts]
        if src == self.target:
            return cleaned_list

        # 1. Resolver caché y deduplicar líneas repetidas
        results: List[str] = [""] * len(cleaned_list)
        unique_missing: List[str] = []
        seen_missing: set[str] = set()

        for i, item in enumerate(cleaned_list):
            if not item:
                continue
            cached = self._get_cached((src, item))
            if cached is not None:
                results[i] = cached
            elif item not in seen_missing:
                seen_missing.add(item)
                unique_missing.append(item)

        # 2. Empaquetar líneas únicas en lotes respetando el límite de caracteres y cantidad
        if unique_missing:
            chunks: List[List[str]] = []
            current_chunk: List[str] = []
            current_len = 0

            for item in unique_missing:
                item_len = len(item) + len(_BATCH_SEP)
                if current_chunk and (
                    current_len + item_len > self.batch_char_limit
                    or len(current_chunk) >= self.batch_max_items
                ):
                    chunks.append(current_chunk)
                    current_chunk = []
                    current_len = 0
                current_chunk.append(item)
                current_len += item_len
            if current_chunk:
                chunks.append(current_chunk)

            # 3. Ejecutar lotes en paralelo
            translated_map: dict[str, str] = {}
            completed = 0
            total_chunks = len(chunks)

            with ThreadPoolExecutor(max_workers=min(self.max_workers, total_chunks)) as pool:
                futures = [(chunk, pool.submit(self._translate_chunk_batched, chunk, src)) for chunk in chunks]
                for chunk, fut in futures:
                    if is_cancelled and is_cancelled():
                        raise RuntimeError("Operación cancelada por el usuario.")
                    out_items = fut.result()
                    for orig, es in zip(chunk, out_items):
                        translated_map[orig] = es
                    completed += 1
                    if on_chunk_done:
                        on_chunk_done(completed, total_chunks)

            for i, item in enumerate(cleaned_list):
                if item and not results[i]:
                    results[i] = translated_map.get(item, item)

        return results
