"""
Offline Speech-to-Text engine using faster-whisper with automatic CUDA/CPU selection.
"""

from __future__ import annotations

import logging
from typing import Any

import numpy as np

from config import WHISPER_MODEL_SIZE

logger = logging.getLogger(__name__)


class STTEngine:
    """faster-whisper wrapper (auto CUDA float16 / CPU int8)."""

    def __init__(self, model_size: str = WHISPER_MODEL_SIZE) -> None:
        import ctranslate2
        from faster_whisper import WhisperModel

        self.model_size = model_size
        use_cuda = ctranslate2.get_cuda_device_count() > 0
        self.device = "cuda" if use_cuda else "cpu"
        self.compute_type = "float16" if use_cuda else "int8"

        logger.info(
            "Loading faster-whisper model '%s' on %s (%s)...",
            self.model_size,
            self.device,
            self.compute_type,
        )
        self.model = WhisperModel(
            self.model_size,
            device=self.device,
            compute_type=self.compute_type,
        )

    def transcribe(self, audio_f32: np.ndarray) -> str:
        segments, _ = self.model.transcribe(
            audio_f32,
            language="en",
            beam_size=1,
            vad_filter=True,
            condition_on_previous_text=False,
        )
        return " ".join(seg.text.strip() for seg in segments).strip()

    def status_info(self) -> dict[str, Any]:
        return {
            "modelSize": self.model_size,
            "device": self.device,
            "computeType": self.compute_type,
        }
