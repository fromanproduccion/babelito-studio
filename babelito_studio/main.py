"""Punto de entrada de Babelito Studio."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from babelito_studio import __app_name__
from babelito_studio.ui.main_window import MainWindow
from babelito_studio.ui.styles import DARK_QSS


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(__app_name__)
    app.setStyleSheet(DARK_QSS)

    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
