"""Incrusta (muxea) un archivo .srt en español dentro de un video sin recodificar."""

from __future__ import annotations

import logging
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

# Contenedores que admiten subtítulos internos sin convertir de contenedor
MKV_EXTS = {".mkv", ".webm"}
MP4_EXTS = {".mp4", ".m4v", ".mov"}


def select_output_extension(video_path: Path) -> str:
    ext = video_path.suffix.lower()
    if ext in MP4_EXTS and shutil.which("ffmpeg"):
        return ext
    # Para mkv, avi, flv, wmv, ts, o MP4 sin ffmpeg externo, .mkv acepta subrip directamente sin recodificar
    return ".mkv"


def select_subtitle_codec(output_ext: str) -> str:
    return "mov_text" if output_ext.lower() in MP4_EXTS else "srt"


def target_mux_path(video_path: Path, replace_original: bool = False) -> Path:
    """Calcula la ruta destino del video con el nuevo subtítulo integrado."""
    video_path = Path(video_path)
    out_ext = select_output_extension(video_path)
    if replace_original and video_path.suffix.lower() == out_ext:
        return video_path
    return video_path.with_name(f"{video_path.stem} [ES]{out_ext}")


def _count_existing_subtitle_streams(video_path: Path) -> int:
    try:
        import av

        with av.open(str(video_path)) as container:
            return len(container.streams.subtitles)
    except Exception:
        return 0


def _mux_with_ffmpeg(
    video_path: Path,
    srt_path: Path,
    output_path: Path,
    language_code: str,
    title: str,
) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise FileNotFoundError("ffmpeg no está instalado en el sistema.")

    sub_codec = select_subtitle_codec(output_path.suffix)
    new_sub_idx = _count_existing_subtitle_streams(video_path)

    cmd = [
        ffmpeg,
        "-y",
        "-i", str(video_path),
        "-i", str(srt_path),
        "-map", "0",
        "-map", "1:0",
        "-c", "copy",
        f"-c:s:{new_sub_idx}", sub_codec,
        f"-metadata:s:s:{new_sub_idx}", f"language={language_code}",
        f"-metadata:s:s:{new_sub_idx}", f"title={title}",
        str(output_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(f"ffmpeg falló al integrar el subtítulo: {err[-400:]}")


def _mux_with_pyav(
    video_path: Path,
    srt_path: Path,
    output_path: Path,
    language_code: str,
    title: str,
) -> None:
    """Remux sin recodificación usando PyAV (sin depender de ffmpeg externo)."""
    import av

    in_video = av.open(str(video_path), "r")
    in_srt = av.open(str(srt_path), "r")
    out_container = av.open(str(output_path), "w")

    try:
        stream_map: dict[int, object] = {}
        for stream in in_video.streams:
            # Copiamos video, audio y subtítulos existentes; omitimos data/attachments si el muxer no los soporta
            if stream.type not in ("video", "audio", "subtitle"):
                continue
            try:
                out_stream = out_container.add_stream(template=stream)
                stream_map[stream.index] = out_stream
            except Exception as exc:
                logger.debug("Pista #%d omitida en remux PyAV: %s", stream.index, exc)

        if not stream_map:
            raise RuntimeError("No se encontraron pistas compatibles para copiar en el video.")

        if not in_srt.streams.subtitles:
            raise RuntimeError(f"El archivo de subtítulos no es válido: {srt_path.name}")

        in_sub_stream = in_srt.streams.subtitles[0]
        out_sub_stream = out_container.add_stream(template=in_sub_stream)
        out_sub_stream.metadata["language"] = language_code
        out_sub_stream.metadata["title"] = title

        for packet in in_video.demux(tuple(s for s in in_video.streams if s.index in stream_map)):
            if packet.dts is None:
                continue
            packet.stream = stream_map[packet.stream.index]
            out_container.mux(packet)

        for packet in in_srt.demux(in_sub_stream):
            if packet.dts is None and packet.pts is None:
                continue
            packet.stream = out_sub_stream
            out_container.mux(packet)
    finally:
        out_container.close()
        in_srt.close()
        in_video.close()


def mux_subtitle_into_video(
    video_path: Path,
    srt_path: Path,
    replace_original: bool = False,
    language_code: str = "spa",
    title: str = "Español (Babelito Studio)",
    output_path: Optional[Path] = None,
) -> Path:
    """Agrega un archivo .srt como pista interna de subtítulos en el video original.

    Usa copia directa de streams (sin recodificar video ni audio):
      1. Si `ffmpeg` está disponible en el sistema, lo usa (máxima compatibilidad).
      2. Si no, intenta remux directo con PyAV (sin dependencias externas).
    """
    video_path = Path(video_path)
    srt_path = Path(srt_path)

    if not video_path.exists():
        raise FileNotFoundError(f"No se encontró el video: {video_path}")
    if not srt_path.exists():
        raise FileNotFoundError(f"No se encontró el archivo de subtítulos: {srt_path}")

    dest = Path(output_path) if output_path else target_mux_path(video_path, replace_original=replace_original)
    dest.parent.mkdir(parents=True, exist_ok=True)

    # Escribimos primero en un archivo temporal en la misma carpeta para evitar corromper el original
    fd, tmp_name = tempfile.mkstemp(prefix=".babelito_mux_", suffix=dest.suffix, dir=str(dest.parent))
    tmp_path = Path(tmp_name)
    try:
        import os

        os.close(fd)
        if shutil.which("ffmpeg"):
            _mux_with_ffmpeg(video_path, srt_path, tmp_path, language_code, title)
        else:
            _mux_with_pyav(video_path, srt_path, tmp_path, language_code, title)

        if not tmp_path.exists() or tmp_path.stat().st_size == 0:
            raise RuntimeError("El video generado quedó vacío.")

        tmp_path.replace(dest)
        return dest
    except Exception:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise
