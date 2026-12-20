from pathlib import Path

from babelito_studio.core.exporters import (
    default_srt_path,
    export_srt,
    export_txt,
    export_vtt,
    format_short_time,
    format_srt_time,
    format_vtt_time,
    render_srt,
    render_txt,
    render_vtt,
)
from babelito_studio.core.models import SubtitleSegment


def _sample_segments():
    return [
        SubtitleSegment(index=1, start=0.0, end=2.5, text_es="Hola mundo", text_original="Hello world", language="en"),
        SubtitleSegment(index=2, start=3.25, end=5.75, text_es="¿Cómo estás?", text_original="How are you?", language="en"),
    ]


def test_timestamp_formatting():
    assert format_srt_time(3661.234) == "01:01:01,234"
    assert format_vtt_time(3661.234) == "01:01:01.234"
    assert format_short_time(65) == "01:05"
    assert format_short_time(3665) == "01:01:05"


def test_render_srt_and_bilingual():
    segs = _sample_segments()
    srt = render_srt(segs)
    assert "1\n00:00:00,000 --> 00:00:02,500\nHola mundo" in srt
    assert "2\n00:00:03,250 --> 00:00:05,750\n¿Cómo estás?" in srt

    srt_bi = render_srt(segs, bilingual=True)
    assert "Hola mundo\nHello world" in srt_bi


def test_render_vtt_and_txt():
    segs = _sample_segments()
    vtt = render_vtt(segs)
    assert vtt.startswith("WEBVTT\n")
    assert "00:00:00.000 --> 00:00:02.500\nHola mundo" in vtt

    txt = render_txt(segs, with_timestamps=True)
    assert "[00:00] Hola mundo" in txt
    assert "[00:03] ¿Cómo estás?" in txt


def test_export_files_atomic(tmp_path: Path):
    segs = _sample_segments()
    media = tmp_path / "demo.mp4"
    assert default_srt_path(media) == tmp_path / "demo.es.srt"

    srt_path = export_srt(segs, default_srt_path(media))
    vtt_path = export_vtt(segs, tmp_path / "demo.es.vtt")
    txt_path = export_txt(segs, tmp_path / "demo.es.txt")

    assert srt_path.exists() and "Hola mundo" in srt_path.read_text(encoding="utf-8")
    assert vtt_path.exists() and "WEBVTT" in vtt_path.read_text(encoding="utf-8")
    assert txt_path.exists() and "¿Cómo estás?" in txt_path.read_text(encoding="utf-8")
