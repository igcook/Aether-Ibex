"""
Offline Speech-to-Text engine using faster-whisper with automatic CUDA/CPU selection
and automatic fallback to CPU int8 if CUDA runtime DLLs (e.g. cublas64_12.dll) are missing.
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path
from typing import Any

import numpy as np

from config import WHISPER_MODEL_SIZE

logger = logging.getLogger(__name__)


def _register_windows_nvidia_dll_dirs() -> None:
    """Add pip-installed nvidia/cublas and nvidia/cudnn bin dirs to DLL search path on Windows."""
    if sys.platform != "win32" or not hasattr(os, "add_dll_directory"):
        return
    for site_dir in sys.path:
        base = Path(site_dir) / "nvidia"
        if not base.is_dir():
            continue
        for sub in ("cublas/bin", "cudnn/bin", "cuda_runtime/bin"):
            dll_dir = base / sub
            if dll_dir.is_dir():
                try:
                    os.add_dll_directory(str(dll_dir))
                except OSError:
                    pass


class STTEngine:
    """faster-whisper wrapper (auto CUDA float16 with automatic CPU int8 fallback)."""

    def __init__(self, model_size: str = WHISPER_MODEL_SIZE) -> None:
        import ctranslate2
        from faster_whisper import WhisperModel

        self._WhisperModel = WhisperModel
        self.model_size = model_size
        _register_windows_nvidia_dll_dirs()

        use_cuda = ctranslate2.get_cuda_device_count() > 0
        if use_cuda:
            try:
                self._load_model("cuda", "float16")
                # Verify CUDA runtime DLLs (cublas64_12.dll / cudnn) actually load
                self._verify_inference()
                return
            except Exception as exc:
                logger.warning(
                    "CUDA inference unavailable (%s); falling back to CPU (int8).",
                    exc,
                )

        self._load_model("cpu", "int8")

    def _load_model(self, device: str, compute_type: str) -> None:
        self.device = device
        self.compute_type = compute_type
        logger.info(
            "Loading faster-whisper model '%s' on %s (%s)...",
            self.model_size,
            self.device,
            self.compute_type,
        )
        self.model = self._WhisperModel(
            self.model_size,
            device=self.device,
            compute_type=self.compute_type,
        )

    def _verify_inference(self) -> None:
        """Run a tiny 0.2s silent forward pass to catch missing CUDA DLLs eagerly."""
        dummy = np.zeros(3200, dtype=np.float32)
        segments, _ = self.model.transcribe(
            dummy,
            language="en",
            beam_size=1,
            vad_filter=False,
            condition_on_previous_text=False,
        )
        for _ in segments:
            pass

    def _run_transcribe(self, audio_f32: np.ndarray) -> str:
        segments, _ = self.model.transcribe(
            audio_f32,
            language="en",
            beam_size=1,
            vad_filter=True,
            condition_on_previous_text=False,
        )
        return " ".join(seg.text.strip() for seg in segments).strip()

    def transcribe(self, audio_f32: np.ndarray) -> str:
        try:
            return self._run_transcribe(audio_f32)
        except RuntimeError as exc:
            if self.device == "cuda":
                logger.warning(
                    "CUDA transcription failed (%s); switching to CPU (int8) and retrying.",
                    exc,
                )
                self._load_model("cpu", "int8")
                return self._run_transcribe(audio_f32)
            raise

    def status_info(self) -> dict[str, Any]:
        return {
            "modelSize": self.model_size,
            "device": self.device,
            "computeType": self.compute_type,
        }
