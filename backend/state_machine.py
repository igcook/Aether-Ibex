"""
Strict 4-state deterministic voice assistant controller for IBEX // AETHER RK-2038.

States:
  STANDBY -> MATERIALIZE -> ACTIVE_WINDOW -> DEMATERIALIZE -> STANDBY

Features:
  - Echo Lockout during greeting and "Complete." playback + 250ms acoustic tail
  - Watchdog timeout (6.5s) so Echo Lockout can never deadlock
  - Rolling 10.0s active command window with pause-during-speech and full reset on command completion
  - Pre-speech circular buffer (480ms) so first syllable is never clipped
  - Hybrid Silero VAD + RMS energy speech detection so quiet/varied Windows mics always capture reliably
  - Local "Hey Ibex" wake-phrase detection via VAD + faster-whisper when hey_ibex.onnx is not present
  - Zero-LLM command execution via backend/command_parser.py + backend/storage.py
"""

from __future__ import annotations

from collections import deque
from datetime import datetime
import logging
import re
import threading
import time
from typing import Any, Callable, Optional

import numpy as np

from backend.command_parser import parse_command
from backend.storage import PlannerStorage
from config import (
    ACTIVE_TIMEOUT_SEC,
    ECHO_TAIL_SEC,
    FRAME_SAMPLES,
    MAX_UTTERANCE_SEC,
    PRE_SPEECH_FRAMES,
    SILENCE_END_FRAMES,
    SPEECH_START_FRAMES,
    SPEECH_WATCHDOG_SEC,
    VAD_THRESHOLD,
    WAKE_COOLDOWN_SEC,
    WAKE_THRESHOLD,
)

logger = logging.getLogger(__name__)

# Matches "Hey Ibex" and common Whisper phonetic transcriptions
HEY_IBEX_RE = re.compile(
    r"\b(?:(?:hey|hi|okay|ok|yo)\s+)?(?:ibex|i\s*bex|ivex|eye\s*bex|ibix|ibeks|ibek|aybex|eyebex)\b",
    re.IGNORECASE,
)

# RMS energy threshold (normalized 0.0..1.0) for fallback speech activity detection
RMS_SPEECH_THRESHOLD = 0.015
STANDBY_SILENCE_END_FRAMES = 5   # 400 ms silence ends a short wake-phrase check
STANDBY_MAX_UTTERANCE_SEC = 2.6  # Max length of a wake-phrase clip


def select_greeting(now_dt: datetime) -> tuple[str, str]:
    """Return (audio_key, caption_text) based on local system clock hour."""
    hour = now_dt.hour
    if 5 <= hour < 12:
        return "greet_morning", "Good morning. How can I help?"
    if 12 <= hour < 18:
        return "greet_afternoon", "Good afternoon. How can I help?"
    return "greet_evening", "Good evening. How can I help?"


def compute_frame_rms(frame_int16: np.ndarray) -> float:
    """Compute normalized RMS amplitude (0.0..1.0) of a 16-bit PCM frame."""
    if frame_int16 is None or frame_int16.size == 0:
        return 0.0
    f32 = frame_int16.astype(np.float32) / 32768.0
    return float(np.sqrt(np.mean(f32 * f32)))


class IbexController:
    """
    4-state Ibex orchestrator.
    Can be run continuously on a daemon thread via start()/stop(), or driven
    frame-by-frame deterministically via process_frame(frame, now=...) in tests.
    """

    STANDBY = "STANDBY"
    MATERIALIZE = "MATERIALIZE"
    ACTIVE_WINDOW = "ACTIVE_WINDOW"
    DEMATERIALIZE = "DEMATERIALIZE"

    def __init__(
        self,
        storage: PlannerStorage,
        wake_word: Any,
        stt_engine: Any,
        emit_fn: Callable[[dict[str, Any]], None],
        audio_stream: Any = None,
        monotonic_fn: Callable[[], float] = time.monotonic,
        wall_clock_fn: Callable[[], datetime] = datetime.now,
    ) -> None:
        self.storage = storage
        self.wake_word = wake_word
        self.stt_engine = stt_engine
        self.emit = emit_fn
        self.audio_stream = audio_stream
        self._monotonic = monotonic_fn
        self._wall_clock = wall_clock_fn

        self.state: str = self.STANDBY
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

        # Pending manual triggers/dismissals/speech-end signals
        self._manual_trigger = False
        self._manual_dismiss = False
        self._speech_finished_flag = False

        # Timing & lockout state
        self.cooldown_until: float = 0.0
        self.awaiting_tts_end: bool = False
        self.tts_watchdog_deadline: Optional[float] = None
        self.echo_tail_until: Optional[float] = None
        self.idle_deadline: Optional[float] = None
        self._saved_remaining_sec: float = ACTIVE_TIMEOUT_SEC

        # Active utterance capture state
        self.in_speech: bool = False
        self.speech_streak: int = 0
        self.silence_streak: int = 0
        self.pre_buffer: deque[np.ndarray] = deque(maxlen=PRE_SPEECH_FRAMES)
        self.utterance_frames: list[np.ndarray] = []

        # Standby "Hey Ibex" STT wake-phrase capture state
        self._standby_in_speech: bool = False
        self._standby_speech_streak: int = 0
        self._standby_silence_streak: int = 0
        self._standby_pre_buffer: deque[np.ndarray] = deque(maxlen=PRE_SPEECH_FRAMES)
        self._standby_frames: list[np.ndarray] = []

    # ------------------------------------------------------------------
    # External triggers (called from JsApi / UI thread)
    # ------------------------------------------------------------------
    def trigger_manual(self) -> None:
        with self._lock:
            self._manual_trigger = True

    def dismiss_manual(self) -> None:
        with self._lock:
            self._manual_dismiss = True

    def on_speech_finished(self) -> None:
        with self._lock:
            self._speech_finished_flag = True

    # ------------------------------------------------------------------
    # Thread lifecycle
    # ------------------------------------------------------------------
    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_loop, name="IbexStateMachine", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def _run_loop(self) -> None:
        silent_frame = np.zeros(FRAME_SAMPLES, dtype=np.int16)
        while not self._stop_event.is_set():
            frame = None
            if self.audio_stream is not None and getattr(self.audio_stream, "available", False):
                frame = self.audio_stream.read_frame(timeout=0.08)
            else:
                time.sleep(0.08)

            if frame is None:
                frame = silent_frame

            try:
                self.process_frame(frame)
            except Exception:
                logger.exception("Unhandled error in IbexController.process_frame")

    # ------------------------------------------------------------------
    # Speech activity helper (Silero VAD + RMS energy fallback)
    # ------------------------------------------------------------------
    def _get_speech_score(self, frame_int16: np.ndarray) -> float:
        vad_score = 0.0
        vad_available = False
        if self.wake_word is not None and hasattr(self.wake_word, "get_vad_score"):
            try:
                vad_score = float(self.wake_word.get_vad_score(frame_int16))
                vad_available = True
            except Exception as exc:
                logger.debug("get_vad_score failed: %s", exc)

        # When running with a real WakeWordEngine (or no wake_word at all),
        # assist with RMS energy so quiet/varied Windows microphones never fail to trigger.
        use_rms_assist = (
            self.wake_word is None
            or hasattr(self.wake_word, "enable_stt_wake_fallback")
            or not vad_available
        )
        if use_rms_assist:
            rms = compute_frame_rms(frame_int16)
            if rms >= RMS_SPEECH_THRESHOLD:
                rms_score = min(1.0, 0.55 + (rms - RMS_SPEECH_THRESHOLD) * 8.0)
                return max(vad_score, rms_score)
        return vad_score

    def _reset_standby_capture(self) -> None:
        self._standby_in_speech = False
        self._standby_speech_streak = 0
        self._standby_silence_streak = 0
        self._standby_pre_buffer.clear()
        self._standby_frames.clear()

    def _check_standby_stt_wake(self, frame_int16: np.ndarray, now: float) -> bool:
        """
        Lightweight local "Hey Ibex" wake-phrase detector used when hey_ibex.onnx
        is not present. Only calls faster-whisper after a short speech burst ends.
        """
        if self.stt_engine is None:
            return False

        speech_score = self._get_speech_score(frame_int16)
        if not self._standby_in_speech:
            self._standby_pre_buffer.append(frame_int16)
            if speech_score >= VAD_THRESHOLD:
                self._standby_speech_streak += 1
            else:
                self._standby_speech_streak = 0

            if self._standby_speech_streak >= SPEECH_START_FRAMES:
                self._standby_in_speech = True
                self._standby_frames = list(self._standby_pre_buffer)
                self._standby_silence_streak = 0
            return False

        self._standby_frames.append(frame_int16)
        if speech_score < VAD_THRESHOLD:
            self._standby_silence_streak += 1
        else:
            self._standby_silence_streak = 0

        clip_sec = len(self._standby_frames) * 0.08
        if self._standby_silence_streak >= STANDBY_SILENCE_END_FRAMES or clip_sec >= STANDBY_MAX_UTTERANCE_SEC:
            frames = list(self._standby_frames)
            self._reset_standby_capture()
            if len(frames) < SPEECH_START_FRAMES + 2:
                return False
            pcm = np.concatenate(frames).astype(np.float32) / 32768.0
            try:
                transcript = self.stt_engine.transcribe(pcm)
            except Exception as exc:
                logger.debug("Standby wake STT error: %s", exc)
                return False
            if transcript:
                logger.info("Standby heard: %r", transcript)
            if transcript and HEY_IBEX_RE.search(transcript):
                logger.info("Wake phrase matched ('Hey Ibex'): %r", transcript)
                return True
        return False

    # ------------------------------------------------------------------
    # State transition helpers
    # ------------------------------------------------------------------
    def _enter_materialize(self, now: float) -> None:
        if self.wake_word is not None:
            self.wake_word.reset()
        self._reset_standby_capture()
        self.state = self.MATERIALIZE
        self.awaiting_tts_end = True
        self.tts_watchdog_deadline = now + SPEECH_WATCHDOG_SEC
        self.echo_tail_until = None
        self.in_speech = False
        self.speech_streak = 0
        self.silence_streak = 0
        self.pre_buffer.clear()
        self.utterance_frames.clear()

        audio_key, caption = select_greeting(self._wall_clock())
        self.emit(
            {
                "type": "IBEX_STATE",
                "state": self.MATERIALIZE,
                "audioUrl": f"/assets/audio/{audio_key}.wav",
                "caption": caption,
            }
        )

    def _enter_active_window(self, now: float, timeout_sec: float = ACTIVE_TIMEOUT_SEC) -> None:
        self.state = self.ACTIVE_WINDOW
        self.awaiting_tts_end = False
        self.tts_watchdog_deadline = None
        self.echo_tail_until = None
        self.in_speech = False
        self.speech_streak = 0
        self.silence_streak = 0
        self.utterance_frames.clear()
        self.idle_deadline = now + timeout_sec

        deadline_epoch_ms = int((time.time() + timeout_sec) * 1000)
        self.emit(
            {
                "type": "IBEX_STATE",
                "state": self.ACTIVE_WINDOW,
                "timeoutSec": round(float(timeout_sec), 3),
                "deadlineEpochMs": deadline_epoch_ms,
            }
        )

    def _enter_dematerialize(self, now: float, reason: str) -> None:
        self.state = self.DEMATERIALIZE
        self.cooldown_until = now + WAKE_COOLDOWN_SEC
        if self.wake_word is not None:
            self.wake_word.reset()
        self._reset_standby_capture()

        self.awaiting_tts_end = False
        self.tts_watchdog_deadline = None
        self.echo_tail_until = None
        self.idle_deadline = None
        self.in_speech = False
        self.speech_streak = 0
        self.silence_streak = 0
        self.pre_buffer.clear()
        self.utterance_frames.clear()

        self.emit(
            {
                "type": "IBEX_STATE",
                "state": self.DEMATERIALIZE,
                "reason": reason,
            }
        )
        # Transition immediately back to STANDBY (cooldown prevents false retriggers)
        self.state = self.STANDBY

    def _engage_complete_speech(self, now: float) -> None:
        self.awaiting_tts_end = True
        self.tts_watchdog_deadline = now + SPEECH_WATCHDOG_SEC
        self.echo_tail_until = None
        self.idle_deadline = None
        self.in_speech = False
        self.speech_streak = 0
        self.silence_streak = 0
        self.utterance_frames.clear()
        self.emit(
            {
                "type": "IBEX_SPEAK",
                "audioUrl": "/assets/audio/complete.wav",
                "caption": "Complete.",
            }
        )

    def _finalize_utterance(self, now: float) -> None:
        self.emit({"type": "IBEX_SPEECH_STATUS", "status": "TRANSCRIBING"})

        frames = list(self.utterance_frames)
        self.utterance_frames.clear()
        self.in_speech = False
        self.speech_streak = 0
        self.silence_streak = 0

        if frames:
            pcm = np.concatenate(frames).astype(np.float32) / 32768.0
        else:
            pcm = np.zeros(0, dtype=np.float32)

        transcript = ""
        if self.stt_engine is not None and pcm.size > 0:
            try:
                transcript = self.stt_engine.transcribe(pcm)
            except Exception as exc:
                logger.exception("STT transcription failed: %s", exc)
                self.emit(
                    {
                        "type": "IBEX_FEEDBACK",
                        "level": "warn",
                        "transcript": "",
                        "message": "Speech engine error — please try again.",
                    }
                )
                self._enter_active_window(now, timeout_sec=ACTIVE_TIMEOUT_SEC)
                return

        logger.info("Active utterance transcript: %r", transcript)
        parsed = parse_command(transcript, now=self._wall_clock())
        logger.info("Parsed intent: %s (entry=%s)", parsed.intent, parsed.entry)

        if parsed.intent == "EMPTY":
            restored = max(self._saved_remaining_sec, 5.0)
            self._enter_active_window(now, timeout_sec=restored)
            return

        if parsed.intent == "SHUT_DOWN":
            self._enter_dematerialize(now, reason="user_command")
            return

        if parsed.intent == "ADD_ENTRY" and parsed.entry is not None:
            saved = self.storage.add_entry(parsed.entry)
            self.emit(
                {
                    "type": "IBEX_ADD_ENTRY",
                    "entry": saved,
                    "transcript": transcript,
                }
            )
            self._engage_complete_speech(now)
            return

        if parsed.intent == "COMPLETE_ENTRY":
            updated = self.storage.complete_entry(parsed.query, parsed.date)
            if updated is not None:
                self.emit(
                    {
                        "type": "IBEX_SYNC_ALL",
                        "entries": self.storage.load_entries(),
                        "transcript": transcript,
                    }
                )
                self._engage_complete_speech(now)
                return
            self.emit(
                {
                    "type": "IBEX_FEEDBACK",
                    "level": "warn",
                    "transcript": transcript,
                    "message": f"No matching entry found for '{parsed.query}'.",
                }
            )
            self._enter_active_window(now, timeout_sec=ACTIVE_TIMEOUT_SEC)
            return

        if parsed.intent == "DELETE_ENTRY":
            deleted = self.storage.delete_entry(parsed.query, parsed.date)
            if deleted is not None:
                self.emit(
                    {
                        "type": "IBEX_SYNC_ALL",
                        "entries": self.storage.load_entries(),
                        "transcript": transcript,
                    }
                )
                self._engage_complete_speech(now)
                return
            self.emit(
                {
                    "type": "IBEX_FEEDBACK",
                    "level": "warn",
                    "transcript": transcript,
                    "message": f"No matching entry found for '{parsed.query}'.",
                }
            )
            self._enter_active_window(now, timeout_sec=ACTIVE_TIMEOUT_SEC)
            return

        # UNKNOWN
        self.emit(
            {
                "type": "IBEX_FEEDBACK",
                "level": "warn",
                "transcript": transcript,
                "message": "Directive unclear. Try: 'Add [event] [day] at [time]'",
            }
        )
        self._enter_active_window(now, timeout_sec=ACTIVE_TIMEOUT_SEC)

    # ------------------------------------------------------------------
    # Single-frame deterministic step
    # ------------------------------------------------------------------
    def process_frame(self, frame_int16: np.ndarray, now: Optional[float] = None) -> str:
        """Process one 80ms int16 frame and return the resulting state."""
        t = self._monotonic() if now is None else now

        with self._lock:
            manual_trigger = self._manual_trigger
            self._manual_trigger = False
            manual_dismiss = self._manual_dismiss
            self._manual_dismiss = False
            speech_finished = self._speech_finished_flag
            self._speech_finished_flag = False

        # Manual dismiss works from MATERIALIZE or ACTIVE_WINDOW
        if manual_dismiss and self.state in (self.MATERIALIZE, self.ACTIVE_WINDOW):
            self._enter_dematerialize(t, reason="user_command")
            return self.state

        # 1. STANDBY
        if self.state == self.STANDBY:
            if manual_trigger:
                self._enter_materialize(t)
                return self.state

            if t < self.cooldown_until:
                return self.state

            score = 0.0
            if self.wake_word is not None:
                score = self.wake_word.predict_wake(frame_int16)

            if score >= WAKE_THRESHOLD:
                self._enter_materialize(t)
                return self.state

            # Local "Hey Ibex" wake-phrase fallback when custom hey_ibex.onnx is absent
            use_stt_wake = (
                self.wake_word is None
                or getattr(self.wake_word, "enable_stt_wake_fallback", False)
            )
            if use_stt_wake and self._check_standby_stt_wake(frame_int16, t):
                self._enter_materialize(t)
            return self.state

        # 2. MATERIALIZE (Echo Lockout during greeting + 250ms tail)
        if self.state == self.MATERIALIZE:
            if self.awaiting_tts_end:
                if speech_finished or (
                    self.tts_watchdog_deadline is not None and t >= self.tts_watchdog_deadline
                ):
                    self.awaiting_tts_end = False
                    self.tts_watchdog_deadline = None
                    self.echo_tail_until = t + ECHO_TAIL_SEC
            if not self.awaiting_tts_end and self.echo_tail_until is not None and t >= self.echo_tail_until:
                self._enter_active_window(t, timeout_sec=ACTIVE_TIMEOUT_SEC)
            return self.state

        # 3. ACTIVE_WINDOW
        if self.state == self.ACTIVE_WINDOW:
            # 3a. Echo Lockout while "Complete." is playing
            if self.awaiting_tts_end:
                if speech_finished or (
                    self.tts_watchdog_deadline is not None and t >= self.tts_watchdog_deadline
                ):
                    self.awaiting_tts_end = False
                    self.tts_watchdog_deadline = None
                    self.echo_tail_until = t + ECHO_TAIL_SEC
                return self.state

            # 3b. Post-playback acoustic tail before re-arming 10s timer
            if self.echo_tail_until is not None:
                if t >= self.echo_tail_until:
                    self._enter_active_window(t, timeout_sec=ACTIVE_TIMEOUT_SEC)
                return self.state

            # 3c. Active listening via Silero VAD + RMS energy fallback
            vad_score = self._get_speech_score(frame_int16)

            if not self.in_speech:
                self.pre_buffer.append(frame_int16)
                if vad_score >= VAD_THRESHOLD:
                    self.speech_streak += 1
                else:
                    self.speech_streak = 0

                if self.speech_streak >= SPEECH_START_FRAMES:
                    self.in_speech = True
                    self._saved_remaining_sec = (
                        max(0.0, self.idle_deadline - t)
                        if self.idle_deadline is not None
                        else ACTIVE_TIMEOUT_SEC
                    )
                    self.idle_deadline = None
                    self.utterance_frames = list(self.pre_buffer)
                    self.silence_streak = 0
                    self.emit({"type": "IBEX_SPEECH_STATUS", "status": "CAPTURING"})
                elif self.idle_deadline is not None and t >= self.idle_deadline:
                    self._enter_dematerialize(t, reason="timeout")
                return self.state

            # Currently capturing utterance
            self.utterance_frames.append(frame_int16)
            if vad_score < VAD_THRESHOLD:
                self.silence_streak += 1
            else:
                self.silence_streak = 0

            utterance_sec = len(self.utterance_frames) * 0.08
            if self.silence_streak >= SILENCE_END_FRAMES or utterance_sec >= MAX_UTTERANCE_SEC:
                self._finalize_utterance(t)

            return self.state

        return self.state
