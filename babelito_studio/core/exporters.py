"""Utilidades de exportación de subtítulos (.srt, .vtt, .txt)."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable, List

from babelito_studio.core.models import SubtitleSegment


def _format_timestamp(seconds: float, decimal_sep: str = ",") -> str:
    ms_total = max(0, int(round(seconds * 1000.0)))
    hours, rem = divmod(ms_total, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1_000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}{decimal_sep}{ms:03d}"


def format_srt_time(seconds: float) -> str:
    return _format_timestamp(seconds, decimal_sep=",")


def format_vtt_time(seconds: float) -> str:
    return _format_timestamp(seconds, decimal_sep=".")


def format_short_time(seconds: float) -> str:
    total = max(0, int(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def _cue_text(seg: SubtitleSegment, bilingual: bool) -> str:
    es = (seg.text_es or "").strip()
    orig = (seg.text_original or "").strip()
    if bilingual and orig and orig.lower() != es.lower():
        return f"{es}\n{orig}"
    return es or orig


def render_srt(segments: Iterable[SubtitleSegment], bilingual: bool = False) -> str:
    blocks: List[str] = []
    idx = 1
    for seg in segments:
        body = _cue_text(seg, bilingual)
        if not body:
            continue
        start = format_srt_time(seg.start)
        end = format_srt_time(max(seg.end, seg.start + 0.1))
        blocks.append(f"{idx}\n{start} --> {end}\n{body}")
        idx += 1
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def render_vtt(segments: Iterable[SubtitleSegment], bilingual: bool = False) -> str:
    blocks: List[str] = ["WEBVTT"]
    for seg in segments:
        body = _cue_text(seg, bilingual)
        if not body:
            continue
        start = format_vtt_time(seg.start)
        end = format_vtt_time(max(seg.end, seg.start + 0.1))
        blocks.append(f"{start} --> {end}\n{body}")
    return "\n\n".join(blocks) + "\n"


def render_txt(
    segments: Iterable[SubtitleSegment],
    with_timestamps: bool = False,
    bilingual: bool = False,
) -> str:
    lines: List[str] = []
    for seg in segments:
        body = _cue_text(seg, bilingual).replace("\n", " | ")
        if not body:
            continue
        if with_timestamps:
            lines.append(f"[{format_short_time(seg.start)}] {body}")
        else:
            lines.append(body)
    return "\n".join(lines) + ("\n" if lines else "")


def default_srt_path(media_path: Path) -> Path:
    return media_path.with_suffix(".es.srt")


def write_text_atomic(target: Path, content: str) -> Path:
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    tmp.replace(target)
    return target


def export_srt(segments: Iterable[SubtitleSegment], target: Path, bilingual: bool = False) -> Path:
    return write_text_atomic(target, render_srt(segments, bilingual=bilingual))


def export_vtt(segments: Iterable[SubtitleSegment], target: Path, bilingual: bool = False) -> Path:
    return write_text_atomic(target, render_vtt(segments, bilingual=bilingual))


def export_txt(
    segments: Iterable[SubtitleSegment],
    target: Path,
    with_timestamps: bool = False,
    bilingual: bool = False,
) -> Path:
    return write_text_atomic(
        target,
        render_txt(segments, with_timestamps=with_timestamps, bilingual=bilingual),
    )
