"""
Deterministic unit tests for backend/state_machine.py using mocked audio frames,
mocked wake-word/VAD engine, and mocked STT.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np

from backend.state_machine import IbexController, select_greeting
from backend.storage import PlannerStorage
from config import (
    ACTIVE_TIMEOUT_SEC,
    ECHO_TAIL_SEC,
    FRAME_SAMPLES,
    SILENCE_END_FRAMES,
    SPEECH_START_FRAMES,
    SPEECH_WATCHDOG_SEC,
    WAKE_COOLDOWN_SEC,
)


SILENT_FRAME = np.zeros(FRAME_SAMPLES, dtype=np.int16)
SPEECH_FRAME = np.full(FRAME_SAMPLES, 5000, dtype=np.int16)


class FakeWakeWord:
    def __init__(self) -> None:
        self.wake_score = 0.0
        self.vad_score = 0.0
        self.reset_calls = 0

    def predict_wake(self, frame_int16: np.ndarray) -> float:
        return self.wake_score

    def get_vad_score(self, frame_int16: np.ndarray) -> float:
        return self.vad_score

    def reset(self) -> None:
        self.reset_calls += 1


class FakeSTT:
    def __init__(self, transcripts: list[str] | None = None) -> None:
        self._queue = list(transcripts or [])
        self.calls = 0

    def transcribe(self, audio_f32: np.ndarray) -> str:
        self.calls += 1
        if self._queue:
            return self._queue.pop(0)
        return ""


class FakeClock:
    def __init__(self, start: float = 100.0, wall: datetime | None = None) -> None:
        self.t = start
        self.wall = wall or datetime(2026, 6, 10, 19, 30, 0)

    def monotonic(self) -> float:
        return self.t

    def advance(self, dt: float) -> float:
        self.t += dt
        return self.t

    def wall_clock(self) -> datetime:
        return self.wall


def _make_controller(
    tmp_path: Path,
    transcripts: list[str] | None = None,
    wall: datetime | None = None,
):
    storage = PlannerStorage(data_file=tmp_path / "planner_data.json")
    wake = FakeWakeWord()
    stt = FakeSTT(transcripts)
    clock = FakeClock(wall=wall)
    events: list[dict[str, Any]] = []
    ctrl = IbexController(
        storage=storage,
        wake_word=wake,
        stt_engine=stt,
        emit_fn=events.append,
        monotonic_fn=clock.monotonic,
        wall_clock_fn=clock.wall_clock,
    )
    return ctrl, storage, wake, stt, clock, events


def _feed_utterance(ctrl: IbexController, wake: FakeWakeWord, clock: FakeClock) -> None:
    """Feed SPEECH_START_FRAMES + extra speech + SILENCE_END_FRAMES to trigger transcription."""
    wake.vad_score = 0.9
    for _ in range(SPEECH_START_FRAMES + 3):
        clock.advance(0.08)
        ctrl.process_frame(SPEECH_FRAME)
    wake.vad_score = 0.0
    for _ in range(SILENCE_END_FRAMES):
        clock.advance(0.08)
        ctrl.process_frame(SILENT_FRAME)


def test_time_of_day_greetings():
    assert select_greeting(datetime(2026, 6, 10, 8, 0)) == (
        "greet_morning",
        "Good morning. How can I help?",
    )
    assert select_greeting(datetime(2026, 6, 10, 14, 0)) == (
        "greet_afternoon",
        "Good afternoon. How can I help?",
    )
    assert select_greeting(datetime(2026, 6, 10, 21, 0)) == (
        "greet_evening",
        "Good evening. How can I help?",
    )
    assert select_greeting(datetime(2026, 6, 10, 2, 0)) == (
        "greet_evening",
        "Good evening. How can I help?",
    )


def test_standby_materialize_active_window_and_echo_lockout(tmp_path: Path):
    ctrl, _, wake, stt, clock, events = _make_controller(
        tmp_path, wall=datetime(2026, 6, 10, 9, 0, 0)
    )
    assert ctrl.state == IbexController.STANDBY

    # Trigger via wake word
    wake.wake_score = 0.80
    ctrl.process_frame(SPEECH_FRAME)
    assert ctrl.state == IbexController.MATERIALIZE
    assert wake.reset_calls == 1
    assert events[-1]["type"] == "IBEX_STATE"
    assert events[-1]["state"] == "MATERIALIZE"
    assert events[-1]["audioUrl"] == "/assets/audio/greet_morning.wav"
    assert events[-1]["caption"] == "Good morning. How can I help?"

    # Echo Lockout: loud speech during MATERIALIZE must be completely ignored
    wake.wake_score = 0.0
    wake.vad_score = 0.99
    for _ in range(15):
        clock.advance(0.08)
        ctrl.process_frame(SPEECH_FRAME)
    assert ctrl.state == IbexController.MATERIALIZE
    assert stt.calls == 0

    # Frontend finishes greeting playback -> still locked for ECHO_TAIL_SEC
    ctrl.on_speech_finished()
    clock.advance(0.08)
    ctrl.process_frame(SPEECH_FRAME)
    assert ctrl.state == IbexController.MATERIALIZE

    # Advance past ECHO_TAIL_SEC -> enters ACTIVE_WINDOW with 10s deadline
    clock.advance(ECHO_TAIL_SEC + 0.05)
    ctrl.process_frame(SILENT_FRAME)
    assert ctrl.state == IbexController.ACTIVE_WINDOW
    assert events[-1]["type"] == "IBEX_STATE"
    assert events[-1]["state"] == "ACTIVE_WINDOW"
    assert events[-1]["timeoutSec"] == ACTIVE_TIMEOUT_SEC


def test_echo_lockout_watchdog_recovery(tmp_path: Path):
    ctrl, _, _, _, clock, _ = _make_controller(tmp_path)
    ctrl.trigger_manual()
    ctrl.process_frame(SILENT_FRAME)
    assert ctrl.state == IbexController.MATERIALIZE

    # Never call on_speech_finished(); advance past SPEECH_WATCHDOG_SEC + ECHO_TAIL_SEC
    clock.advance(SPEECH_WATCHDOG_SEC + 0.01)
    ctrl.process_frame(SILENT_FRAME)
    assert ctrl.awaiting_tts_end is False

    clock.advance(ECHO_TAIL_SEC + 0.01)
    ctrl.process_frame(SILENT_FRAME)
    assert ctrl.state == IbexController.ACTIVE_WINDOW


def test_rolling_10s_chaining_and_timer_pause(tmp_path: Path):
    ctrl, storage, wake, stt, clock, events = _make_controller(
        tmp_path,
        transcripts=[
            "add a doctor's appointment next week monday at 15:30",
            "schedule thesis review tomorrow at 9 am",
        ],
        wall=datetime(2026, 6, 10, 14, 0, 0),
    )

    # Wake -> greet finishes -> ACTIVE_WINDOW
    ctrl.trigger_manual()
    ctrl.process_frame(SILENT_FRAME)
    ctrl.on_speech_finished()
    clock.advance(0.08)
    ctrl.process_frame(SILENT_FRAME)
    clock.advance(ECHO_TAIL_SEC + 0.05)
    ctrl.process_frame(SILENT_FRAME)
    assert ctrl.state == IbexController.ACTIVE_WINDOW

    # Wait 8.0s (still within 10s), then start speaking for 3.0s (> 10s total elapsed)
    clock.advance(8.0)
    ctrl.process_frame(SILENT_FRAME)
    assert ctrl.state == IbexController.ACTIVE_WINDOW

    # Start speaking -> pauses timer so speaking past the original 10s deadline does NOT timeout
    wake.vad_score = 0.95
    for _ in range(SPEECH_START_FRAMES):
        clock.advance(0.08)
        ctrl.process_frame(SPEECH_FRAME)
    assert ctrl.in_speech is True
    assert ctrl.idle_deadline is None

    # Continue speaking for 3.2s (total elapsed > 11.2s since ACTIVE_WINDOW entry)
    for _ in range(40):
        clock.advance(0.08)
        ctrl.process_frame(SPEECH_FRAME)
    assert ctrl.state == IbexController.ACTIVE_WINDOW

    # Finish speaking -> silence triggers transcription & command 1
    wake.vad_score = 0.0
    for _ in range(SILENCE_END_FRAMES):
        clock.advance(0.08)
        ctrl.process_frame(SILENT_FRAME)

    assert stt.calls == 1
    assert len(storage.load_entries()) == 1
    assert storage.load_entries()[0]["title"] == "Doctor's appointment"
    assert storage.load_entries()[0]["date"] == "2026-06-15"
    assert storage.load_entries()[0]["time"] == "15:30"
    assert any(e.get("type") == "IBEX_ADD_ENTRY" for e in events)
    assert events[-1]["type"] == "IBEX_SPEAK"
    assert events[-1]["audioUrl"] == "/assets/audio/complete.wav"
    assert ctrl.awaiting_tts_end is True

    # Complete.wav finishes -> timer resets to a full 10.0s
    ctrl.on_speech_finished()
    clock.advance(0.08)
    ctrl.process_frame(SILENT_FRAME)
    clock.advance(ECHO_TAIL_SEC + 0.05)
    ctrl.process_frame(SILENT_FRAME)
    assert ctrl.state == IbexController.ACTIVE_WINDOW
    assert ctrl.idle_deadline is not None
    assert abs((ctrl.idle_deadline - clock.t) - ACTIVE_TIMEOUT_SEC) < 0.01

    # Chain second command 6 seconds later inside the fresh 10s window
    clock.advance(6.0)
    ctrl.process_frame(SILENT_FRAME)
    _feed_utterance(ctrl, wake, clock)

    assert stt.calls == 2
    assert len(storage.load_entries()) == 2
    assert storage.load_entries()[1]["title"] == "Thesis review"
    assert storage.load_entries()[1]["date"] == "2026-06-11"
    assert storage.load_entries()[1]["time"] == "09:00"


def test_timeout_dematerializes_and_respects_cooldown(tmp_path: Path):
    ctrl, _, wake, _, clock, events = _make_controller(tmp_path)
    ctrl.trigger_manual()
    ctrl.process_frame(SILENT_FRAME)
    ctrl.on_speech_finished()
    clock.advance(0.08)
    ctrl.process_frame(SILENT_FRAME)
    clock.advance(ECHO_TAIL_SEC + 0.05)
    ctrl.process_frame(SILENT_FRAME)
    assert ctrl.state == IbexController.ACTIVE_WINDOW

    # Advance past 10.0s with no speech -> DEMATERIALIZE -> STANDBY
    clock.advance(ACTIVE_TIMEOUT_SEC + 0.1)
    ctrl.process_frame(SILENT_FRAME)
    assert ctrl.state == IbexController.STANDBY
    assert events[-1] == {
        "type": "IBEX_STATE",
        "state": "DEMATERIALIZE",
        "reason": "timeout",
    }

    # During cooldown, wake word score must be ignored
    wake.wake_score = 0.99
    clock.advance(0.5)
    ctrl.process_frame(SPEECH_FRAME)
    assert ctrl.state == IbexController.STANDBY

    # After cooldown expires, wake word works again
    clock.advance(WAKE_COOLDOWN_SEC + 0.1)
    ctrl.process_frame(SPEECH_FRAME)
    assert ctrl.state == IbexController.MATERIALIZE


def test_shutdown_voice_command_dematerializes(tmp_path: Path):
    ctrl, _, wake, _, clock, events = _make_controller(
        tmp_path, transcripts=["Shut down."]
    )
    ctrl.trigger_manual()
    ctrl.process_frame(SILENT_FRAME)
    ctrl.on_speech_finished()
    clock.advance(0.08)
    ctrl.process_frame(SILENT_FRAME)
    clock.advance(ECHO_TAIL_SEC + 0.05)
    ctrl.process_frame(SILENT_FRAME)
    assert ctrl.state == IbexController.ACTIVE_WINDOW

    _feed_utterance(ctrl, wake, clock)
    assert ctrl.state == IbexController.STANDBY
    assert events[-1] == {
        "type": "IBEX_STATE",
        "state": "DEMATERIALIZE",
        "reason": "user_command",
    }


def test_hey_ibex_stt_wake_ignores_hey_jarvis_and_wakes_on_hey_ibex(tmp_path: Path):
    ctrl, _, wake, _, clock, events = _make_controller(
        tmp_path,
        transcripts=["Hey Jarvis", "Hey Ibex"],
    )
    wake.enable_stt_wake_fallback = True

    # 1. Saying "Hey Jarvis" must NOT wake Ibex
    for _ in range(SPEECH_START_FRAMES + 3):
        clock.advance(0.08)
        ctrl.process_frame(SPEECH_FRAME)
    for _ in range(6):
        clock.advance(0.08)
        ctrl.process_frame(SILENT_FRAME)
    assert ctrl.state == IbexController.STANDBY

    # 2. Saying "Hey Ibex" wakes Ibex and enters MATERIALIZE
    for _ in range(SPEECH_START_FRAMES + 3):
        clock.advance(0.08)
        ctrl.process_frame(SPEECH_FRAME)
    for _ in range(6):
        clock.advance(0.08)
        ctrl.process_frame(SILENT_FRAME)
    assert ctrl.state == IbexController.MATERIALIZE
    assert events[-1]["type"] == "IBEX_STATE"
    assert events[-1]["state"] == "MATERIALIZE"


def test_rms_fallback_captures_speech_when_vad_returns_zero(tmp_path: Path):
    ctrl, storage, wake, stt, clock, _ = _make_controller(
        tmp_path,
        transcripts=["Add a doctor's appointment next week on thursday at 12"],
        wall=datetime(2026, 12, 20, 19, 24, 0),
    )
    wake.enable_stt_wake_fallback = True
    wake.vad_score = 0.0  # Simulate broken/silent Silero VAD

    ctrl.trigger_manual()
    ctrl.process_frame(SILENT_FRAME)
    ctrl.on_speech_finished()
    clock.advance(0.08)
    ctrl.process_frame(SILENT_FRAME)
    clock.advance(ECHO_TAIL_SEC + 0.05)
    ctrl.process_frame(SILENT_FRAME)
    assert ctrl.state == IbexController.ACTIVE_WINDOW

    # Speak with loud RMS frames even though vad_score is 0.0
    for _ in range(SPEECH_START_FRAMES + 4):
        clock.advance(0.08)
        ctrl.process_frame(SPEECH_FRAME)
    assert ctrl.in_speech is True

    for _ in range(SILENCE_END_FRAMES):
        clock.advance(0.08)
        ctrl.process_frame(SILENT_FRAME)

    assert stt.calls == 1
    entries = storage.load_entries()
    assert len(entries) == 1
    assert entries[0]["title"] == "Doctor's appointment"
    assert entries[0]["date"] == "2026-12-24"
    assert entries[0]["time"] == "12:00"

