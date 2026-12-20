from pathlib import Path
from unittest.mock import patch

from babelito_studio.core.embedded_subs import (
    EmbeddedSubtitleTrack,
    _extract_ass_dialogue_text,
    clean_subtitle_text,
    normalize_track_language,
    translate_embedded_track,
)
from babelito_studio.core.models import SubtitleSegment
from babelito_studio.core.translator import SpanishTranslator


def test_clean_subtitle_text_strips_ass_and_html():
    raw = r"{\an8}{\i1}<i>Hello</i>\Nworld!\h\h{\i0}"
    assert clean_subtitle_text(raw) == "Hello\nworld!"


def test_extract_ass_dialogue_text():
    line = "Dialogue: 0,0:00:01.00,0:00:03.00,Default,,0,0,0,,Hello, friend!"
    assert _extract_ass_dialogue_text(line) == "Hello, friend!"


def test_normalize_track_language_and_label():
    assert normalize_track_language("eng") == "en"
    assert normalize_track_language("fre") == "fr"
    assert normalize_track_language("und") == "auto"

    track = EmbeddedSubtitleTrack(
        stream_index=2,
        sub_index=0,
        codec="subrip",
        language="en",
        title="English SDH",
        is_text=True,
    )
    assert track.display_label == "Pista 1: Inglés (English SDH)"


def test_translate_embedded_track_saves_srt(tmp_path: Path):
    media = tmp_path / "movie.mkv"
    media.write_bytes(b"")
    track = EmbeddedSubtitleTrack(
        stream_index=2,
        sub_index=0,
        codec="subrip",
        language="en",
        title="English",
        is_text=True,
    )
    sample = [
        SubtitleSegment(index=1, start=1.0, end=3.0, text_es="Hello", text_original="Hello", language="en"),
        SubtitleSegment(index=2, start=4.0, end=6.0, text_es="Goodbye", text_original="Goodbye", language="en"),
    ]
    fake_translator = SpanishTranslator(
        backend_fn=lambda text, src, tgt: {"Hello": "Hola", "Goodbye": "Adiós"}[text]
    )

    with patch("babelito_studio.core.embedded_subs.extract_embedded_subtitles", return_value=sample):
        res = translate_embedded_track(
            media_path=media,
            track=track,
            save_srt_alongside=True,
            translator=fake_translator,
        )

    assert len(res.segments) == 2
    assert res.segments[0].text_es == "Hola"
    assert res.segments[0].text_original == "Hello"
    assert res.segments[1].text_es == "Adiós"
    assert res.saved_srt_path is not None and res.saved_srt_path.exists()
    content = res.saved_srt_path.read_text(encoding="utf-8")
    assert "Hola" in content and "Adiós" in content


def test_extract_embedded_subtitles_handles_non_iterable_ass_subtitle(tmp_path: Path):
    import sys
    import types
    from babelito_studio.core.embedded_subs import extract_embedded_subtitles

    class FakeAssSubtitle:
        # Deliberadamente NO iterable, igual que av.subtitles.subtitle.AssSubtitle en PyAV 18+
        dialogue = b"1,0,Default,,0,0,0,,{\\i1}Hello, world!"
        start_display_time = 0
        end_display_time = 2000

    class FakePacket:
        size = 42
        pts = 1000
        duration = 2000

        def decode(self):
            return [FakeAssSubtitle()]

    class FakeCodecContext:
        name = "ass"

    class FakeStream:
        index = 2
        time_base = 0.001
        codec_context = FakeCodecContext()

    class FakeContainer:
        class Streams:
            subtitles = [FakeStream()]

        streams = Streams()

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def demux(self, stream):
            return [FakePacket()]

    fake_av = types.SimpleNamespace(open=lambda *a, **kw: FakeContainer())
    media = tmp_path / "video.mkv"
    media.write_bytes(b"")

    with patch.dict(sys.modules, {"av": fake_av}):
        segs = extract_embedded_subtitles(media, stream_index=2, language_hint="en")

    assert len(segs) == 1
    assert segs[0].text_original == "Hello, world!"
    assert segs[0].start == 1.0
    assert segs[0].end == 3.0
