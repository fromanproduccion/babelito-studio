"""Traductor rápido al español con lotes POST, separador seguro por línea y caché LRU."""

from __future__ import annotations

import json
import logging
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


def build_ssl_context() -> ssl.SSLContext:
    """Crea un contexto SSL confiable usando certifi (evita errores en macOS PyInstaller)."""
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


class SpanishTranslator:
    """Traduce texto al español sin API keys usando lotes POST limpios y respaldo automático.

    Orden de prioridad:
      1. Google Translate GTX JSON API (POST sin límite de URL, preserva saltos de línea \\n)
      2. MyMemory Free Translation API (respaldo confiable)
      3. deep-translator GoogleTranslator (respaldo terciario)
    """

    def __init__(
        self,
        target: str = "es",
        cache_size: int = 8192,
        max_retries: int = 1,
        max_workers: int = 3,
        batch_char_limit: int = 2200,
        batch_max_items: int = 35,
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
        # POST evita errores HTTP 414 / truncamiento en lotes grandes y conserva saltos \n
        url = (
            "https://translate.googleapis.com/translate_a/single?"
            + urllib.parse.urlencode({"client": "gtx", "sl": source, "tl": target, "dt": "t"})
        )
        body = urllib.parse.urlencode({"q": text}).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                "User-Agent": (
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
                ),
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
        if len(text) > 480:
            raise RuntimeError("Texto demasiado largo para MyMemory")
        url = (
            "https://api.mymemory.translated.net/get?"
            + urllib.parse.urlencode({"q": text, "langpair": f"{src}|{target}"})
        )
        req = urllib.request.Request(url, headers={"User-Agent": "BabelitoStudio/2.0.1"})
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
            self._deep_google_translate,
            self._mymemory_translate,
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
                    time.sleep(0.25)

        err_text = str(last_err) if last_err else "Error desconocido de traducción"
        with self._lock:
            self.failed_count += 1
            self.last_error = err_text
        logger.warning("No se pudo traducir segmento (%s -> %s): %s", src, self.target, err_text)
        return cleaned

    def _translate_chunk_batched(self, chunk: List[str], src: str) -> List[str]:
        """Traduce un lote de líneas usando saltos '\\n' planos (preservados fielmente por Google GTX).

        Si alguna vez el conteo de líneas no coincide, divide el lote a la mitad en lugar de
        saturar el servidor con decenas de peticiones individuales en paralelo.
        """
        if len(chunk) == 1:
            return [self.translate(chunk[0], source_lang=src)]

        # Aplanar saltos internos dentro de cada subtítulo a un espacio para que cada línea sea 1 cue exacto
        single_line_items = [" ".join(item.splitlines()).strip() for item in chunk]
        joined = "\n".join(single_line_items)

        try:
            raw_out = (self._backend_fn(joined, src, self.target) or "").strip()
            parts = [line.strip() for line in raw_out.splitlines()]
            if len(parts) == len(chunk) and all(parts):
                results: List[str] = []
                for orig, es_line in zip(chunk, parts):
                    final = es_line or orig
                    self._store_cache((src, orig), final)
                    results.append(final)
                with self._lock:
                    self.success_count += len(results)
                    self.last_error = None
                return results
            logger.debug(
                "Lote con conteo distinto (%d != %d); dividiendo el lote.",
                len(parts),
                len(chunk),
            )
        except Exception as exc:
            logger.debug("Fallo en lote de traducción (%s); dividiendo.", exc)

        # División binaria: mucho más rápida y evita disparar HTTP 429
        mid = len(chunk) // 2
        left = self._translate_chunk_batched(chunk[:mid], src)
        right = self._translate_chunk_batched(chunk[mid:], src)
        return left + right

    def translate_batch(
        self,
        texts: Sequence[str],
        source_lang: Optional[str] = "auto",
        on_chunk_done: Optional[Callable[[int, int], None]] = None,
        is_cancelled: Optional[Callable[[], bool]] = None,
    ) -> List[str]:
        """Traduce muchas líneas rápido agrupándolas en lotes POST pequeños y deduplicando."""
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

        # 2. Empaquetar en lotes moderados para evitar límites HTTP 429
        if unique_missing:
            chunks: List[List[str]] = []
            current_chunk: List[str] = []
            current_len = 0

            for item in unique_missing:
                flat_len = len(item) + 1
                if current_chunk and (
                    current_len + flat_len > self.batch_char_limit
                    or len(current_chunk) >= self.batch_max_items
                ):
                    chunks.append(current_chunk)
                    current_chunk = []
                    current_len = 0
                current_chunk.append(item)
                current_len += flat_len
            if current_chunk:
                chunks.append(current_chunk)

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
