"""Ventana principal de Babelito Studio (interfaz estilo MacWhisper)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QDesktopServices, QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from babelito_studio import __app_name__, __version__
from babelito_studio.core.embedded_subs import (
    EmbeddedSubtitleTrack,
    probe_embedded_subtitles,
)
from babelito_studio.core.engine import TranscriptionEngine
from babelito_studio.core.exporters import (
    default_srt_path,
    export_srt,
    export_txt,
    export_vtt,
    format_short_time,
    render_txt,
)
from babelito_studio.core.media import is_supported_media, probe_media
from babelito_studio.core.models import (
    JobResult,
    SubtitleSegment,
    SUPPORTED_LANGUAGES,
    SUPPORTED_MEDIA_EXTENSIONS,
    TranscriptionOptions,
    WHISPER_MODELS,
)
from babelito_studio.core.muxer import mux_subtitle_into_video
from babelito_studio.ui.batch_dialog import BatchEmbeddedDialog
from babelito_studio.ui.worker import EmbeddedSubtitleWorker, TranscriptionWorker
from babelito_studio.vlc.installer import install_vlc_extension
from babelito_studio.vlc.overlay import YoutubeSubtitleOverlay
from babelito_studio.vlc.realtime import RealtimeVlcEngine
from babelito_studio.vlc.server import VlcBridgeServer


def _media_filter_string() -> str:
    exts = " ".join(f"*{ext}" for ext in sorted(SUPPORTED_MEDIA_EXTENSIONS))
    return f"Videos y Audio ({exts});;Todos los archivos (*.*)"


def _human_size(num_bytes: int) -> str:
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024.0 or unit == "GB":
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024.0
    return f"{size:.1f} GB"


class DropZoneWidget(QFrame):
    """Área central de arrastrar y soltar al estilo MacWhisper."""

    def __init__(self, on_open_clicked, on_file_dropped, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("DropZone")
        self.setAcceptDrops(True)
        self._on_file_dropped = on_file_dropped

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(12)

        icon_lbl = QLabel("✦")
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_lbl.setStyleSheet(
            "font-size: 46px; color: #7BA4FF; background: transparent;"
        )
        layout.addWidget(icon_lbl)

        title = QLabel("Arrastrá tus videos o audios acá")
        title.setObjectName("DropTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)

        hint = QLabel("Transcripción Whisper multi-hilo • Traducción en lotes paralelos • 100% local y gratis")
        hint.setObjectName("DropHint")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(hint)

        chips_row = QHBoxLayout()
        chips_row.setSpacing(6)
        chips_row.setAlignment(Qt.AlignmentFlag.AlignCenter)
        for fmt in ("MP4", "MKV", "MOV", "AVI", "WEBM", "MP3", "WAV", "M4A"):
            chip = QLabel(fmt)
            chip.setObjectName("FormatChip")
            chips_row.addWidget(chip)
        layout.addLayout(chips_row)

        layout.addSpacing(8)

        open_btn = QPushButton("Elegir archivo...")
        open_btn.setObjectName("PrimaryButton")
        open_btn.setFixedWidth(210)
        open_btn.clicked.connect(on_open_clicked)
        layout.addWidget(open_btn, alignment=Qt.AlignmentFlag.AlignCenter)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            self.setProperty("dragOver", True)
            self.style().unpolish(self)
            self.style().polish(self)
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event) -> None:
        self.setProperty("dragOver", False)
        self.style().unpolish(self)
        self.style().polish(self)

    def dropEvent(self, event: QDropEvent) -> None:
        self.setProperty("dragOver", False)
        self.style().unpolish(self)
        self.style().polish(self)
        urls = event.mimeData().urls()
        if not urls:
            return
        paths = [Path(u.toLocalFile()) for u in urls if u.toLocalFile()]
        if paths:
            self._on_file_dropped(paths if len(paths) > 1 else paths[0])


class MainWindow(QMainWindow):
    vlc_started_signal = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"{__app_name__} v{__version__} — Subtítulos en español")
        self.resize(1140, 760)
        self.setMinimumSize(880, 580)
        self.setAcceptDrops(True)

        self._engine = TranscriptionEngine()
        self._worker: Optional[TranscriptionWorker | EmbeddedSubtitleWorker] = None
        self._current_media: Optional[Path] = None
        self._embedded_tracks: List[EmbeddedSubtitleTrack] = []
        self._segments: List[SubtitleSegment] = []
        self._pending_rows: List[SubtitleSegment] = []
        self._updating_table = False
        self._last_saved_srt: Optional[Path] = None

        self._flush_timer = QTimer(self)
        self._flush_timer.setSingleShot(True)
        self._flush_timer.setInterval(120)
        self._flush_timer.timeout.connect(self._flush_pending_rows)

        # Complemento VLC en tiempo real (estilo YouTube)
        self._vlc_engine = RealtimeVlcEngine()
        self._vlc_overlay = YoutubeSubtitleOverlay(self._vlc_engine)
        self._vlc_server = VlcBridgeServer(
            engine=self._vlc_engine,
            on_start_callback=self.vlc_started_signal.emit,
        )
        self.vlc_started_signal.connect(self._show_vlc_overlay)

        self._build_ui()
        self._start_vlc_bridge()

    def _build_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        main_layout = QHBoxLayout(root)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # Panel lateral izquierdo (controles estilo MacWhisper en scroll limpio)
        sidebar = QWidget()
        sidebar.setObjectName("Sidebar")
        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(16, 18, 16, 18)
        side_layout.setSpacing(10)

        # Header 2027
        hdr_row = QHBoxLayout()
        hdr_row.setSpacing(8)
        title_lbl = QLabel(__app_name__)
        title_lbl.setObjectName("AppTitle")
        hdr_row.addWidget(title_lbl)
        hdr_row.addStretch(1)
        turbo_pill = QLabel("⚡ TURBO")
        turbo_pill.setObjectName("EnginePill")
        hdr_row.addWidget(turbo_pill)
        side_layout.addLayout(hdr_row)

        sub_lbl = QLabel("Subtítulos en español • Lotes paralelos y local")
        sub_lbl.setObjectName("AppSubtitle")
        side_layout.addWidget(sub_lbl)

        side_layout.addSpacing(4)

        # Card de archivo seleccionado
        self._file_card = QFrame()
        self._file_card.setObjectName("Card")
        fc_layout = QVBoxLayout(self._file_card)
        fc_layout.setContentsMargins(12, 10, 12, 10)
        fc_layout.setSpacing(4)

        self._file_name_lbl = QLabel("Ningún archivo cargado")
        self._file_name_lbl.setWordWrap(True)
        self._file_name_lbl.setStyleSheet("font-weight: 600; color: #FFFFFF; background: transparent;")
        fc_layout.addWidget(self._file_name_lbl)

        self._file_meta_lbl = QLabel("Arrastrá un video o pulsá Abrir")
        self._file_meta_lbl.setStyleSheet("font-size: 11px; color: #8E95A2; background: transparent;")
        fc_layout.addWidget(self._file_meta_lbl)

        open_side_btn = QPushButton("Abrir video o audio...")
        open_side_btn.clicked.connect(self._choose_file)
        fc_layout.addWidget(open_side_btn)

        batch_btn = QPushButton("Lote: varios videos...")
        batch_btn.clicked.connect(lambda: self._open_batch_dialog())
        fc_layout.addWidget(batch_btn)

        side_layout.addWidget(self._file_card)

        # Card de subtítulos integrados (se muestra solo si el video trae pistas)
        self._embedded_card = QFrame()
        self._embedded_card.setObjectName("Card")
        self._embedded_card.setVisible(False)
        ec_layout = QVBoxLayout(self._embedded_card)
        ec_layout.setContentsMargins(12, 10, 12, 10)
        ec_layout.setSpacing(6)

        emb_title_row = QHBoxLayout()
        emb_hdr = QLabel("Subtítulos integrados")
        emb_hdr.setObjectName("SectionLabel")
        emb_title_row.addWidget(emb_hdr)
        emb_title_row.addStretch(1)
        self._embedded_badge = QLabel("0")
        self._embedded_badge.setObjectName("BadgeLabel")
        emb_title_row.addWidget(self._embedded_badge)
        ec_layout.addLayout(emb_title_row)

        self._embedded_combo = QComboBox()
        ec_layout.addWidget(self._embedded_combo)

        self._translate_embedded_btn = QPushButton("Traducir pista → Español")
        self._translate_embedded_btn.setObjectName("PrimaryButton")
        self._translate_embedded_btn.clicked.connect(self._start_embedded_translation)
        ec_layout.addWidget(self._translate_embedded_btn)

        side_layout.addWidget(self._embedded_card)

        # Idioma origen
        lang_hdr = QLabel("Idioma del video")
        lang_hdr.setObjectName("SectionLabel")
        side_layout.addWidget(lang_hdr)

        self._lang_combo = QComboBox()
        for code, label in SUPPORTED_LANGUAGES.items():
            self._lang_combo.addItem(label, code)
        side_layout.addWidget(self._lang_combo)

        # Modelo Whisper
        model_hdr = QLabel("Modelo Whisper (local)")
        model_hdr.setObjectName("SectionLabel")
        side_layout.addWidget(model_hdr)

        self._model_combo = QComboBox()
        for code, label in WHISPER_MODELS.items():
            self._model_combo.addItem(label, code)
        self._model_combo.setCurrentIndex(2)  # small recomendado
        side_layout.addWidget(self._model_combo)

        # Opciones
        opt_hdr = QLabel("Opciones")
        opt_hdr.setObjectName("SectionLabel")
        side_layout.addWidget(opt_hdr)

        self._translate_chk = QCheckBox("Traducir automáticamente al español")
        self._translate_chk.setChecked(True)
        side_layout.addWidget(self._translate_chk)

        self._autosave_chk = QCheckBox("Guardar .es.srt junto al video")
        self._autosave_chk.setChecked(True)
        side_layout.addWidget(self._autosave_chk)

        self._bilingual_chk = QCheckBox("Mostrar columna de texto original")
        self._bilingual_chk.setChecked(False)
        self._bilingual_chk.toggled.connect(self._toggle_original_column)
        side_layout.addWidget(self._bilingual_chk)

        # Sección VLC en tiempo real (estilo YouTube)
        vlc_hdr = QLabel("VLC en tiempo real")
        vlc_hdr.setObjectName("SectionLabel")
        side_layout.addWidget(vlc_hdr)

        vlc_card = QFrame()
        vlc_card.setObjectName("Card")
        vc_layout = QVBoxLayout(vlc_card)
        vc_layout.setContentsMargins(10, 8, 10, 8)
        vc_layout.setSpacing(6)

        install_vlc_btn = QPushButton("Instalar complemento VLC")
        install_vlc_btn.clicked.connect(self._install_vlc_plugin)
        vc_layout.addWidget(install_vlc_btn)

        overlay_btn = QPushButton("Abrir overlay flotante")
        overlay_btn.clicked.connect(self._show_vlc_overlay)
        vc_layout.addWidget(overlay_btn)

        side_layout.addWidget(vlc_card)

        side_layout.addStretch(1)

        # Botón principal Generar / Cancelar
        self._start_btn = QPushButton("Generar subtítulos")
        self._start_btn.setObjectName("PrimaryButton")
        self._start_btn.setEnabled(False)
        self._start_btn.clicked.connect(self._start_transcription)
        side_layout.addWidget(self._start_btn)

        self._cancel_btn = QPushButton("Cancelar")
        self._cancel_btn.setObjectName("DangerButton")
        self._cancel_btn.setVisible(False)
        self._cancel_btn.clicked.connect(self._cancel_transcription)
        side_layout.addWidget(self._cancel_btn)

        self._progress = QProgressBar()
        self._progress.setValue(0)
        self._progress.setVisible(False)
        side_layout.addWidget(self._progress)

        self._status_lbl = QLabel("Listo para empezar.")
        self._status_lbl.setObjectName("StatusLabel")
        self._status_lbl.setWordWrap(True)
        side_layout.addWidget(self._status_lbl)

        sidebar_scroll = QScrollArea()
        sidebar_scroll.setWidgetResizable(True)
        sidebar_scroll.setFrameShape(QFrame.Shape.NoFrame)
        sidebar_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sidebar_scroll.setFixedWidth(320)
        sidebar_scroll.setWidget(sidebar)
        main_layout.addWidget(sidebar_scroll)

        # Panel derecho (Drop zone o editor de subtítulos)
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(20, 18, 20, 18)
        right_layout.setSpacing(12)

        # Barra superior de búsqueda y exportación
        top_bar = QHBoxLayout()
        top_bar.setSpacing(8)

        self._search_input = QLineEdit()
        self._search_input.setPlaceholderText("Buscar en subtítulos...")
        self._search_input.textChanged.connect(self._filter_table)
        top_bar.addWidget(self._search_input, stretch=1)

        self._count_badge = QLabel("0 líneas")
        self._count_badge.setObjectName("BadgeLabel")
        top_bar.addWidget(self._count_badge)

        self._lang_badge = QLabel("—")
        self._lang_badge.setObjectName("BadgeLabel")
        self._lang_badge.setVisible(False)
        top_bar.addWidget(self._lang_badge)

        right_layout.addLayout(top_bar)

        # Stack: página 0 = drop zone, página 1 = editor de tabla
        self._stack = QStackedWidget()

        self._drop_zone = DropZoneWidget(
            on_open_clicked=self._choose_file,
            on_file_dropped=self._load_media,
        )
        self._stack.addWidget(self._drop_zone)

        self._table = QTableWidget(0, 3)
        self._table.setHorizontalHeaderLabels(["Tiempo", "Subtítulo (Español)", "Original"])
        header = self._table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self._table.verticalHeader().setVisible(False)
        self._table.setAlternatingRowColors(True)
        self._table.setWordWrap(True)
        self._table.setColumnHidden(2, True)
        self._table.itemChanged.connect(self._on_table_item_edited)
        self._stack.addWidget(self._table)

        right_layout.addWidget(self._stack, stretch=1)

        # Barra inferior de exportación
        export_bar = QHBoxLayout()
        export_bar.setSpacing(8)

        self._btn_export_srt = QPushButton("Exportar .SRT")
        self._btn_export_srt.clicked.connect(lambda: self._export("srt"))
        self._btn_export_srt.setEnabled(False)
        export_bar.addWidget(self._btn_export_srt)

        self._btn_export_vtt = QPushButton("Exportar .VTT")
        self._btn_export_vtt.clicked.connect(lambda: self._export("vtt"))
        self._btn_export_vtt.setEnabled(False)
        export_bar.addWidget(self._btn_export_vtt)

        self._btn_export_txt = QPushButton("Exportar .TXT")
        self._btn_export_txt.clicked.connect(lambda: self._export("txt"))
        self._btn_export_txt.setEnabled(False)
        export_bar.addWidget(self._btn_export_txt)

        self._btn_embed_video = QPushButton("Integrar en video")
        self._btn_embed_video.setToolTip("Suma el subtítulo traducido como pista interna del video sin recodificar.")
        self._btn_embed_video.clicked.connect(self._embed_into_video)
        self._btn_embed_video.setEnabled(False)
        export_bar.addWidget(self._btn_embed_video)

        export_bar.addStretch(1)

        self._btn_copy = QPushButton("Copiar texto")
        self._btn_copy.clicked.connect(self._copy_all)
        self._btn_copy.setEnabled(False)
        export_bar.addWidget(self._btn_copy)

        self._btn_open_folder = QPushButton("Abrir carpeta")
        self._btn_open_folder.clicked.connect(self._open_folder)
        self._btn_open_folder.setEnabled(False)
        export_bar.addWidget(self._btn_open_folder)

        right_layout.addLayout(export_bar)
        main_layout.addWidget(right, stretch=1)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        urls = event.mimeData().urls()
        if not urls:
            return
        paths = [Path(u.toLocalFile()) for u in urls if u.toLocalFile()]
        if paths:
            self._handle_dropped_files(paths if len(paths) > 1 else paths[0])

    def _handle_dropped_files(self, payload) -> None:
        if isinstance(payload, list) and len(payload) > 1:
            self._open_batch_dialog(payload)
        elif isinstance(payload, list) and payload:
            self._load_media(payload[0])
        elif isinstance(payload, Path):
            self._load_media(payload)

    def _open_batch_dialog(self, initial_files: Optional[List[Path]] = None) -> None:
        dialog = BatchEmbeddedDialog(
            initial_files=initial_files,
            translator=self._engine.translator,
            parent=self,
        )
        dialog.exec()

    def _choose_file(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self,
            "Seleccionar video o audio",
            str(Path.home()),
            _media_filter_string(),
        )
        if selected:
            self._load_media(Path(selected))

    def _load_media(self, path: Path) -> None:
        if not path.exists():
            QMessageBox.warning(self, __app_name__, f"No se encontró el archivo:\n{path}")
            return
        if not is_supported_media(path):
            QMessageBox.warning(
                self,
                __app_name__,
                f"Formato no soportado: {path.suffix}\n\nUsá MP4, MKV, MOV, AVI, WEBM, MP3, WAV, M4A, etc.",
            )
            return

        self._current_media = path
        self._last_saved_srt = None
        self._file_name_lbl.setText(path.name)

        try:
            info = probe_media(path)
            dur = format_short_time(info.duration_sec) if info.duration_sec > 0 else "—"
            size = _human_size(info.file_size_bytes)
            if not info.has_audio:
                self._file_meta_lbl.setText(f"{size} • Sin pista de audio detectada")
                self._start_btn.setEnabled(False)
                self._status_lbl.setText("Este archivo no tiene audio para transcribir.")
                return
            self._file_meta_lbl.setText(f"Duración: {dur} • {size}")
        except Exception:
            self._file_meta_lbl.setText(path.suffix.upper().lstrip("."))

        # Detectar subtítulos integrados en el video (extracción directa y rápida)
        self._embedded_tracks = probe_embedded_subtitles(path)
        text_tracks = [t for t in self._embedded_tracks if t.is_text]
        self._embedded_combo.clear()
        if text_tracks:
            for track in text_tracks:
                self._embedded_combo.addItem(track.display_label, track)
            count = len(text_tracks)
            self._embedded_badge.setText(f"{count} pista{'s' if count != 1 else ''}")
            self._embedded_card.setVisible(True)
            self._translate_embedded_btn.setEnabled(True)
        else:
            self._embedded_card.setVisible(False)

        self._segments.clear()
        self._table.setRowCount(0)
        self._count_badge.setText("0 líneas")
        self._lang_badge.setVisible(False)
        self._set_export_enabled(False)
        self._start_btn.setEnabled(True)
        self._btn_open_folder.setEnabled(True)
        if text_tracks:
            self._status_lbl.setText(
                f"Se detectaron {len(text_tracks)} pista(s) de subtítulos integradas. "
                "Podés traducirlas directo al español o usar Whisper."
            )
        else:
            self._status_lbl.setText("Archivo cargado. Pulsá 'Generar subtítulos'.")

    def _start_embedded_translation(self) -> None:
        if not self._current_media or self._worker is not None:
            return
        track: Optional[EmbeddedSubtitleTrack] = self._embedded_combo.currentData()
        if track is None:
            return

        self._segments.clear()
        self._pending_rows.clear()
        self._table.setRowCount(0)
        self._stack.setCurrentIndex(1)
        self._count_badge.setText("0 líneas")
        self._lang_badge.setVisible(False)
        self._set_export_enabled(False)

        self._start_btn.setEnabled(False)
        self._start_btn.setVisible(False)
        self._translate_embedded_btn.setEnabled(False)
        self._cancel_btn.setVisible(True)
        self._progress.setValue(0)
        self._progress.setVisible(True)
        self._status_lbl.setText("Extrayendo subtítulos integrados...")

        self._worker = EmbeddedSubtitleWorker(
            media_path=self._current_media,
            track=track,
            save_srt_alongside=self._autosave_chk.isChecked(),
            bilingual_export=self._bilingual_chk.isChecked(),
            translator=self._engine.translator,
            parent=self,
        )
        self._worker.progress.connect(self._on_progress)
        self._worker.segment_ready.connect(self._on_segment_ready)
        self._worker.finished_job.connect(self._on_job_finished)
        self._worker.failed_job.connect(self._on_job_failed)
        self._worker.start()

    def _start_transcription(self) -> None:
        if not self._current_media or self._worker is not None:
            return

        self._segments.clear()
        self._pending_rows.clear()
        self._table.setRowCount(0)
        self._stack.setCurrentIndex(1)
        self._count_badge.setText("0 líneas")
        self._lang_badge.setVisible(False)
        self._set_export_enabled(False)

        options = TranscriptionOptions(
            media_path=self._current_media,
            model_size=self._model_combo.currentData(),
            source_language=self._lang_combo.currentData(),
            translate_to_spanish=self._translate_chk.isChecked(),
            save_srt_alongside=self._autosave_chk.isChecked(),
            bilingual_export=self._bilingual_chk.isChecked(),
        )

        self._start_btn.setEnabled(False)
        self._start_btn.setVisible(False)
        self._translate_embedded_btn.setEnabled(False)
        self._cancel_btn.setVisible(True)
        self._progress.setValue(0)
        self._progress.setVisible(True)
        self._status_lbl.setText("Iniciando motor Whisper...")

        self._worker = TranscriptionWorker(self._engine, options, parent=self)
        self._worker.progress.connect(self._on_progress)
        self._worker.segment_ready.connect(self._on_segment_ready)
        self._worker.finished_job.connect(self._on_job_finished)
        self._worker.failed_job.connect(self._on_job_failed)
        self._worker.start()

    def _cancel_transcription(self) -> None:
        if self._worker:
            self._worker.cancel()
            self._status_lbl.setText("Cancelando...")
            self._cancel_btn.setEnabled(False)

    def _on_progress(self, pct: float, message: str) -> None:
        self._progress.setValue(int(pct))
        self._status_lbl.setText(message)

    def _on_segment_ready(self, seg: SubtitleSegment) -> None:
        self._segments.append(seg)
        self._pending_rows.append(seg)
        if not self._flush_timer.isActive():
            self._flush_timer.start()

    def _flush_pending_rows(self) -> None:
        if not self._pending_rows:
            return
        batch = self._pending_rows
        self._pending_rows = []

        self._updating_table = True
        self._table.setUpdatesEnabled(False)
        try:
            start_row = self._table.rowCount()
            self._table.setRowCount(start_row + len(batch))
            for offset, seg in enumerate(batch):
                row = start_row + offset
                seg_idx = seg.index - 1

                time_item = QTableWidgetItem(
                    f"{format_short_time(seg.start)} → {format_short_time(seg.end)}"
                )
                time_item.setFlags(time_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                time_item.setData(Qt.ItemDataRole.UserRole, seg_idx)
                self._table.setItem(row, 0, time_item)

                es_item = QTableWidgetItem(seg.text_es)
                es_item.setData(Qt.ItemDataRole.UserRole, seg_idx)
                self._table.setItem(row, 1, es_item)

                orig_item = QTableWidgetItem(seg.text_original)
                orig_item.setFlags(orig_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                orig_item.setData(Qt.ItemDataRole.UserRole, seg_idx)
                self._table.setItem(row, 2, orig_item)

            last = batch[-1]
            self._count_badge.setText(f"{len(self._segments)} líneas")
            if last.language and last.language != "auto":
                label = SUPPORTED_LANGUAGES.get(last.language, last.language.upper())
                self._lang_badge.setText(f"Detectado: {label}")
                self._lang_badge.setVisible(True)
        finally:
            self._table.setUpdatesEnabled(True)
            self._updating_table = False

    def _on_table_item_edited(self, item: QTableWidgetItem) -> None:
        if self._updating_table or item.column() != 1:
            return
        seg_idx = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(seg_idx, int) and 0 <= seg_idx < len(self._segments):
            self._segments[seg_idx].text_es = item.text().strip()

    def _on_job_finished(self, result: JobResult) -> None:
        self._flush_timer.stop()
        self._flush_pending_rows()
        self._table.resizeRowsToContents()
        self._reset_controls_after_job()
        self._last_saved_srt = result.saved_srt_path
        has_segs = len(self._segments) > 0
        self._set_export_enabled(has_segs)

        if result.failed_translations > 0:
            err_detail = result.translation_error or "Error de red o límite del servicio de traducción."
            self._status_lbl.setText(
                f"⚠ {result.failed_translations} línea(s) quedaron sin traducir: {err_detail[:80]}"
            )
            QMessageBox.warning(
                self,
                "Aviso de traducción",
                f"{result.failed_translations} línea(s) no pudieron traducirse al español y quedaron en su idioma original.\n\n"
                f"Motivo técnico:\n{err_detail[:400]}\n\n"
                "Verificá tu conexión a internet o revisá el log en:\n"
                "~/Library/Logs/BabelitoStudio/babelito.log",
            )
        elif result.saved_srt_path:
            self._status_lbl.setText(f"Listo. Guardado en: {result.saved_srt_path.name}")
        else:
            self._status_lbl.setText(f"Listo — {len(self._segments)} subtítulos generados.")

    def _on_job_failed(self, error_msg: str) -> None:
        self._flush_timer.stop()
        self._flush_pending_rows()
        self._reset_controls_after_job()
        has_segs = len(self._segments) > 0
        self._set_export_enabled(has_segs)
        self._status_lbl.setText(f"Detenido: {error_msg}")
        if "cancelada" not in error_msg.lower():
            QMessageBox.critical(self, __app_name__, f"Ocurrió un error al procesar el video:\n\n{error_msg}")

    def _reset_controls_after_job(self) -> None:
        self._worker = None
        self._cancel_btn.setVisible(False)
        self._cancel_btn.setEnabled(True)
        self._start_btn.setVisible(True)
        self._start_btn.setEnabled(self._current_media is not None)
        self._translate_embedded_btn.setEnabled(self._embedded_combo.count() > 0)

    def _set_export_enabled(self, enabled: bool) -> None:
        self._btn_export_srt.setEnabled(enabled)
        self._btn_export_vtt.setEnabled(enabled)
        self._btn_export_txt.setEnabled(enabled)
        self._btn_embed_video.setEnabled(enabled)
        self._btn_copy.setEnabled(enabled)

    def _toggle_original_column(self, visible: bool) -> None:
        self._table.setColumnHidden(2, not visible)

    def _filter_table(self, query: str) -> None:
        needle = query.strip().lower()
        for row in range(self._table.rowCount()):
            if not needle:
                self._table.setRowHidden(row, False)
                continue
            es = (self._table.item(row, 1).text() if self._table.item(row, 1) else "").lower()
            orig = (self._table.item(row, 2).text() if self._table.item(row, 2) else "").lower()
            self._table.setRowHidden(row, needle not in es and needle not in orig)

    def _export(self, fmt: str) -> None:
        if not self._segments or not self._current_media:
            return
        suggested = default_srt_path(self._current_media).with_suffix(f".{fmt}")
        filter_map = {
            "srt": "SubRip Subtitle (*.srt)",
            "vtt": "WebVTT Subtitle (*.vtt)",
            "txt": "Texto plano (*.txt)",
        }
        dest_str, _ = QFileDialog.getSaveFileName(
            self,
            f"Exportar subtítulos .{fmt.upper()}",
            str(suggested),
            filter_map[fmt],
        )
        if not dest_str:
            return
        dest = Path(dest_str)
        bilingual = self._bilingual_chk.isChecked()
        if fmt == "srt":
            export_srt(self._segments, dest, bilingual=bilingual)
            self._last_saved_srt = dest
        elif fmt == "vtt":
            export_vtt(self._segments, dest, bilingual=bilingual)
        else:
            export_txt(self._segments, dest, with_timestamps=True, bilingual=bilingual)
        self._status_lbl.setText(f"Exportado: {dest.name}")

    def _embed_into_video(self) -> None:
        if not self._segments or not self._current_media:
            return
        srt_path = default_srt_path(self._current_media)
        export_srt(self._segments, srt_path, bilingual=self._bilingual_chk.isChecked())
        self._last_saved_srt = srt_path

        try:
            out_path = mux_subtitle_into_video(
                video_path=self._current_media,
                srt_path=srt_path,
                replace_original=False,
            )
            self._status_lbl.setText(f"Subtítulo integrado en: {out_path.name}")
            QMessageBox.information(
                self,
                __app_name__,
                f"¡Listo! Se sumó la pista de subtítulos en español al video (sin recodificar):\n\n{out_path}",
            )
        except Exception as exc:
            QMessageBox.warning(
                self,
                __app_name__,
                f"No se pudo integrar el subtítulo en el video:\n\n{exc}\n\n"
                f"El archivo .srt quedó guardado igualmente en:\n{srt_path}",
            )

    def _copy_all(self) -> None:
        if not self._segments:
            return
        text = render_txt(
            self._segments,
            with_timestamps=False,
            bilingual=self._bilingual_chk.isChecked(),
        )
        QApplication.clipboard().setText(text)
        self._status_lbl.setText("Subtítulos copiados al portapapeles.")

    def _open_folder(self) -> None:
        target = self._last_saved_srt or self._current_media
        if not target:
            return
        folder = target.parent
        if sys.platform == "darwin":
            subprocess.Popen(["open", str(folder)])
        elif sys.platform == "win32":
            os.startfile(str(folder))  # type: ignore[attr-defined]
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def _start_vlc_bridge(self) -> None:
        try:
            self._vlc_server.start()
        except OSError:
            # Puerto ocupado (otra instancia ya está escuchando)
            pass

    def _install_vlc_plugin(self) -> None:
        try:
            dest = install_vlc_extension()
            QMessageBox.information(
                self,
                __app_name__,
                f"¡Complemento instalado en VLC!\n\nRuta: {dest}\n\n"
                "Reiniciá VLC Player y abrí:\nVer → Babelito Studio",
            )
            self._status_lbl.setText("Complemento VLC instalado. Reiniciá VLC → Ver → Babelito Studio.")
        except Exception as exc:
            QMessageBox.warning(
                self,
                __app_name__,
                f"No se pudo instalar el complemento de VLC:\n\n{exc}",
            )

    def _show_vlc_overlay(self) -> None:
        self._vlc_overlay.show()
        self._vlc_overlay.raise_()

    def closeEvent(self, event) -> None:
        if self._worker and self._worker.isRunning():
            self._worker.cancel()
            self._worker.wait(2000)
        self._vlc_overlay.close()
        self._vlc_engine.stop_session()
        self._vlc_server.stop()
        super().closeEvent(event)
