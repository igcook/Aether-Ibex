"""
Local ONNX wake word ("Hey Ibex") and Silero VAD detector via openWakeWord.

When assets/models/hey_ibex.onnx is present, openWakeWord runs that custom ONNX
wake-word model directly. When it is not present yet, openWakeWord still provides
Silero VAD while IbexController uses a local Whisper "Hey Ibex" wake-phrase check
(never waking on "Hey Jarvis").
"""

from __future__ import annotations

import logging
from typing import Any

import numpy as np

from config import CUSTOM_WAKE_MODEL, FALLBACK_WAKE_MODEL, VAD_THRESHOLD

logger = logging.getLogger(__name__)


def _extract_scalar_score(value: Any) -> float:
    """Safely extract a single float score from a scalar, numpy array, or sequence."""
    if value is None:
        return 0.0
    if isinstance(value, (int, float, np.floating, np.integer)):
        return float(value)
    try:
        arr = np.asarray(value, dtype=np.float32)
        if arr.size == 0:
            return 0.0
        return float(np.max(arr))
    except Exception:
        return 0.0


class WakeWordEngine:
    """Wraps openWakeWord ONNX wake-word model + bundled Silero VAD."""

    def __init__(self) -> None:
        import openwakeword
        from openwakeword.model import Model

        try:
            openwakeword.utils.download_models()
        except Exception as exc:
            logger.debug("openwakeword.utils.download_models skipped/failed: %s", exc)

        if CUSTOM_WAKE_MODEL.exists():
            self.model_key = CUSTOM_WAKE_MODEL.stem
            models = [str(CUSTOM_WAKE_MODEL)]
            self.using_custom = True
            self.enable_stt_wake_fallback = False
        else:
            # Load bundled model solely to initialize Silero VAD; do NOT trigger on hey_jarvis.
            self.model_key = "hey_ibex (local Whisper)"
            models = [FALLBACK_WAKE_MODEL]
            self.using_custom = False
            self.enable_stt_wake_fallback = True

        self.model = Model(
            wakeword_models=models,
            inference_framework="onnx",
            vad_threshold=VAD_THRESHOLD,
        )
        logger.info(
            "WakeWordEngine initialized (model=%s, custom=%s, stt_wake_fallback=%s)",
            self.model_key,
            self.using_custom,
            self.enable_stt_wake_fallback,
        )

    def predict_wake(self, frame_int16: np.ndarray) -> float:
        if not self.using_custom:
            return 0.0
        try:
            scores = self.model.predict(frame_int16)
            return float(max(scores.values())) if scores else 0.0
        except Exception as exc:
            logger.debug("predict_wake error: %s", exc)
            return 0.0

    def get_vad_score(self, frame_int16: np.ndarray) -> float:
        """
        Uses openWakeWord's bundled Silero VAD ONNX model directly.
        Safely handles both scalar and array return types across openWakeWord versions.
        """
        vad = getattr(self.model, "vad", None)
        if vad is None:
            return 0.0
        try:
            if callable(vad):
                return _extract_scalar_score(vad(frame_int16))
            if hasattr(vad, "predict_frame"):
                vad.predict_frame(frame_int16)
                buf = getattr(vad, "prediction_buffer", None)
                if buf:
                    return _extract_scalar_score(buf[-1])
        except Exception as exc:
            logger.debug("Silero VAD error (falling back to RMS): %s", exc)
        return 0.0

    def reset(self) -> None:
        try:
            self.model.reset()
        except Exception:
            pass

    def status_info(self) -> dict[str, Any]:
        if self.using_custom:
            tooltip = f"Wake word: 'Hey Ibex' (custom ONNX [{self.model_key}])"
        else:
            tooltip = "Wake word: 'Hey Ibex' (local VAD + Whisper) — drop hey_ibex.onnx in assets/models/ for ONNX mode"
        return {
            "modelKey": self.model_key,
            "usingCustom": self.using_custom,
            "tooltip": tooltip,
        }
