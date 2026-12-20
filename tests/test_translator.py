from babelito_studio.core.translator import SpanishTranslator


def test_translator_skips_spanish_and_empty():
    t = SpanishTranslator()
    assert t.translate("", source_lang="en") == ""
    assert t.translate("Hola amigos", source_lang="es") == "Hola amigos"


def test_translator_normalizes_sources():
    t = SpanishTranslator()
    assert t._normalize_source("zh") == "zh-CN"
    assert t._normalize_source("EN") == "en"
    assert t._normalize_source("unknown") == "unknown"


def test_translator_uses_backend_and_caches():
    calls = []

    def fake_backend(text, src, tgt):
        calls.append((text, src, tgt))
        return "Hola mundo"

    t = SpanishTranslator(backend_fn=fake_backend)
    assert t.translate("Hello world", source_lang="en") == "Hola mundo"
    assert t.translate("Hello world", source_lang="en") == "Hola mundo"
    assert len(calls) == 1
    assert t.success_count == 1
    assert t.failed_count == 0


def test_translator_records_failure_and_falls_back():
    def failing_backend(text, src, tgt):
        raise RuntimeError("network down")

    t = SpanishTranslator(max_retries=0, backend_fn=failing_backend)
    assert t.translate("Hello world", source_lang="en") == "Hello world"
    assert t.failed_count == 1
    assert "network down" in (t.last_error or "")
