"""
Entry point for IBEX // AETHER RK-2038 native desktop application.
Launches Edge WebView2 via pywebview with a local HTTP WSGI static server
serving frontend/ at / and assets/ at /assets/, and boots the offline voice pipeline.
"""

from __future__ import annotations

import logging
import mimetypes
import os
import sys
import threading
from pathlib import Path
from typing import Callable, Iterable
from urllib.parse import unquote

from backend.audio_io import AudioCaptureStream
from backend.bridge import JsApi, emit_to_frontend
from backend.state_machine import IbexController
from backend.storage import PlannerStorage
from config import APPDATA_DIR, ASSETS_DIR, FRONTEND_DIR

# Prevent crashes in pythonw.exe / PyInstaller --windowed when libraries write to stdout/stderr
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

_log_handlers: list[logging.Handler] = [
    logging.FileHandler(APPDATA_DIR / "ibex.log", encoding="utf-8")
]
if getattr(sys.stderr, "isatty", lambda: False)():
    _log_handlers.append(logging.StreamHandler(sys.stderr))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=_log_handlers,
)
logger = logging.getLogger("ibex.main")

# Ensure exact MIME types for ES modules, WebGL assets, and WAV audio
mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("application/javascript", ".mjs")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("audio/wav", ".wav")
mimetypes.add_type("model/gltf-binary", ".glb")
mimetypes.add_type("image/svg+xml", ".svg")


def create_static_wsgi_app(
    frontend_dir: Path = FRONTEND_DIR,
    assets_dir: Path = ASSETS_DIR,
) -> Callable:
    """
    Minimal zero-dependency WSGI static server for pywebview's built-in HTTP server.
    Routes:
      /               -> frontend/index.html
      /assets/<path>  -> assets/<path>
      /<path>         -> frontend/<path>
    """
    frontend_root = frontend_dir.resolve()
    assets_root = assets_dir.resolve()

    def app(environ: dict, start_response: Callable) -> Iterable[bytes]:
        raw_path = unquote(environ.get("PATH_INFO", "/") or "/")
        rel = raw_path.lstrip("/")

        if rel == "" or rel == "index.html":
            target = frontend_root / "index.html"
            root = frontend_root
        elif rel == "assets/models/manifest.json":
            import json as _json

            payload = _json.dumps(
                {"hasCustomBust": (assets_root / "models" / "ibex_bust.glb").is_file()}
            ).encode("utf-8")
            start_response(
                "200 OK",
                [
                    ("Content-Type", "application/json; charset=utf-8"),
                    ("Content-Length", str(len(payload))),
                    ("Cache-Control", "no-cache"),
                ],
            )
            return [payload]
        elif rel.startswith("assets/"):
            target = (assets_root / rel[len("assets/"):]).resolve()
            root = assets_root
        else:
            target = (frontend_root / rel).resolve()
            root = frontend_root

        # Prevent path traversal outside root
        try:
            target.relative_to(root)
        except ValueError:
            start_response("403 Forbidden", [("Content-Type", "text/plain; charset=utf-8")])
            return [b"Forbidden"]

        if not target.is_file():
            start_response("404 Not Found", [("Content-Type", "text/plain; charset=utf-8")])
            return [b"Not Found"]

        content_type, _ = mimetypes.guess_type(str(target))
        if not content_type:
            content_type = "application/octet-stream"
        if content_type.startswith("text/") or content_type == "application/javascript":
            content_type = f"{content_type}; charset=utf-8"

        data = target.read_bytes()
        headers = [
            ("Content-Type", content_type),
            ("Content-Length", str(len(data))),
            ("Cache-Control", "no-cache"),
        ]
        start_response("200 OK", headers)
        return [data]

    return app


def main() -> None:
    import webview

    storage = PlannerStorage()
    api = JsApi(storage=storage)

    runtime: dict[str, object] = {
        "audio_stream": None,
        "controller": None,
        "window": None,
    }

    def emit(payload: dict) -> None:
        emit_to_frontend(runtime["window"], payload)

    def init_voice_pipeline() -> None:
        """Initialize audio capture, openWakeWord, faster-whisper, and state machine off the UI thread."""
        audio_stream = AudioCaptureStream()
        audio_stream.start()
        runtime["audio_stream"] = audio_stream

        wake_word = None
        try:
            from backend.wake_word import WakeWordEngine

            wake_word = WakeWordEngine()
        except Exception as exc:
            logger.warning("WakeWordEngine unavailable (%s); push-to-talk still enabled.", exc)

        stt_engine = None
        try:
            from backend.stt_engine import STTEngine

            stt_engine = STTEngine()
        except Exception as exc:
            logger.warning("STTEngine unavailable (%s); voice transcription disabled.", exc)

        controller = IbexController(
            storage=storage,
            wake_word=wake_word,
            stt_engine=stt_engine,
            emit_fn=emit,
            audio_stream=audio_stream,
        )
        runtime["controller"] = controller
        api.attach_runtime(
            controller=controller,
            audio_stream=audio_stream,
            wake_word=wake_word,
            stt_engine=stt_engine,
        )
        controller.start()

        # Notify frontend that runtime models/audio are ready
        emit(
            {
                "type": "IBEX_RUNTIME_READY",
                "wakeModel": wake_word.status_info() if wake_word else {
                    "modelKey": "manual_only",
                    "usingCustom": False,
                    "tooltip": "Wake model unavailable — use IBEX button or Ctrl+Shift+I",
                },
                "audioAvailable": audio_stream.available,
                "deviceName": audio_stream.device_name,
            }
        )

    def on_closed() -> None:
        logger.info("Window closed; shutting down Ibex voice pipeline...")
        ctrl = runtime.get("controller")
        if isinstance(ctrl, IbexController):
            ctrl.stop()
        stream = runtime.get("audio_stream")
        if isinstance(stream, AudioCaptureStream):
            stream.stop()

    wsgi_app = create_static_wsgi_app()
    window = webview.create_window(
        title="AETHER // RK-2038 — IBEX",
        url=wsgi_app,
        js_api=api,
        width=1440,
        height=900,
        min_size=(1100, 720),
        background_color="#eef6fc",
    )
    runtime["window"] = window
    window.events.closed += on_closed

    def on_loaded() -> None:
        threading.Thread(target=init_voice_pipeline, name="IbexInit", daemon=True).start()

    window.events.loaded += on_loaded

    gui_backend = "edgechromium" if sys.platform == "win32" else None
    webview.start(gui=gui_backend, http_server=True, debug=False)


if __name__ == "__main__":
    main()
