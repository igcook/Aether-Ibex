"""
Local ONNX wake word ("Hey Ibex" with automatic fallback to "hey_jarvis")
and Silero VAD detector via openWakeWord.
"""

from __future__ import annotations

import logging
from typing import Any

import numpy as np

from config import CUSTOM_WAKE_MODEL, FALLBACK_WAKE_MODEL, VAD_THRESHOLD

logger = logging.getLogger(__name__)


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
        else:
            self.model_key = FALLBACK_WAKE_MODEL
            models = [FALLBACK_WAKE_MODEL]
            self.using_custom = False

        self.model = Model(
            wakeword_models=models,
            inference_framework="onnx",
            vad_threshold=VAD_THRESHOLD,
        )
        logger.info(
            "WakeWordEngine initialized (model=%s, custom=%s)",
            self.model_key,
            self.using_custom,
        )

    def predict_wake(self, frame_int16: np.ndarray) -> float:
        scores = self.model.predict(frame_int16)
        return float(max(scores.values())) if scores else 0.0

    def get_vad_score(self, frame_int16: np.ndarray) -> float:
        """
        Uses openWakeWord's bundled Silero VAD ONNX model directly.
        Compatible with both openWakeWord v0.6.0 (callable vad) and older predict_frame APIs.
        """
        vad = getattr(self.model, "vad", None)
        if vad is None:
            return 0.0
        if callable(vad):
            score = vad(frame_int16)
            return float(score) if score is not None else 0.0
        if hasattr(vad, "predict_frame"):
            vad.predict_frame(frame_int16)
            buf = getattr(vad, "prediction_buffer", None)
            if buf:
                return float(buf[-1])
        return 0.0

    def reset(self) -> None:
        self.model.reset()

    def status_info(self) -> dict[str, Any]:
        if self.using_custom:
            tooltip = f"Wake model: custom [{self.model_key}]"
        else:
            tooltip = (
                f"Wake model: fallback [{self.model_key}] — "
                "drop hey_ibex.onnx in assets/models/"
            )
        return {
            "modelKey": self.model_key,
            "usingCustom": self.using_custom,
            "tooltip": tooltip,
        }
