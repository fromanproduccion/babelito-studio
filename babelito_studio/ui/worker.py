"""Worker en segundo plano (QThread) para no congelar la interfaz durante Whisper."""

from __future__ import annotations

import threading
from typing import Optional

from PySide6.QtCore import QThread, Signal

from babelito_studio.core.engine import TranscriptionEngine
from babelito_studio.core.models import JobResult, SubtitleSegment, TranscriptionOptions


class TranscriptionWorker(QThread):
    progress = Signal(float, str)
    segment_ready = Signal(object)  # SubtitleSegment
    finished_job = Signal(object)   # JobResult
    failed_job = Signal(str)

    def __init__(
        self,
        engine: TranscriptionEngine,
        options: TranscriptionOptions,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._engine = engine
        self._options = options
        self._cancel_event = threading.Event()
        self.result: Optional[JobResult] = None

    def cancel(self) -> None:
        self._cancel_event.set()

    def run(self) -> None:
        try:
            result = self._engine.run_job(
                options=self._options,
                on_progress=lambda pct, msg: self.progress.emit(pct, msg),
                on_segment=lambda seg: self.segment_ready.emit(seg),
                is_cancelled=self._cancel_event.is_set,
            )
            self.result = result
            self.finished_job.emit(result)
        except Exception as exc:
            self.failed_job.emit(str(exc))
