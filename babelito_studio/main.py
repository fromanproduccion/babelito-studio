"""Punto de entrada de Babelito Studio."""

from __future__ import annotations

import os
import sys


def _configure_ssl_certs() -> None:
    """Configura certificados CA de certifi para evitar fallos SSL en macOS empaquetado."""
    try:
        import certifi

        ca_path = certifi.where()
        os.environ.setdefault("SSL_CERT_FILE", ca_path)
        os.environ.setdefault("REQUESTS_CA_BUNDLE", ca_path)
    except Exception:
        pass


def main() -> int:
    _configure_ssl_certs()

    from PySide6.QtWidgets import QApplication

    from babelito_studio import __app_name__
    from babelito_studio.ui.main_window import MainWindow
    from babelito_studio.ui.styles import DARK_QSS

    app = QApplication(sys.argv)
    app.setApplicationName(__app_name__)
    app.setStyleSheet(DARK_QSS)

    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
