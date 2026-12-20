# IBEX // AETHER RK-2038 — Native Windows Desktop App & Holographic Voice Assistant Specification

## 1. Mission & Product Scope

Transform the existing single-file web planner (`yearpulse.html`) into a **100% offline, native Windows 10/11 desktop application** powered by `pywebview` (Edge WebView2) with an integrated offline voice assistant (**Ibex**) featuring:

1. **Always-on Local Wake Word (`"Hey Ibex"`)** via `openWakeWord` (ONNX Runtime + Silero VAD gating), plus a HUD push-to-talk button and keyboard hotkey fallback (`Ctrl+Shift+I` / `V`).
2. **Holographic Shoulders-Up Humanoid Materialization** rendered in a transparent Three.js WebGL overlay above the translucent planner UI using custom Fresnel rim-glow, scanline, and vertical laser-dissolve GLSL shaders, synchronized to audio output.
3. **Time-Aware Spoken Greeting & Confirmation Loop (Zero LLM)**:
   - On wake: Ibex materializes and speaks `"Good morning. How can I help?"` (05:00–11:59), `"Good afternoon. How can I help?"` (12:00–17:59), or `"Good evening. How can I help?"` (18:00–04:59) using pre-generated local WAV files.
   - Local transcription via `faster-whisper` and deterministic natural-language parsing via `dateparser` + rule-based intent extraction (e.g., `"add a doctor's appointment next week monday at 15:30"`).
   - After executing a command, Ibex says `"Complete."`, updates the planner live, and resets a **rolling 10-second active window** during which the user can chain additional commands without repeating the wake phrase.
   - When the 10-second timer expires (with no active speech) OR the user says `"Shut down"` (or `"dismiss"` / `"goodbye"`), Ibex dematerializes and stops the 3D render loop (`0%` idle GPU usage).
4. **Strict Visual Preservation**: Preserve 100% of `yearpulse.html`'s existing AETHER // RK-2038 aesthetic (ultra-translucent crystal-glass panels, CyberLife/Utopia/Sterile backgrounds, holographic submenus, 3-horizon deadline frames, operational week, arrangeable UI, and 12-month motion-graphics dive).

---

## 2. Hard Technical Constraints

- **Platform**: Windows 10/11 x64, Python 3.11+ (3.11 or 3.12 recommended for smooth ONNX/ctranslate2 wheels).
- **Zero Cloud Dependency at Runtime**: All audio capture, wake-word inference, VAD, speech-to-text, command parsing, voice playback, Three.js rendering, and JSON storage must work with the network disconnected.
- **No LLM**: Do not bundle or call any local or remote LLM. All command parsing must be deterministic, sub-20ms, and covered by unit tests.
- **Local HTTP Serving Mandatory**: Never load `frontend/index.html` via `file://`. Use `pywebview`'s built-in local HTTP server (`http_server=True`) so ES modules (`three.module.min.js`), `fetch()` for `.glb`/`.wav` assets, and Web Audio `AudioContext` work cleanly inside Edge WebView2.
- **Echo Lockout Mandatory**: The microphone pipeline must ignore all audio while Ibex is speaking (`greet_*.wav` or `complete.wav`) plus a `250ms` post-playback acoustic tail so Ibex never transcribes itself.
- **Audio Ownership Rule**: Play all Ibex voice WAVs inside the **frontend Web Audio API** (`AudioContext` + `AnalyserNode`), NOT in Python. This simultaneously gives real-time FFT amplitude for hologram lip-sync/glow and an exact `onended` callback (`window.pywebview.api.on_speech_finished()`) to release Echo Lockout. Include a Python watchdog timeout (`6.0s`) so Echo Lockout can never deadlock.

---

## 3. Target Repository Architecture

Create the following directory structure. Copy the existing `yearpulse.html` into `frontend/index.html` as the starting point (keep an unmodified backup or rely on git).

```text
ibex-planner/
├── instructions.md                  # This specification
├── main.py                          # Entry point: pywebview window, lifecycle, clean shutdown
├── config.py                        # Paths, thresholds, timers, model settings
├── requirements.txt                 # Pinned Windows dependencies
├── build_exe.spec                   # PyInstaller spec for Windows --onedir build
├── backend/
│   ├── __init__.py
│   ├── storage.py                   # Atomic JSON persistence (%APPDATA%\IbexPlanner\planner_data.json)
│   ├── bridge.py                    # JsApi (JS -> Python) and thread-safe event emitter (Python -> JS)
│   ├── audio_io.py                  # sounddevice 16kHz mono int16 capture stream + ring pre-buffer
│   ├── wake_word.py                 # openWakeWord ONNX + Silero VAD detector
│   ├── stt_engine.py                # faster-whisper wrapper (auto CUDA float16 / CPU int8)
│   ├── command_parser.py            # Zero-LLM NLP intent + relative date/time/category parser
│   └── state_machine.py             # 4-state Ibex orchestrator thread
├── frontend/
│   ├── index.html                   # Starting point: yearpulse.html + surgical bridge/overlay hooks
│   ├── css/
│   │   └── ibex-overlay.css         # Hologram overlay, 10s radial countdown ring, caption bar, mic HUD
│   ├── js/
│   │   ├── ibex-bridge.js           # Storage adapter + window.__IBEX_DISPATCH__ + Web Audio player
│   │   ├── ibex-hologram.js         # Three.js shoulders-up bust + GLSL shaders + lip-sync loop
│   │   └── ibex-hud.js              # Floating trigger button, countdown HUD, live transcript pill
│   └── vendor/
│       ├── three.module.min.js      # Local Three.js (r169+ ES module build)
│       └── GLTFLoader.js            # Local GLTFLoader (rewritten import to ./three.module.min.js)
├── assets/
│   ├── models/
│   │   └── .gitkeep                 # Place custom hey_ibex.onnx and optional ibex_bust.glb here
│   └── audio/
│       ├── greet_morning.wav        # 24kHz/16kHz mono WAV: "Good morning. How can I help?"
│       ├── greet_afternoon.wav      # "Good afternoon. How can I help?"
│       ├── greet_evening.wav        # "Good evening. How can I help?"
│       └── complete.wav             # "Complete."
├── scripts/
│   ├── generate_voice_assets.py     # Generates the 4 WAV files (kokoro-onnx / edge-tts / pyttsx3 fallback)
│   └── download_vendor_three.py     # Fetches Three.js + GLTFLoader locally into frontend/vendor/
└── tests/
    ├── test_command_parser.py       # Unit tests for dates, times, edge cases, shut down
    └── test_state_machine.py        # Unit tests for state transitions, 10s rolling reset, echo lockout
```

---

## 4. Dependencies (`requirements.txt`)

```txt
pywebview>=5.3.2
numpy>=1.26.4,<2.2.0
sounddevice>=0.5.1
onnxruntime>=1.19.2
openwakeword>=0.6.0
faster-whisper>=1.1.0
dateparser>=1.2.0
pytest>=8.3.0
pyinstaller>=6.11.0
```

> **Windows Compatibility Notes for the Executing Agent**:
> - On Windows, `openwakeword` runs strictly with `inference_framework="onnx"` (do NOT install `tflite-runtime`).
> - If `openwakeword` fails to find its base ONNX models (`melspectrogram.onnx`, `embedding_model.onnx`, `silero_vad.onnx`), run `openwakeword.utils.download_models()` once during setup.
> - Use `sounddevice` (bundles PortAudio DLL on Windows) instead of `PyAudio` to avoid MSVC build-tool errors.
> - For `faster-whisper`: auto-detect CUDA via `ctranslate2.get_cuda_device_count() > 0`. If `> 0`, use `device="cuda", compute_type="float16"`; otherwise use `device="cpu", compute_type="int8"`.

---

## 5. Configuration (`config.py`)

Centralize all tunable constants in `config.py`:

```python
from pathlib import Path
import os
import sys

def get_base_dir() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent

BASE_DIR = get_base_dir()
FRONTEND_DIR = BASE_DIR / "frontend"
ASSETS_DIR = BASE_DIR / "assets"
MODELS_DIR = ASSETS_DIR / "models"
AUDIO_DIR = ASSETS_DIR / "audio"

APPDATA_DIR = Path(os.environ.get("APPDATA", Path.home())) / "IbexPlanner"
APPDATA_DIR.mkdir(parents=True, exist_ok=True)
DATA_FILE = APPDATA_DIR / "planner_data.json"

# Audio capture
SAMPLE_RATE = 16000
CHANNELS = 1
FRAME_SAMPLES = 1280          # 80 ms per frame (required multiple for openWakeWord)
PRE_SPEECH_FRAMES = 6         # 480 ms circular pre-roll so first syllable is never clipped

# Wake word
CUSTOM_WAKE_MODEL = MODELS_DIR / "hey_ibex.onnx"
FALLBACK_WAKE_MODEL = "hey_jarvis"   # Used automatically if hey_ibex.onnx is not present yet
WAKE_THRESHOLD = 0.55
VAD_THRESHOLD = 0.50
WAKE_COOLDOWN_SEC = 1.5

# Active window & speech segmentation
ACTIVE_TIMEOUT_SEC = 10.0     # Rolling 10-second window after greeting and after each "Complete."
SPEECH_START_FRAMES = 2       # 160 ms of consecutive speech to lock into utterance capture
SILENCE_END_FRAMES = 10       # 800 ms of silence to finalize utterance
MAX_UTTERANCE_SEC = 12.0      # Safety cap on a single command
SPEECH_WATCHDOG_SEC = 6.5     # Fallback release if WebView fails to fire on_speech_finished()
ECHO_TAIL_SEC = 0.25          # Post-playback acoustic decay buffer

# Whisper STT
WHISPER_MODEL_SIZE = "base.en"
```

---

## 6. Exact State Machine Specification (`backend/state_machine.py`)

Implement Ibex as a strict 4-state deterministic machine running on a dedicated daemon thread (`IbexController`), consuming 80ms `int16` audio frames from `audio_io.py`.

### 6.1 States & Transitions

```text
                  wake word ("Hey Ibex")
                  OR manual HUD button / hotkey
   ┌──────────┐ ─────────────────────────────────► ┌──────────────┐
   │ STANDBY  │                                    │ MATERIALIZE  │
   └──────────┘ ◄───────────────────────────────── └──────────────┘
        ▲            dematerialize complete (~0.85s)       │
        │                                                  │ WebView plays greet_*.wav
   ┌────┴──────────┐                                       │ & calls on_speech_finished()
   │ DEMATERIALIZE │ ◄─── 10.0s idle timer expires         ▼
   └───────────────┘ ◄─── intent == "SHUT_DOWN"    ┌──────────────┐
                                                   │ACTIVE_WINDOW │◄─┐
                                                   └──────────────┘  │
                                                           │         │ command executed,
                                                           │         │ WebView plays complete.wav,
                                                           └─────────┘ timer reset to 10.0s
```

### 6.2 Precise Rules per State

1. **`STANDBY`**
   - Feed every 80ms frame into `wake_word.predict(frame)`.
   - Ignore frames until `time.monotonic() >= cooldown_until`.
   - When `score >= WAKE_THRESHOLD` (or `manual_trigger_event` is set):
     - Call `wake_word.reset()` to clear internal sliding embedding buffers (prevents instant re-trigger on return to standby).
     - Transition to `MATERIALIZE`.

2. **`MATERIALIZE`**
   - Engage Echo Lockout (`awaiting_tts_end = True`, `tts_watchdog_deadline = now + SPEECH_WATCHDOG_SEC`).
   - Select greeting based on local system clock (`datetime.now().hour`):
     - `5 <= hour < 12` -> `audio_key = "greet_morning"`, `text = "Good morning. How can I help?"`
     - `12 <= hour < 18` -> `audio_key = "greet_afternoon"`, `text = "Good afternoon. How can I help?"`
     - else -> `audio_key = "greet_evening"`, `text = "Good evening. How can I help?"`
   - Emit to frontend:
     ```json
     {
       "type": "IBEX_STATE",
       "state": "MATERIALIZE",
       "audioUrl": "/assets/audio/greet_evening.wav",
       "caption": "Good evening. How can I help?"
     }
     ```
   - Remain in `MATERIALIZE` discarding mic frames until `on_speech_finished()` arrives (or watchdog expires), then wait `ECHO_TAIL_SEC` (`0.25s`) and transition to `ACTIVE_WINDOW`.

3. **`ACTIVE_WINDOW`**
   - On entry (and after every completed command): set `idle_deadline = time.monotonic() + ACTIVE_TIMEOUT_SEC` (10.0s), reset `in_speech = False`, clear `utterance_frames`, and emit:
     ```json
     {
       "type": "IBEX_STATE",
       "state": "ACTIVE_WINDOW",
       "timeoutSec": 10.0,
       "deadlineEpochMs": 1766258900000
     }
     ```
   - While `awaiting_tts_end` is `True` (i.e., while `"Complete."` is playing): discard mic frames. Once `on_speech_finished()` fires + `ECHO_TAIL_SEC`, reset `idle_deadline = time.monotonic() + 10.0` and re-emit `ACTIVE_WINDOW` with the fresh 10s deadline.
   - Maintain a rolling `collections.deque(maxlen=PRE_SPEECH_FRAMES)` of recent frames while waiting for speech.
   - Evaluate speech probability on each 80ms frame via Silero VAD (`wake_word.get_vad_score(frame)`):
     - **Not currently speaking (`in_speech == False`)**:
       - If `vad_score >= VAD_THRESHOLD`, increment `speech_streak`; else reset `speech_streak = 0`.
       - If `speech_streak >= SPEECH_START_FRAMES`: set `in_speech = True`, pause countdown (`idle_deadline = None`), copy `pre_buffer` into `utterance_frames`, emit `{"type": "IBEX_SPEECH_STATUS", "status": "CAPTURING"}`.
       - Else if `time.monotonic() >= idle_deadline`: transition to `DEMATERIALIZE` with `reason = "timeout"`.
     - **Currently speaking (`in_speech == True`)**:
       - Append frame to `utterance_frames`.
       - Track `silence_streak` when `vad_score < VAD_THRESHOLD`.
       - Finalize utterance when `silence_streak >= SILENCE_END_FRAMES` OR `len(utterance_frames) * 0.08 >= MAX_UTTERANCE_SEC`.
       - Emit `{"type": "IBEX_SPEECH_STATUS", "status": "TRANSCRIBING"}`.
       - Concatenate `utterance_frames`, convert `int16` -> `float32 / 32768.0`, run `stt_engine.transcribe(audio_f32)`.
       - Pass transcript to `command_parser.parse_command(transcript, now=datetime.now())`:
         - **`EMPTY` / noise (< 2 alpha chars)**: Do not speak. Set `in_speech = False`, restore countdown to `max(remaining, 5.0)` seconds, emit updated `ACTIVE_WINDOW`.
         - **`SHUT_DOWN`**: Transition immediately to `DEMATERIALIZE` with `reason = "user_command"`.
         - **`ADD_ENTRY`**:
           1. Save entry via `storage.add_entry(parsed.entry)`.
           2. Emit `{"type": "IBEX_ADD_ENTRY", "entry": parsed.entry, "transcript": transcript}`.
           3. Engage Echo Lockout (`awaiting_tts_end = True`), emit `{"type": "IBEX_SPEAK", "audioUrl": "/assets/audio/complete.wav", "caption": "Complete."}`.
           4. When `on_speech_finished()` resolves -> timer automatically resets to full **10.0s**.
         - **`COMPLETE_ENTRY` / `DELETE_ENTRY`**:
           1. Match entry via `storage.find_best_match(parsed.query, parsed.date)`.
           2. Apply mutation, emit `{"type": "IBEX_SYNC_ALL", "entries": storage.load_entries(), "transcript": transcript}`.
           3. Play `complete.wav` with Echo Lockout -> reset 10.0s timer.
         - **`UNKNOWN`**:
           1. Emit `{"type": "IBEX_FEEDBACK", "level": "warn", "transcript": transcript, "message": "Directive unclear. Try: 'Add [event] [day] at [time]'"}`.
           2. Reset 10.0s timer without speaking.

4. **`DEMATERIALIZE`**
   - Set `cooldown_until = time.monotonic() + WAKE_COOLDOWN_SEC`.
   - Call `wake_word.reset()`.
   - Emit `{"type": "IBEX_STATE", "state": "DEMATERIALIZE", "reason": reason}`.
   - Transition immediately back to `STANDBY` (cooldown prevents false retriggers while fade-out finishes).

---

## 7. Backend Module Specifications

### 7.1 `backend/command_parser.py` (Zero-LLM Deterministic Parser)

Before writing this file, **inspect `frontend/index.html` (`yearpulse.html`)** and record the exact schema of a planner entry (keys, date format `YYYY-MM-DD`, time format `HH:MM`, priority enum values, and category enum values). Match those exact keys.

Implement the following normalization & parsing pipeline:

1. **Shutdown Intent Check (First Priority)**:
   Match regex (case-insensitive, stripped of punctuation):
   `r"\b(shut\s*down|shutdown|power\s*down|dismiss|deactivate|go\s*to\s*sleep|sleep\s*mode|close\s*ibex|that'?s\s*all|goodbye)\b"`
   -> return `ParsedCommand(intent="SHUT_DOWN")`.

2. **Secondary Intents**:
   - `COMPLETE_ENTRY`: starts with `complete`, `finish`, `mark done`, `check off`.
   - `DELETE_ENTRY`: starts with `delete`, `remove`, `cancel`.
   - `ADD_ENTRY`: default when a date/time or `add|schedule|book|create|set|remind` verb is present.

3. **Spoken Time & Relative-Week Pre-Normalizer** (fixes common Whisper & `dateparser` edge cases):
   - Convert `"next week monday"` / `"monday next week"` -> compute exact ISO date for Monday of the *following* calendar week (`next_monday = today + timedelta(days=(7 - today.weekday()) + target_weekday)`) and inject explicit `YYYY-MM-DD` token before calling `dateparser`.
   - Convert `"this <weekday>"` -> upcoming occurrence in the current week (or next week if already passed).
   - Convert spoken 24-hour times that Whisper writes without colons:
     - `r"\bat\s+([01]?\d|2[0-3])\s+([0-5]\d)\b"` -> `"at \\1:\\2"` (e.g., `"at 15 30"` -> `"at 15:30"`).
     - `r"\bat\s+([01]?\d|2[0-3])([0-5]\d)\b"` -> `"at \\1:\\2"` (e.g., `"at 1530"` -> `"at 15:30"`).
   - Convert `"half past 3"` -> `"3:30"`, `"quarter past 3"` -> `"3:15"`, `"quarter to 4"` -> `"3:45"`, `"noon"` -> `"12:00"`, `"midnight"` -> `"00:00"`.

4. **Date & Time Extraction**:
   Use `dateparser.search.search_dates`:
   ```python
   matches = search_dates(
       normalized_text,
       languages=["en"],
       settings={
           "PREFER_DATES_FROM": "future",
           "RELATIVE_BASE": now,
           "RETURN_AS_TIMEZONE_AWARE": False,
       },
   )
   ```
   - Extract `date_str = dt.strftime("%Y-%m-%d")`.
   - Only populate `time_str = dt.strftime("%H:%M")` if the matched substring actually contains a time cue (`:` or `am`/`pm` or `at \d+` or `noon`/`midnight`/`morning`/`evening`), otherwise leave `time = ""` (all-day entry).
   - If multiple spans match (e.g., `"next monday"` and `"at 15:30"` separately), combine the date from the date span and the time from the time span.
   - If NO date is found in an `ADD_ENTRY` command, default to `today` (`now.strftime("%Y-%m-%d")`).

5. **Title Cleanup**:
   - Remove all matched date/time substrings from the original text.
   - Strip leading command verbs (`^(please\s+)?(add|schedule|create|book|set|put|new|remind\s+me\s+(to|about)?)\b`), leading articles (`^(a|an|the)\b`), and trailing/dangling prepositions (`\b(on|at|for|by|in|next\s+week)$`).
   - Collapse whitespace and sentence-case the result (`"doctor's appointment"` -> `"Doctor's appointment"`).

6. **Deterministic Category & Priority Classifier**:
   Map keywords to the exact category/priority values present in `frontend/index.html`:
   - `Health` (or closest category in `index.html`): `doctor`, `dentist`, `clinic`, `hospital`, `therapy`, `physio`, `pharmacy`, `checkup`, `gym`, `workout`, `appointment`.
   - `Work`: `meeting`, `review`, `deadline`, `presentation`, `report`, `submit`, `submission`, `interview`, `client`, `standup`, `sprint`.
   - `Personal`: fallback default.
   - Priority: `"critical"` if `urgent|critical|asap|exam|deadline|final` appears; `"high"` if `important|doctor|flight|interview` appears; otherwise `"standard"` (verify exact casing/keys against `index.html`).

### 7.2 `backend/wake_word.py`

```python
import numpy as np
import openwakeword
from openwakeword.model import Model
from config import CUSTOM_WAKE_MODEL, FALLBACK_WAKE_MODEL, VAD_THRESHOLD

class WakeWordEngine:
    def __init__(self):
        openwakeword.utils.download_models()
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

    def predict_wake(self, frame_int16: np.ndarray) -> float:
        scores = self.model.predict(frame_int16)
        return float(max(scores.values())) if scores else 0.0

    def get_vad_score(self, frame_int16: np.ndarray) -> float:
        """Uses openWakeWord's bundled Silero VAD ONNX model directly."""
        self.model.vad.predict_frame(frame_int16)
        if len(self.model.vad.prediction_buffer) == 0:
            return 0.0
        return float(self.model.vad.prediction_buffer[-1])

    def reset(self):
        self.model.reset()
```
*(Agent check: verify the exact attribute/method name on `self.model.vad` in the installed `openwakeword` version—in `v0.6.0`, `self.model.vad(frame_int16)` returns the float speech probability directly. Inspect `openwakeword/vad.py` at build time and adapt the 1-line call if needed.)*

### 7.3 `backend/stt_engine.py`

```python
import ctranslate2
import numpy as np
from faster_whisper import WhisperModel
from config import WHISPER_MODEL_SIZE

class STTEngine:
    def __init__(self):
        use_cuda = ctranslate2.get_cuda_device_count() > 0
        self.device = "cuda" if use_cuda else "cpu"
        self.compute_type = "float16" if use_cuda else "int8"
        self.model = WhisperModel(
            WHISPER_MODEL_SIZE,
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
```

### 7.4 `backend/storage.py`

- Load/save planner entries atomically (write to `planner_data.json.tmp`, then `os.replace()` to `planner_data.json`) protected by a `threading.Lock`.
- Keep one rolling backup (`planner_data.bak.json`) on write.
- Store top-level object:
  ```json
  {
    "version": 1,
    "entries": [],
    "settings": {}
  }
  ```

### 7.5 `backend/bridge.py` & `main.py`

- `JsApi` exposes these methods to `window.pywebview.api`:
  - `get_initial_state() -> dict` (entries, settings, wake model status, device info)
  - `save_entries(entries: list[dict]) -> dict`
  - `save_settings(settings: dict) -> dict`
  - `trigger_ibex() -> dict` (manual push-to-talk / hotkey activation)
  - `dismiss_ibex() -> dict` (manual cancel button)
  - `on_speech_finished() -> dict` (called by frontend Web Audio `onended` to unlock Echo Lockout)
  - `toggle_mic_mute(muted: bool) -> dict`
- Thread-safe Python -> JS event push:
  ```python
  import json

  def emit_to_frontend(window, payload: dict):
      encoded = json.dumps(payload, ensure_ascii=False)
      window.evaluate_js(f"window.__IBEX_DISPATCH__ && window.__IBEX_DISPATCH__({encoded});")
  ```
- In `main.py`:
  ```python
  import webview
  from config import BASE_DIR, FRONTEND_DIR
  # Serve BASE_DIR via http_server=True so both /frontend/index.html and /assets/audio/*.wav resolve cleanly,
  # OR mount a lightweight static WSGI/Flask/Bottle handler serving frontend/ at / and assets/ at /assets/.
  ```
  - Window settings: `title="AETHER // RK-2038 — IBEX"`, `width=1440`, `height=900`, `min_size=(1100, 720)`, `background_color="#eef6fc"`.
  - Use `webview.start(gui="edgechromium", http_server=True, debug=False)` and cleanly stop the audio stream + state machine thread on `window.events.closed`.

---

## 8. Frontend Integration Specification

### 8.1 Surgical Edits to `frontend/index.html` (`yearpulse.html`)

Do **not** rewrite `yearpulse.html`. Perform only these minimal, surgical integrations:

1. **Head imports**: Link `./css/ibex-overlay.css`.
2. **Storage Sync Adapter**:
   - Wrap the existing `localStorage` load/save helpers so that when `window.pywebview?.api` is present:
     - On `pywebviewready` event, call `await window.pywebview.api.get_initial_state()`. If backend `entries` is empty but `localStorage` has existing entries, migrate `localStorage` entries to backend once; otherwise hydrate planner state from backend and re-render.
     - On every planner save (create/edit/toggle/delete), persist to `localStorage` AND call `window.pywebview.api.save_entries(entries)`.
3. **Expose Clean Internal Hook**:
   Attach a small controller hook on `window.__PLANNER_HOOKS__`:
   - `addEntry(entry)` -> inserts entry, saves, triggers full UI re-render (Deadlines, Week View, Matrix), and flashes a subtle cyan highlight on the affected horizon card.
   - `replaceAllEntries(entries)` -> replaces state and re-renders.
   - `getCategories()` / `getPriorities()` -> returns valid enums.
4. **Mount Overlay Container**:
   Append right before `</body>`:
   ```html
   <div id="ibex-overlay" class="ibex-overlay ibex-hidden" aria-hidden="true">
     <canvas id="ibex-hologram-canvas"></canvas>
     <div id="ibex-hud-layer">
       <div class="ibex-emitter-ring">
         <svg viewBox="0 0 120 120" class="ibex-timer-svg">
           <circle class="ibex-timer-track" cx="60" cy="60" r="54"></circle>
           <circle id="ibex-timer-progress" class="ibex-timer-progress" cx="60" cy="60" r="54"></circle>
         </svg>
         <span id="ibex-timer-label">10.0s</span>
       </div>
       <div id="ibex-status-pill" class="ibex-glass-pill">
         <span class="ibex-led-dot"></span>
         <span id="ibex-status-text">IBEX // STANDBY</span>
       </div>
       <div id="ibex-caption-bar" class="ibex-glass-pill ibex-caption-hidden"></div>
       <button id="ibex-dismiss-btn" class="ibex-tactical-btn">SHUT DOWN [ESC]</button>
     </div>
   </div>

   <!-- Persistent floating voice trigger when Ibex is in standby -->
   <button id="ibex-wake-fab" class="ibex-wake-fab" title="Activate Ibex (or say 'Hey Ibex' / Ctrl+Shift+I)">
     <span class="ibex-fab-ring"></span>
     <span class="ibex-fab-label">IBEX</span>
   </button>

   <script type="module" src="./js/ibex-bridge.js"></script>
   ```

### 8.2 Holographic Shoulders-Up Humanoid (`frontend/js/ibex-hologram.js`)

Design requirements matching the sterile *Detroit: Become Human* light-and-airy aesthetic:

1. **Scene & Framing**:
   - Transparent `THREE.WebGLRenderer({ canvas, alpha: true, antialias: true, powerPreference: "high-performance" })`, `setClearColor(0x000000, 0)`.
   - Camera positioned to frame a **shoulders-up humanoid bust** floating cleanly in the lower-right quadrant (or centered lower third, responsive to viewport) so the user can still watch their newly added appointment appear on the frosted planner frames behind/beside Ibex.
2. **Dual-Mode Geometry**:
   - First attempt to load `/assets/models/ibex_bust.glb` via local `GLTFLoader`. If found, normalize scale/centering to shoulders-up, apply the custom hologram `ShaderMaterial` to all meshes, and detect any jaw bone / mouth morph target (`jawOpen`, `viseme_aa`, `mouthOpen`).
   - **Built-in Procedural CyberLife Android Bust (Mandatory Default Fallback)** so the app looks striking immediately without needing external 3D art:
     - Sculpted smooth android cranium, subtle cheekbone/jaw silhouette (`LatheGeometry` + sculpted facial visor plate), articulated lower jaw segment (pivots subtly on `audioLevel`), slender neck with segmented cybernetic collar rings, swept shoulders/clavicle silhouette, a floating **Android Temple LED Ring** on the right temple (`#00d4ff` listening / `#ffffff` speaking / `#ffaa00` processing), and a crisp secondary triangular wireframe overlay shell at `1.015x` scale with low opacity (`0.18`).
     - Beneath the shoulders: a horizontal rotating holographic emitter ring with concentric cyan ticks.
3. **Custom GLSL Hologram Shader Uniforms**:
   - `uTime` (float): animates fine horizontal scanlines and vertical light drift.
   - `uDissolve` (float, `0.0` to `1.0`): controls vertical laser-scan materialization from bottom (`yMin`) to top (`yMax`). Discard fragments where `vWorldY > scanY`. Add a bright white-cyan `2.5x` emissive laser band (`smoothstep`) within `0.04` units of `scanY`.
   - `uAudioLevel` (float, `0.0` to `1.0`): drives Fresnel rim intensity, subtle scanline ripple, jaw rotation (`audioLevel * 0.16 rad`), and temple LED pulse.
   - `uBaseColor` (`vec3(0.05, 0.76, 1.0)` — bright CyberLife cyan) + `uRimColor` (`vec3(0.88, 0.98, 1.0)` — porcelain specular white) so the hologram reads cleanly against the **light, airy** porcelain/cyan background without washing out! Add a very faint frosted dark-cyan core Fresnel (`mix`) or subtle backdrop radial halo behind the bust so white edges pop sharply over light glass.
4. **Animation & Zero-Idle-Cost Lifecycle**:
   - `materialize()`: unhide overlay, start `requestAnimationFrame` loop, tween `uDissolve` from `0.0 -> 1.0` over `750ms` (easeOutCubic), spawn rising holographic cyan micro-particles along the scanline.
   - `setAudioLevel(level)`: smooth exponential moving average (`smoothed += (level - smoothed) * 0.35`).
   - `dematerialize()`: tween `uDissolve` from `1.0 -> 0.0` over `650ms` (easeInCubic); on completion, `cancelAnimationFrame(rafId)`, clear renderer, add `.ibex-hidden` class (`display: none; pointer-events: none`). **Idle GPU load in `STANDBY` must be 0%.**

### 8.3 Web Audio Playback & Lip-Sync (`frontend/js/ibex-bridge.js`)

- Lazy-create a single `AudioContext` + `AnalyserNode` (`fftSize = 256`).
- Preload and decode all 4 WAVs (`/assets/audio/greet_morning.wav`, `greet_afternoon.wav`, `greet_evening.wav`, `complete.wav`) into `AudioBuffer` objects on startup for **0ms playback latency**.
- When `IBEX_STATE: MATERIALIZE` or `IBEX_SPEAK` arrives:
  1. Play the requested `AudioBuffer` through `AnalyserNode -> destination`.
  2. Each hologram frame reads `getByteTimeDomainData`, computes normalized RMS amplitude (`0.0–1.0`), and passes it to `hologram.setAudioLevel(rms)`.
  3. On `source.onended`, reset `audioLevel = 0` and immediately invoke `window.pywebview?.api?.on_speech_finished()`.

---

## 9. Asset Generation Scripts

### 9.1 `scripts/generate_voice_assets.py`

Generate the 4 local WAV files (`16kHz` or `24kHz` mono) with a clean, calm, polished synthetic voice (CyberLife android tone):

1. Primary (offline neural, highest quality): use `kokoro-onnx` if installed (voice `am_michael` or `af_bella`, speed `1.02`).
2. Secondary (build-time high quality, zero GPU): `edge-tts` (`en-US-AndrewNeural` or `en-GB-RyanNeural`, converted to WAV via `scipy`/`wave` or `miniaudio`/`av`).
3. Guaranteed offline Windows fallback: `pyttsx3` (Windows SAPI5) saving directly to `.wav`.

Exact phrases to generate:
- `assets/audio/greet_morning.wav` -> `"Good morning. How can I help?"`
- `assets/audio/greet_afternoon.wav` -> `"Good afternoon. How can I help?"`
- `assets/audio/greet_evening.wav` -> `"Good evening. How can I help?"`
- `assets/audio/complete.wav` -> `"Complete."`

### 9.2 `scripts/download_vendor_three.py`

Download pinned ES module builds of `three.module.min.js` and `GLTFLoader.js` (e.g., Three.js `r169`) into `frontend/vendor/`, rewriting `GLTFLoader.js`'s `'three'` bare specifier import to `'./three.module.min.js'` so zero bundler or internet connection is needed at runtime.

### 9.3 Custom `"Hey Ibex"` Wake Word Model (`assets/models/hey_ibex.onnx`)

- During initial build & testing, the app automatically falls back to openWakeWord's built-in `hey_jarvis` ONNX model if `assets/models/hey_ibex.onnx` does not exist, displaying a subtle tooltip on the mic button (`Wake model: fallback [hey_jarvis] — drop hey_ibex.onnx in assets/models/`).
- To train `"Hey Ibex"`: use the official `dscripka/openWakeWord` automatic Colab notebook (`automatic_model_training.ipynb`) with `target_phrase = ["hey ibex"]`, export `hey_ibex.onnx`, and drop it into `assets/models/hey_ibex.onnx`. Zero code changes required—`config.py` detects it automatically on next launch.

---

## 10. Packaging as a Native Windows App (`build_exe.spec`)

Provide a PyInstaller `--onedir --windowed` spec that bundles:
- `frontend/` (HTML, CSS, JS, vendor Three.js)
- `assets/` (WAVs, `hey_ibex.onnx`, optional `ibex_bust.glb`)
- `openwakeword` package ONNX resources (`collect_data_files("openwakeword")`)
- `faster_whisper` and `ctranslate2` binaries (`collect_all("faster_whisper")`, `collect_all("ctranslate2")`)
- `onnxruntime` DLLs (`collect_dynamic_libs("onnxruntime")`)

Build command:
```powershell
pyinstaller --clean build_exe.spec
```
Output executable: `dist/IbexPlanner/IbexPlanner.exe`.

---

## 11. Ordered Execution Plan for the Coding Agent

Execute strictly in this order, verifying each milestone before advancing:

1. **Phase 1 — Inspection & Scaffolding**:
   - Inspect `yearpulse.html` to extract exact entry JSON schema, category/priority enums, and `localStorage` key names.
   - Create full folder tree, `config.py`, `requirements.txt`, and copy `yearpulse.html` -> `frontend/index.html`.
   - Run `scripts/download_vendor_three.py` and `scripts/generate_voice_assets.py`.
2. **Phase 2 — Storage & Zero-LLM Parser**:
   - Implement `backend/storage.py` and `backend/command_parser.py`.
   - Write and run `pytest tests/test_command_parser.py` covering at minimum:
     - `"add a doctor's appointment next week monday at 15:30"` (assert exact next-week Monday date, `time == "15:30"`, clean title `"Doctor's appointment"`, Health category).
     - `"schedule thesis review tomorrow at 9 am"`
     - `"remind me to pay rent on the 1st"`
     - `"add urgent deadline submission friday at 17 00"` (no-colon Whisper time + critical priority).
     - `"shut down"`, `"Shut down."`, `"dismiss"` -> `intent == "SHUT_DOWN"`.
     - Noise / empty transcript -> `intent == "EMPTY"`.
3. **Phase 3 — Audio, Wake Word, STT & State Machine**:
   - Implement `backend/audio_io.py`, `backend/wake_word.py`, `backend/stt_engine.py`, `backend/state_machine.py`.
   - Write and run `pytest tests/test_state_machine.py` using mocked audio frames and mocked STT to deterministically prove:
     - `STANDBY -> MATERIALIZE -> ACTIVE_WINDOW` flow.
     - Echo lockout ignores frames until `on_speech_finished()` fires (and recovers via watchdog).
     - Speaking pauses the 10s timer; finishing a command plays `"Complete."` and resets the timer to a full `10.0s`.
     - Chaining 2+ commands inside the rolling 10s window works cleanly.
     - Timer expiry OR `"Shut down"` transitions to `DEMATERIALIZE -> STANDBY`.
4. **Phase 4 — Native Bridge & Three.js Hologram**:
   - Implement `backend/bridge.py`, `main.py`, `frontend/css/ibex-overlay.css`, `frontend/js/ibex-bridge.js`, `frontend/js/ibex-hologram.js`, `frontend/js/ibex-hud.js`.
   - Apply the minimal surgical hooks to `frontend/index.html`.
5. **Phase 5 — End-to-End Verification & Packaging**:
   - Launch `python main.py` and verify the complete checklist below.
   - Generate `build_exe.spec` and verify clean packaging.

---

## 12. Acceptance Criteria Checklist

- [ ] App launches natively on Windows via Edge WebView2 (`python main.py`) with zero console errors and all existing `yearpulse.html` visuals, translucency, arrangeable UI, and 12-month dive intact.
- [ ] All planner entries persist across restarts in `%APPDATA%\IbexPlanner\planner_data.json`.
- [ ] Triggering Ibex via wake word OR HUD button (`IBEX` / `Ctrl+Shift+I`) materializes the translucent cyan/white shoulders-up hologram smoothly from bottom to top with laser scanline.
- [ ] Ibex speaks the correct time-of-day greeting (`Good morning/afternoon/evening. How can I help?`) with reactive audio lip-sync/glow and zero self-transcription.
- [ ] Saying `"add a doctor's appointment next week monday at 15:30"` adds the entry accurately to the planner UI immediately, speaks `"Complete."`, and resets the visible 10-second radial countdown ring.
- [ ] Chaining a second command before the 10 seconds elapse succeeds and resets the timer again.
- [ ] Letting the 10-second timer reach `0.0s` OR saying `"Shut down"` dematerializes the hologram smoothly, stops the WebGL `requestAnimationFrame` loop (`0%` idle GPU), and restores full unobstructed access to the planner.
- [ ] `pytest` passes 100% of parser and state-machine tests.