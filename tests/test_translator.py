from babelito_studio.core.translator import SpanishTranslator


def test_translator_skips_spanish_and_empty():
    t = SpanishTranslator()
    assert t.translate("", source_lang="en") == ""
    assert t.translate("Hola amigos", source_lang="es") == "Hola amigos"


def test_translator_normalizes_sources():
    t = SpanishTranslator()
    assert t._normalize_source("zh") == "zh-CN"
    assert t._normalize_source("EN") == "en"
    assert t._normalize_source("unknown") == "auto"
