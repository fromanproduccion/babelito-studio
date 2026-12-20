"""Overlay flotante estilo YouTube en PySide6 para subtítulos en vivo sobre VLC."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from babelito_studio.vlc.realtime import RealtimeVlcEngine


class YoutubeSubtitleOverlay(QWidget):
    """Pastilla flotante translúcida y arrastrable sobre VLC Player."""

    def __init__(self, engine: RealtimeVlcEngine, parent=None) -> None:
        super().__init__(parent)
        self._engine = engine
        self._font_size = 24
        self._bilingual = False
        self._drag_offset: Optional[QPoint] = None

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setWindowTitle("Babelito Studio — Overlay VLC")

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 6, 10, 10)
        root.setSpacing(6)
        root.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # Barra superior compacta de controles
        bar = QFrame()
        bar.setStyleSheet(
            "QFrame { background-color: rgba(24, 26, 31, 215); border-radius: 10px; "
            "border: 1px solid rgba(255, 255, 255, 30); }"
        )
        bar_layout = QHBoxLayout(bar)
        bar_layout.setContentsMargins(10, 4, 8, 4)
        bar_layout.setSpacing(6)

        title = QLabel("⠿ Babelito Live")
        title.setStyleSheet("color: #6BB4FF; font-weight: 700; font-size: 11px; border: none; background: transparent;")
        bar_layout.addWidget(title)

        self._status_lbl = QLabel("Esperando VLC...")
        self._status_lbl.setStyleSheet("color: #CBD2DE; font-size: 11px; border: none; background: transparent;")
        bar_layout.addWidget(self._status_lbl)

        btn_style = (
            "QPushButton { background-color: rgba(255,255,255,22); color: #FFFFFF; border: none; "
            "border-radius: 6px; padding: 2px 7px; font-size: 11px; font-weight: 600; }"
            "QPushButton:hover { background-color: rgba(255,255,255,48); }"
        )

        for label, cb in (
            ("-1s", lambda: self._engine.nudge_time(-1.0)),
            ("+1s", lambda: self._engine.nudge_time(1.0)),
            ("A-", lambda: self._change_font(-2)),
            ("A+", lambda: self._change_font(2)),
        ):
            btn = QPushButton(label)
            btn.setStyleSheet(btn_style)
            btn.clicked.connect(cb)
            bar_layout.addWidget(btn)

        self._bi_btn = QPushButton("Solo ES")
        self._bi_btn.setStyleSheet(btn_style)
        self._bi_btn.clicked.connect(self._toggle_bilingual)
        bar_layout.addWidget(self._bi_btn)

        close_btn = QPushButton("✕")
        close_btn.setStyleSheet(btn_style)
        close_btn.clicked.connect(self.hide)
        bar_layout.addWidget(close_btn)

        root.addWidget(bar, alignment=Qt.AlignmentFlag.AlignCenter)

        # Pastilla estilo YouTube
        self._pill = QFrame()
        self._pill.setStyleSheet(
            "QFrame { background-color: rgba(12, 12, 14, 210); border-radius: 10px; }"
        )
        pill_layout = QVBoxLayout(self._pill)
        pill_layout.setContentsMargins(20, 10, 20, 10)
        pill_layout.setSpacing(4)

        self._sub_es = QLabel("Abrí un video en VLC → Ver → Babelito Studio → Iniciar")
        self._sub_es.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._sub_es.setWordWrap(True)
        pill_layout.addWidget(self._sub_es)

        self._sub_orig = QLabel("")
        self._sub_orig.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._sub_orig.setWordWrap(True)
        self._sub_orig.setVisible(False)
        pill_layout.addWidget(self._sub_orig)

        self._apply_font()

        root.addWidget(self._pill, alignment=Qt.AlignmentFlag.AlignCenter)

        self.resize(880, 145)
        self._reposition_bottom_center()

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._refresh)
        self._timer.start(120)

    def _reposition_bottom_center(self) -> None:
        screen = QApplication.primaryScreen()
        if not screen:
            return
        geo = screen.availableGeometry()
        w = min(940, int(geo.width() * 0.80))
        self.resize(w, 150)
        x = geo.x() + (geo.width() - w) // 2
        y = geo.y() + geo.height() - 185
        self.move(x, y)

    def _apply_font(self) -> None:
        self._sub_es.setStyleSheet(
            f"color: #FFFFFF; font-size: {self._font_size}px; font-weight: 700; "
            "border: none; background: transparent;"
        )
        orig_sz = max(12, self._font_size - 7)
        self._sub_orig.setStyleSheet(
            f"color: #D4DAE3; font-size: {orig_sz}px; font-weight: 500; "
            "border: none; background: transparent;"
        )

    def _change_font(self, delta: int) -> None:
        self._font_size = max(14, min(46, self._font_size + delta))
        self._apply_font()

    def _toggle_bilingual(self) -> None:
        self._bilingual = not self._bilingual
        self._bi_btn.setText("ES+Orig" if self._bilingual else "Solo ES")
        self._sub_orig.setVisible(self._bilingual and bool(self._sub_orig.text()))

    def _refresh(self) -> None:
        st = self._engine.get_status()
        self._status_lbl.setText(st.status_message[:55])

        if st.current_subtitle_es:
            self._sub_es.setText(st.current_subtitle_es)
            self._pill.setVisible(True)
        elif st.running and st.cues_count > 0:
            self._sub_es.setText("")
            self._pill.setVisible(False)
        elif st.running:
            self._sub_es.setText(st.status_message)
            self._pill.setVisible(True)
        else:
            self._sub_es.setText("Abrí un video en VLC → Ver → Babelito Studio → Iniciar")
            self._pill.setVisible(True)

        if self._bilingual and st.current_subtitle_original:
            self._sub_orig.setText(st.current_subtitle_original)
            self._sub_orig.setVisible(True)
        else:
            self._sub_orig.setVisible(False)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._drag_offset = None
