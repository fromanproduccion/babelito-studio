"""Cola por lotes para traducir subtítulos integrados de múltiples videos a la vez."""

from __future__ import annotations

import tempfile
import threading
from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from babelito_studio.core.embedded_subs import (
    EmbeddedSubtitleTrack,
    probe_embedded_subtitles,
    translate_embedded_track,
)
from babelito_studio.core.exporters import default_srt_path, export_srt
from babelito_studio.core.media import is_supported_media
from babelito_studio.core.models import SUPPORTED_MEDIA_EXTENSIONS
from babelito_studio.core.muxer import mux_subtitle_into_video


def _pick_best_track(tracks: List[EmbeddedSubtitleTrack]) -> Optional[EmbeddedSubtitleTrack]:
    """Elige la mejor pista de texto integrada (preferentemente no española)."""
    text_tracks = [t for t in tracks if t.is_text]
    if not text_tracks:
        return None
    non_es = [t for t in text_tracks if t.language != "es"]
    return non_es[0] if non_es else text_tracks[0]


class BatchEmbeddedWorker(QThread):
    item_status = Signal(int, str)          # row, status text
    overall_progress = Signal(int, str)     # 0..100, status text
    finished_batch = Signal(int, int, int)  # ok_count, skipped_count, err_count

    def __init__(
        self,
        items: List[tuple[Path, Optional[EmbeddedSubtitleTrack]]],
        save_srt_separate: bool = True,
        srt_output_dir: Optional[Path] = None,
        mux_into_video: bool = False,
        replace_original: bool = False,
        bilingual_export: bool = False,
        translator=None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._items = items
        self._save_srt_separate = save_srt_separate
        self._srt_output_dir = srt_output_dir
        self._mux_into_video = mux_into_video
        self._replace_original = replace_original
        self._bilingual_export = bilingual_export
        self._translator = translator
        self._cancel_event = threading.Event()

    def cancel(self) -> None:
        self._cancel_event.set()

    def run(self) -> None:
        total = max(1, len(self._items))
        ok_count = 0
        skipped_count = 0
        err_count = 0

        for row, (media_path, track) in enumerate(self._items):
            if self._cancel_event.is_set():
                self.item_status.emit(row, "Cancelado")
                continue

            if track is None:
                self.item_status.emit(row, "Omitido (sin pista de texto)")
                skipped_count += 1
                self.overall_progress.emit(int(((row + 1) / total) * 100), f"Omitido: {media_path.name}")
                continue

            tmp_srt: Optional[Path] = None
            try:
                self.item_status.emit(row, "Extrayendo y traduciendo...")
                res = translate_embedded_track(
                    media_path=media_path,
                    track=track,
                    save_srt_alongside=False,
                    bilingual_export=self._bilingual_export,
                    translator=self._translator,
                    on_progress=lambda pct, msg, r=row: self.overall_progress.emit(
                        int(((r + (pct / 100.0)) / total) * 100),
                        f"[{r + 1}/{total}] {media_path.name} — {msg}",
                    ),
                    is_cancelled=self._cancel_event.is_set,
                )

                if not res.segments:
                    self.item_status.emit(row, "Sin texto extraíble")
                    skipped_count += 1
                    continue

                saved_srt_path: Optional[Path] = None
                if self._save_srt_separate:
                    if self._srt_output_dir is not None:
                        target_srt = self._srt_output_dir / f"{media_path.stem}.es.srt"
                    else:
                        target_srt = default_srt_path(media_path)
                    saved_srt_path = export_srt(
                        res.segments,
                        target_srt,
                        bilingual=self._bilingual_export,
                    )

                mux_srt_path = saved_srt_path
                out_video: Optional[Path] = None
                if self._mux_into_video:
                    if mux_srt_path is None:
                        fd, tmp_name = tempfile.mkstemp(prefix=".babelito_sub_", suffix=".srt")
                        import os

                        os.close(fd)
                        tmp_srt = Path(tmp_name)
                        mux_srt_path = export_srt(
                            res.segments,
                            tmp_srt,
                            bilingual=self._bilingual_export,
                        )
                    self.item_status.emit(row, "Integrando subtítulo en video...")
                    out_video = mux_subtitle_into_video(
                        video_path=media_path,
                        srt_path=mux_srt_path,
                        replace_original=self._replace_original,
                    )

                if saved_srt_path and out_video:
                    self.item_status.emit(row, f"Listo ({saved_srt_path.name} + {out_video.name})")
                elif saved_srt_path:
                    self.item_status.emit(row, f"Listo ({saved_srt_path.name})")
                elif out_video:
                    self.item_status.emit(row, f"Listo (integrado en {out_video.name})")
                else:
                    self.item_status.emit(row, "Listo")
                ok_count += 1
            except Exception as exc:
                msg = str(exc)
                if "cancelada" in msg.lower():
                    self.item_status.emit(row, "Cancelado")
                else:
                    self.item_status.emit(row, f"Error: {msg[:80]}")
                    err_count += 1
            finally:
                if tmp_srt and tmp_srt.exists():
                    try:
                        tmp_srt.unlink()
                    except OSError:
                        pass

            self.overall_progress.emit(int(((row + 1) / total) * 100), f"Procesados {row + 1}/{total}")

        self.finished_batch.emit(ok_count, skipped_count, err_count)


class BatchEmbeddedDialog(QDialog):
    """Diálogo para procesar muchos videos en lote traduciendo sus subtítulos internos."""

    def __init__(
        self,
        initial_files: Optional[List[Path]] = None,
        translator=None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Lote — Traducir subtítulos internos de varios videos")
        self.resize(860, 560)
        self.setAcceptDrops(True)

        self._items: List[tuple[Path, Optional[EmbeddedSubtitleTrack]]] = []
        self._srt_output_dir: Optional[Path] = None
        self._translator = translator
        self._worker: Optional[BatchEmbeddedWorker] = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        hdr = QLabel("Cargá o arrastrá todos los videos que quieras traducir")
        hdr.setStyleSheet("font-size: 15px; font-weight: 700; color: #FFFFFF;")
        layout.addWidget(hdr)

        sub = QLabel(
            "Babelito Studio detecta la pista de subtítulos integrada de cada video. "
            "Elegí si querés generar archivos .es.srt aparte, sumarlos dentro del video, o ambos."
        )
        sub.setWordWrap(True)
        sub.setStyleSheet("color: #9AA1AE; font-size: 12px;")
        layout.addWidget(sub)

        # Barra de acciones de cola
        top_row = QHBoxLayout()
        self._btn_add = QPushButton("+ Agregar videos...")
        self._btn_add.clicked.connect(self._choose_videos)
        top_row.addWidget(self._btn_add)

        self._btn_clear = QPushButton("Limpiar cola")
        self._btn_clear.clicked.connect(self._clear_queue)
        top_row.addWidget(self._btn_clear)
        top_row.addStretch(1)

        self._count_lbl = QLabel("0 videos")
        self._count_lbl.setObjectName("BadgeLabel")
        top_row.addWidget(self._count_lbl)
        layout.addLayout(top_row)

        # Tabla de videos
        self._table = QTableWidget(0, 3)
        self._table.setHorizontalHeaderLabels(["Video", "Pista integrada detectada", "Estado"])
        header = self._table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self._table.verticalHeader().setVisible(False)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self._table, stretch=1)

        # Opciones de salida
        opts_row = QVBoxLayout()
        opts_row.setSpacing(6)

        self._save_srt_chk = QCheckBox(
            "Generar archivo .es.srt aparte (para usar en VLC o cualquier reproductor)"
        )
        self._save_srt_chk.setChecked(True)
        self._save_srt_chk.toggled.connect(self._on_srt_toggled)
        opts_row.addWidget(self._save_srt_chk)

        srt_dir_row = QHBoxLayout()
        srt_dir_row.setContentsMargins(24, 0, 0, 0)
        self._srt_dir_lbl = QLabel("Carpeta de los .es.srt: junto a cada video")
        self._srt_dir_lbl.setStyleSheet("color: #9AA1AE; font-size: 12px;")
        srt_dir_row.addWidget(self._srt_dir_lbl, stretch=1)

        self._btn_srt_dir = QPushButton("Elegir carpeta...")
        self._btn_srt_dir.clicked.connect(self._choose_srt_dir)
        srt_dir_row.addWidget(self._btn_srt_dir)

        self._btn_srt_reset = QPushButton("Restablecer")
        self._btn_srt_reset.setVisible(False)
        self._btn_srt_reset.clicked.connect(self._reset_srt_dir)
        srt_dir_row.addWidget(self._btn_srt_reset)
        opts_row.addLayout(srt_dir_row)

        self._mux_chk = QCheckBox(
            "Sumar el subtítulo traducido como pista interna del video (copia directa sin pérdida de calidad)"
        )
        self._mux_chk.setChecked(True)
        self._mux_chk.toggled.connect(self._on_mux_toggled)
        opts_row.addWidget(self._mux_chk)

        self._replace_chk = QCheckBox(
            "Reemplazar el archivo original (si está desmarcado, guarda una copia '[ES]' junto al original)"
        )
        self._replace_chk.setChecked(False)
        opts_row.addWidget(self._replace_chk)
        layout.addLayout(opts_row)

        self._progress = QProgressBar()
        self._progress.setValue(0)
        self._progress.setVisible(False)
        layout.addWidget(self._progress)

        self._status_lbl = QLabel("Listo. Agregá videos o arrastralos a esta ventana.")
        self._status_lbl.setObjectName("StatusLabel")
        layout.addWidget(self._status_lbl)

        # Botones inferiores
        bottom = QHBoxLayout()
        bottom.addStretch(1)

        self._btn_cancel = QPushButton("Cancelar")
        self._btn_cancel.setObjectName("DangerButton")
        self._btn_cancel.setVisible(False)
        self._btn_cancel.clicked.connect(self._cancel_batch)
        bottom.addWidget(self._btn_cancel)

        self._btn_start = QPushButton("Traducir todos → Español")
        self._btn_start.setObjectName("PrimaryButton")
        self._btn_start.setEnabled(False)
        self._btn_start.clicked.connect(self._start_batch)
        bottom.addWidget(self._btn_start)

        self._btn_close = QPushButton("Cerrar")
        self._btn_close.clicked.connect(self.close)
        bottom.addWidget(self._btn_close)
        layout.addLayout(bottom)

        if initial_files:
            self.add_files(initial_files)

    def _on_srt_toggled(self, checked: bool) -> None:
        self._btn_srt_dir.setEnabled(checked)
        self._btn_srt_reset.setEnabled(checked)
        self._srt_dir_lbl.setEnabled(checked)

    def _choose_srt_dir(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self,
            "Elegir carpeta para guardar los archivos .es.srt",
            str(self._srt_output_dir or Path.home()),
        )
        if chosen:
            self._srt_output_dir = Path(chosen)
            self._srt_dir_lbl.setText(f"Carpeta de los .es.srt: {self._srt_output_dir}")
            self._btn_srt_reset.setVisible(True)

    def _reset_srt_dir(self) -> None:
        self._srt_output_dir = None
        self._srt_dir_lbl.setText("Carpeta de los .es.srt: junto a cada video")
        self._btn_srt_reset.setVisible(False)

    def _on_mux_toggled(self, checked: bool) -> None:
        self._replace_chk.setEnabled(checked)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        paths = [Path(u.toLocalFile()) for u in event.mimeData().urls() if u.toLocalFile()]
        self.add_files(paths)

    def _choose_videos(self) -> None:
        exts = " ".join(f"*{ext}" for ext in sorted(SUPPORTED_MEDIA_EXTENSIONS))
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Seleccionar videos",
            str(Path.home()),
            f"Videos ({exts});;Todos los archivos (*.*)",
        )
        if files:
            self.add_files([Path(f) for f in files])

    def add_files(self, paths: List[Path]) -> None:
        existing = {p for p, _ in self._items}
        added = 0
        for p in paths:
            if not p.exists() or not is_supported_media(p) or p in existing:
                continue
            tracks = probe_embedded_subtitles(p)
            best = _pick_best_track(tracks)
            self._items.append((p, best))
            existing.add(p)

            row = self._table.rowCount()
            self._table.insertRow(row)
            self._table.setItem(row, 0, QTableWidgetItem(p.name))
            self._table.setItem(
                row,
                1,
                QTableWidgetItem(best.display_label if best else "Sin subtítulos de texto"),
            )
            self._table.setItem(
                row,
                2,
                QTableWidgetItem("Pendiente" if best else "Se omitirá"),
            )
            added += 1

        self._count_lbl.setText(f"{len(self._items)} videos")
        has_valid = any(track is not None for _, track in self._items)
        self._btn_start.setEnabled(has_valid and self._worker is None)
        if added:
            self._status_lbl.setText(f"Se agregaron {added} video(s) a la cola.")

    def _clear_queue(self) -> None:
        if self._worker is not None:
            return
        self._items.clear()
        self._table.setRowCount(0)
        self._count_lbl.setText("0 videos")
        self._btn_start.setEnabled(False)
        self._status_lbl.setText("Cola vacía.")

    def _start_batch(self) -> None:
        if not self._items or self._worker is not None:
            return
        if not self._save_srt_chk.isChecked() and not self._mux_chk.isChecked():
            QMessageBox.information(
                self,
                "Seleccionar salida",
                "Marcá al menos una opción:\n• Generar archivo .es.srt aparte\n• Sumar el subtítulo dentro del video",
            )
            return

        self._btn_add.setEnabled(False)
        self._btn_clear.setEnabled(False)
        self._btn_start.setEnabled(False)
        self._btn_start.setVisible(False)
        self._btn_cancel.setVisible(True)
        self._progress.setValue(0)
        self._progress.setVisible(True)

        self._worker = BatchEmbeddedWorker(
            items=list(self._items),
            save_srt_separate=self._save_srt_chk.isChecked(),
            srt_output_dir=self._srt_output_dir,
            mux_into_video=self._mux_chk.isChecked(),
            replace_original=self._replace_chk.isChecked(),
            translator=self._translator,
            parent=self,
        )
        self._worker.item_status.connect(self._on_item_status)
        self._worker.overall_progress.connect(self._on_progress)
        self._worker.finished_batch.connect(self._on_finished)
        self._worker.start()

    def _cancel_batch(self) -> None:
        if self._worker:
            self._worker.cancel()
            self._btn_cancel.setEnabled(False)
            self._status_lbl.setText("Cancelando lote...")

    def _on_item_status(self, row: int, text: str) -> None:
        if 0 <= row < self._table.rowCount():
            self._table.setItem(row, 2, QTableWidgetItem(text))

    def _on_progress(self, pct: int, msg: str) -> None:
        self._progress.setValue(pct)
        self._status_lbl.setText(msg)

    def _on_finished(self, ok_count: int, skipped_count: int, err_count: int) -> None:
        self._worker = None
        self._btn_add.setEnabled(True)
        self._btn_clear.setEnabled(True)
        self._btn_cancel.setVisible(False)
        self._btn_cancel.setEnabled(True)
        self._btn_start.setVisible(True)
        self._btn_start.setEnabled(any(t is not None for _, t in self._items))

        summary = f"Lote finalizado — {ok_count} traducido(s)"
        if skipped_count:
            summary += f", {skipped_count} omitido(s)"
        if err_count:
            summary += f", {err_count} con error"
        self._status_lbl.setText(summary)
        QMessageBox.information(self, "Lote finalizado", summary)

    def closeEvent(self, event) -> None:
        if self._worker and self._worker.isRunning():
            self._worker.cancel()
            self._worker.wait(2000)
        super().closeEvent(event)
