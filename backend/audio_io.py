"""
Audio input capture for IBEX // AETHER RK-2038.
Captures 16 kHz mono int16 audio in 1280-sample (80 ms) frames via sounddevice
and pushes them to a bounded queue for the state machine thread.
"""

from __future__ import annotations

import logging
import queue
import threading
from typing import Optional

import numpy as np

from config import CHANNELS, FRAME_SAMPLES, SAMPLE_RATE

logger = logging.getLogger(__name__)


class AudioCaptureStream:
    """sounddevice 16kHz mono int16 microphone stream with mute support."""

    def __init__(
        self,
        sample_rate: int = SAMPLE_RATE,
        channels: int = CHANNELS,
        frame_samples: int = FRAME_SAMPLES,
        max_queue_frames: int = 64,
    ) -> None:
        self.sample_rate = sample_rate
        self.channels = channels
        self.frame_samples = frame_samples
        self.frame_queue: queue.Queue[np.ndarray] = queue.Queue(maxsize=max_queue_frames)
        self._muted = False
        self._lock = threading.Lock()
        self._stream = None
        self.available = False
        self.device_name = "Unavailable"

    @property
    def muted(self) -> bool:
        return self._muted

    def set_muted(self, muted: bool) -> None:
        self._muted = bool(muted)

    def _callback(self, indata: np.ndarray, frames: int, time_info, status) -> None:
        if status:
            logger.debug("Audio input status: %s", status)
        if self._muted:
            frame = np.zeros(self.frame_samples, dtype=np.int16)
        else:
            frame = np.asarray(indata[:, 0] if indata.ndim > 1 else indata, dtype=np.int16).copy()
            if len(frame) != self.frame_samples:
                padded = np.zeros(self.frame_samples, dtype=np.int16)
                n = min(len(frame), self.frame_samples)
                padded[:n] = frame[:n]
                frame = padded

        try:
            self.frame_queue.put_nowait(frame)
        except queue.Full:
            try:
                self.frame_queue.get_nowait()
                self.frame_queue.put_nowait(frame)
            except queue.Empty:
                pass

    def start(self) -> bool:
        """Start the PortAudio input stream. Returns False if no mic is available."""
        with self._lock:
            if self._stream is not None:
                return True
            try:
                import sounddevice as sd

                default_dev = sd.query_devices(kind="input")
                self.device_name = str(default_dev.get("name", "Default Microphone"))
                self._stream = sd.InputStream(
                    samplerate=self.sample_rate,
                    channels=self.channels,
                    dtype="int16",
                    blocksize=self.frame_samples,
                    callback=self._callback,
                )
                self._stream.start()
                self.available = True
                logger.info("AudioCaptureStream started on device: %s", self.device_name)
                return True
            except Exception as exc:
                logger.warning("Microphone unavailable (%s); running without live mic.", exc)
                self._stream = None
                self.available = False
                self.device_name = "No Microphone Detected"
                return False

    def read_frame(self, timeout: float = 0.1) -> Optional[np.ndarray]:
        """Read the next 80ms int16 frame, or return None on timeout."""
        try:
            return self.frame_queue.get(timeout=timeout)
        except queue.Empty:
            return None

    def stop(self) -> None:
        with self._lock:
            if self._stream is not None:
                try:
                    self._stream.stop()
                    self._stream.close()
                except Exception as exc:
                    logger.debug("Error closing audio stream: %s", exc)
                finally:
                    self._stream = None
                    self.available = False
