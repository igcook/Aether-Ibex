"""
PyWebView JS <-> Python bridge for IBEX // AETHER RK-2038.
Exposes JsApi methods on window.pywebview.api and pushes real-time events
to window.__IBEX_DISPATCH__ from the background state machine thread.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Optional

from backend.state_machine import IbexController
from backend.storage import PlannerStorage

logger = logging.getLogger(__name__)


def emit_to_frontend(window: Any, payload: dict[str, Any]) -> None:
    """Thread-safe push from Python to frontend window.__IBEX_DISPATCH__."""
    if window is None:
        return
    try:
        encoded = json.dumps(payload, ensure_ascii=False)
        window.evaluate_js(
            f"window.__IBEX_DISPATCH__ && window.__IBEX_DISPATCH__({encoded});"
        )
    except Exception as exc:
        logger.debug("emit_to_frontend skipped (%s): %s", payload.get("type"), exc)


class JsApi:
    """Methods exposed to frontend JS via window.pywebview.api.*"""

    def __init__(
        self,
        storage: PlannerStorage,
        controller: Optional[IbexController] = None,
        audio_stream: Any = None,
        wake_word: Any = None,
        stt_engine: Any = None,
    ) -> None:
        self._storage = storage
        self._controller = controller
        self._audio_stream = audio_stream
        self._wake_word = wake_word
        self._stt_engine = stt_engine

    def attach_runtime(
        self,
        controller: Optional[IbexController] = None,
        audio_stream: Any = None,
        wake_word: Any = None,
        stt_engine: Any = None,
    ) -> None:
        if controller is not None:
            self._controller = controller
        if audio_stream is not None:
            self._audio_stream = audio_stream
        if wake_word is not None:
            self._wake_word = wake_word
        if stt_engine is not None:
            self._stt_engine = stt_engine

    def get_initial_state(self) -> dict[str, Any]:
        doc = self._storage.load_all()
        wake_info = (
            self._wake_word.status_info()
            if self._wake_word is not None and hasattr(self._wake_word, "status_info")
            else {
                "modelKey": "initializing",
                "usingCustom": False,
                "tooltip": "Wake model: initializing...",
            }
        )
        stt_info = (
            self._stt_engine.status_info()
            if self._stt_engine is not None and hasattr(self._stt_engine, "status_info")
            else {"modelSize": "base.en", "device": "initializing", "computeType": ""}
        )
        audio_info = {
            "available": bool(getattr(self._audio_stream, "available", False)),
            "deviceName": str(getattr(self._audio_stream, "deviceName", getattr(self._audio_stream, "device_name", "Unavailable"))),
            "muted": bool(getattr(self._audio_stream, "muted", False)),
        }
        return {
            "ok": True,
            "entries": doc["entries"],
            "settings": doc["settings"],
            "wakeModel": wake_info,
            "stt": stt_info,
            "audio": audio_info,
        }

    def save_entries(self, entries: list[dict[str, Any]]) -> dict[str, Any]:
        saved = self._storage.save_entries(entries)
        return {"ok": True, "count": len(saved)}

    def save_settings(self, settings: dict[str, Any]) -> dict[str, Any]:
        saved = self._storage.save_settings(settings)
        return {"ok": True, "settings": saved}

    def save_state(self, payload_json: str) -> dict[str, Any]:
        """Backward-compatible helper for yearpulse.html's existing save_state hook."""
        try:
            data = json.loads(payload_json) if isinstance(payload_json, str) else payload_json
            if isinstance(data, dict):
                if isinstance(data.get("items"), list):
                    self._storage.save_entries(data["items"])
                settings = {
                    k: v
                    for k, v in data.items()
                    if k in ("atmosphere", "soundEnabled", "missionText", "layout")
                }
                if settings:
                    self._storage.save_settings(settings)
            return {"ok": True}
        except Exception as exc:
            logger.exception("save_state failed")
            return {"ok": False, "error": str(exc)}

    def trigger_ibex(self) -> dict[str, Any]:
        if self._controller is None:
            return {"ok": False, "error": "Ibex controller is still initializing."}
        self._controller.trigger_manual()
        return {"ok": True}

    def dismiss_ibex(self) -> dict[str, Any]:
        if self._controller is None:
            return {"ok": False, "error": "Ibex controller is not active."}
        self._controller.dismiss_manual()
        return {"ok": True}

    def on_speech_finished(self) -> dict[str, Any]:
        if self._controller is not None:
            self._controller.on_speech_finished()
        return {"ok": True}

    def toggle_mic_mute(self, muted: bool) -> dict[str, Any]:
        if self._audio_stream is not None:
            self._audio_stream.set_muted(bool(muted))
            return {"ok": True, "muted": self._audio_stream.muted}
        return {"ok": False, "muted": bool(muted)}
