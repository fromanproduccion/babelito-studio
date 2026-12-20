"""Extracción de audio y lectura de metadatos con PyAV (sin necesidad de ffmpeg externo)."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional

import numpy as np

from babelito_studio.core.models import MediaInfo, SUPPORTED_MEDIA_EXTENSIONS

TARGET_SAMPLE_RATE = 16000


def is_supported_media(path: Path) -> bool:
    return path.suffix.lower() in SUPPORTED_MEDIA_EXTENSIONS


def probe_media(path: Path) -> MediaInfo:
    """Inspecciona la duración, tamaño y presencia de pista de audio."""
    import av

    path = Path(path)
    file_size = path.stat().st_size if path.exists() else 0
    duration_sec = 0.0
    has_audio = False

    with av.open(str(path)) as container:
        has_audio = len(container.streams.audio) > 0
        if container.duration is not None and container.duration > 0:
            duration_sec = float(container.duration) / float(av.time_base)
        elif has_audio:
            stream = container.streams.audio[0]
            if stream.duration is not None and stream.time_base is not None:
                duration_sec = float(stream.duration * stream.time_base)

    return MediaInfo(
        path=path,
        duration_sec=max(0.0, duration_sec),
        has_audio=has_audio,
        file_size_bytes=file_size,
    )


def extract_audio_pcm16k(
    path: Path,
    on_cancel: Optional[Callable[[], bool]] = None,
) -> np.ndarray:
    """Decodifica la pista de audio principal a mono float32 a 16 kHz para Whisper."""
    import av

    path = Path(path)
    chunks: list[np.ndarray] = []

    with av.open(str(path)) as container:
        if not container.streams.audio:
            raise ValueError(f"El archivo no contiene ninguna pista de audio: {path.name}")

        audio_stream = container.streams.audio[0]
        resampler = av.audio.resampler.AudioResampler(
            format="fltp",
            layout="mono",
            rate=TARGET_SAMPLE_RATE,
        )

        for frame in container.decode(audio_stream):
            if on_cancel and on_cancel():
                raise RuntimeError("Operación cancelada por el usuario.")
            for resampled in resampler.resample(frame):
                arr = resampled.to_ndarray()
                if arr.ndim == 2:
                    arr = arr[0]
                chunks.append(np.ascontiguousarray(arr, dtype=np.float32))

        for resampled in resampler.resample(None):
            arr = resampled.to_ndarray()
            if arr.ndim == 2:
                arr = arr[0]
            chunks.append(np.ascontiguousarray(arr, dtype=np.float32))

    if not chunks:
        return np.zeros(0, dtype=np.float32)

    return np.concatenate(chunks)
