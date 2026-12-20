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


def test_translate_batch_deduplicates_and_preserves_multiline():
    calls = []

    def fake_batch_backend(text, src, tgt):
        calls.append(text)
        return (
            text.replace("Hello", "Hola")
            .replace("Line one", "Línea uno")
            .replace("Line two", "Línea dos")
            .replace("Goodbye", "Adiós")
        )

    t = SpanishTranslator(backend_fn=fake_batch_backend)
    inputs = ["Hello", "Line one\nLine two", "Hello", "Goodbye"]
    out = t.translate_batch(inputs, source_lang="en")

    assert out == ["Hola", "Línea uno\nLínea dos", "Hola", "Adiós"]
    # Todo el lote debe resolverse en UNA sola petición HTTP
    assert len(calls) == 1


def test_translate_batch_falls_back_on_count_mismatch():
    calls = []

    def flaky_backend(text, src, tgt):
        calls.append(text)
        if "7719" in text:
            # Simula un backend que rompe el separador
            return "respuesta única rota"
        return {"One": "Uno", "Two": "Dos"}[text]

    t = SpanishTranslator(backend_fn=flaky_backend)
    out = t.translate_batch(["One", "Two"], source_lang="en")
    assert out == ["Uno", "Dos"]
    assert len(calls) == 3  # 1 lote fallido + 2 individuales paralelos
