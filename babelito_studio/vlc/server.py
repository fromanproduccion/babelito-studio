"""Servidor HTTP local para recibir comandos desde la extensión de VLC Player."""

from __future__ import annotations

import json
import logging
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable, Optional

from babelito_studio.vlc.realtime import RealtimeVlcEngine

logger = logging.getLogger(__name__)

DEFAULT_VLC_HOST = "127.0.0.1"
DEFAULT_VLC_PORT = 8765


class VlcBridgeServer:
    """Escucha en 127.0.0.1:8765 las peticiones de `babelito_studio.lua`."""

    def __init__(
        self,
        engine: RealtimeVlcEngine,
        host: str = DEFAULT_VLC_HOST,
        port: int = DEFAULT_VLC_PORT,
        on_start_callback: Optional[Callable[[], None]] = None,
    ) -> None:
        self.engine = engine
        self.host = host
        self.port = port
        self._on_start_callback = on_start_callback
        self._httpd: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        engine = self.engine
        on_start = self._on_start_callback

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args) -> None:  # noqa: A002
                logger.debug("VLC HTTP: " + format, *args)

            def _send_json(self, code: int, payload: dict) -> None:
                data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _read_form(self) -> dict[str, str]:
                length = int(self.headers.get("Content-Length", "0") or "0")
                if length <= 0:
                    return {}
                raw = self.rfile.read(length).decode("utf-8", errors="replace")
                parsed = urllib.parse.parse_qs(raw, keep_blank_values=True)
                return {k: v[0] for k, v in parsed.items() if v}

            def do_GET(self) -> None:  # noqa: N802
                if self.path.startswith("/api/health"):
                    self._send_json(200, {"ok": True, "service": "babelito-studio"})
                    return
                if self.path.startswith("/api/status"):
                    st = engine.get_status()
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            "running": st.running,
                            "paused": st.paused,
                            "subtitle_es": st.current_subtitle_es,
                            "subtitle_original": st.current_subtitle_original,
                            "status": st.status_message,
                            "cues": st.cues_count,
                        },
                    )
                    return
                self._send_json(404, {"ok": False, "error": "not_found"})

            def do_POST(self) -> None:  # noqa: N802
                params = self._read_form()
                if self.path.startswith("/api/start"):
                    uri = params.get("uri", "")
                    time_sec = float(params.get("time_sec", "0") or "0")
                    language = params.get("language", "auto")
                    model = params.get("model", "small")
                    paused = params.get("paused", "0") == "1"
                    save_srt = params.get("save_srt", "1") == "1"
                    engine.start_session(
                        uri=uri,
                        time_sec=time_sec,
                        language=language,
                        model_size=model,
                        paused=paused,
                        save_srt=save_srt,
                    )
                    if on_start:
                        on_start()
                    self._send_json(200, {"ok": True})
                    return

                if self.path.startswith("/api/sync"):
                    time_sec = float(params.get("time_sec", "0") or "0")
                    paused = params.get("paused", "0") == "1"
                    engine.sync(time_sec=time_sec, paused=paused)
                    self._send_json(200, {"ok": True})
                    return

                if self.path.startswith("/api/stop"):
                    engine.stop_session()
                    self._send_json(200, {"ok": True})
                    return

                self._send_json(404, {"ok": False, "error": "not_found"})

        self._httpd = ThreadingHTTPServer((self.host, self.port), Handler)
        self._thread = threading.Thread(
            target=self._httpd.serve_forever,
            name="vlc-http-server",
            daemon=True,
        )
        self._thread.start()
        logger.info("Servidor VLC activo en http://%s:%d", self.host, self.port)

    def stop(self) -> None:
        if self._httpd:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None
        self._thread = None
