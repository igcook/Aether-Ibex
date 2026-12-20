# IBEX // AETHER RK-2038

A **100% offline, native Windows 10/11 desktop spatial planner** powered by `pywebview` (Edge WebView2) with an integrated **zero-LLM holographic voice assistant (Ibex)**.

---

## Highlights

- **Spatial Whole-Year Planner** — Translucent CyberLife / Utopia / Sterile crystal-glass interface with 3-horizon deadline frames (Short / Medium / Long-Term), Operational Week view, 12-month motion-graphics dive, arrangeable layout, and instant search.
- **Always-On Local Wake Word + Hotkeys** — Runs `openWakeWord` (ONNX) + Silero VAD locally. Activate by voice (`"Hey Ibex"` / default fallback `"Hey Jarvis"`), the floating **`IBEX`** button, **`Ctrl+Shift+I`**, or **`V`**.
- **Holographic Shoulders-Up Humanoid** — Transparent Three.js WebGL overlay with custom Fresnel rim-glow, scanline, and vertical laser-dissolve GLSL shaders, audio-reactive jaw lip-sync, and temple LED status ring. Stops the render loop completely in standby (**0% idle GPU**).
- **Zero-LLM, Zero-Cloud Voice Pipeline** — Local `faster-whisper` (`base.en`, auto CUDA `float16` / CPU `int8`) transcription paired with a deterministic (<20 ms) regex + `dateparser` command parser.
- **Echo Lockout & Rolling 10s Chaining** — Greets you by time of day (`"Good morning / afternoon / evening. How can I help?"`), ignores its own audio so it never self-transcribes, confirms commands with `"Complete."`, and resets a rolling **10-second active window** so you can chain multiple commands without repeating the wake phrase.
- **Atomic Local Persistence** — Entries and UI settings are stored atomically in `%APPDATA%\IbexPlanner\planner_data.json` with a rolling backup (`planner_data.bak.json`).
- **1-Click, Zero-Popup Windows Launch** — Launches directly with no Command Prompt or PowerShell window flash via `Launch Ibex.vbs`, `IbexPlanner.pyw`, a Desktop shortcut, or a standalone PyInstaller `.exe`.

---

## How Ibex Works

```text
  Wake word / IBEX button / Ctrl+Shift+I / V
        │
        ▼
  [ MATERIALIZE ]  ──► Hologram scans in + plays local time-of-day greeting WAV
        │              (Echo Lockout active until playback finishes + 250 ms tail)
        ▼
  [ ACTIVE_WINDOW ] ◄──┐ Rolling 10.0s countdown ring
        │              │ • Silero VAD pauses timer when you speak (480 ms pre-roll)
        │              │ • faster-whisper transcribes locally
        │              │ • Deterministic parser updates planner & saves JSON
        │              └─► Plays "Complete." (Echo Lockout) → resets timer to 10.0s
        │
        ├── 10.0s silence OR "Shut down" / "Dismiss" / Esc
        ▼
  [ DEMATERIALIZE ] ──► Laser fade-out → stops WebGL loop (0% idle GPU) → [ STANDBY ]
```

---

## Voice Commands & Examples

Ibex accepts **any task or appointment topic** as long as your phrase includes **either** a command verb (`add`, `schedule`, `book`, `create`, `set`, `remind me to`) **or** a date/time (`today`, `tomorrow`, `friday`, `next week monday`, `on the 1st`, `at 15:30`, `half past 3`, `noon`, etc.).

### Adding Tasks & Appointments
| What You Say | Result |
| --- | --- |
| `"Add a doctor's appointment next week monday at 15:30"` | **Doctor's appointment** · Next Monday `15:30` · `Clinical` · `Priority` |
| `"Schedule thesis review tomorrow at 9 am"` | **Thesis review** · Tomorrow `09:00` · `Research` |
| `"Remind me to pay rent on the 1st"` | **Pay rent** · Upcoming 1st (all-day) · `Personal` |
| `"Add urgent deadline submission friday at 17 00"` | **Urgent deadline submission** · Friday `17:00` · `Work` · `Critical` |
| `"Go shopping tomorrow at 2 pm"` | **Go shopping** · Tomorrow `14:00` · `Personal` |
| `"Remind me to walk the dog at 18:00"` | **Walk the dog** · Today `18:00` · `Personal` |
| `"Dentist friday at 10 am"` | **Dentist** · Friday `10:00` · `Clinical` |
| `"Add buy groceries"` | **Buy groceries** · Today (all-day) · `Personal` |
| `"Add family dinner sunday at 6 pm"` | **Family dinner** · Sunday `18:00` · `Personal` |

### Managing & Dismissing
- **Complete an entry**: `"Complete walk the dog"`, `"Finish dentist"`, `"Mark done pay rent"`
- **Delete an entry**: `"Delete go shopping"`, `"Cancel doctor's appointment"`, `"Remove thesis review"`
- **Dismiss Ibex**: `"Shut down"`, `"Dismiss"`, `"Deactivate"`, `"Goodbye"`, `"That's all"`, or press **`Esc`**

### Auto-Classification
- **Categories**: `Clinical` (doctor, dentist, clinic, gym, appointment…), `Research` (thesis, paper, lab, grant…), `Work` (meeting, deadline, review, sprint, interview…), `Milestone` (launch, summit, exam, defense…), and `Personal` (default for everything else).
- **Priorities**: `Critical` (`urgent`, `critical`, `asap`, `deadline`, `exam`, `final`), `Priority` (`important`, `doctor`, `flight`, `interview`), or `Standard` (default).

---

## Keyboard Shortcuts

| Shortcut | Action |
| --- | --- |
| `Ctrl+Shift+I` or `V` | Activate Ibex hologram |
| `Esc` | Dismiss Ibex (or close open planner drawers) |
| `N` | New planner entry |
| `Y` | Dive into / ascend from 12-month matrix |
| `T` | Jump to Today |
| `/` | Global search |
| `A` | Toggle Arrange UI mode |

---

## Installation & 1-Click Setup (Windows 10/11)

**Requirements:** Windows 10/11 (x64), Python 3.11 or 3.12, Edge WebView2 Runtime (pre-installed on Windows 10/11).

### 1. Download
Click **Code → Download ZIP** on GitHub and extract, or clone:
```powershell
git clone https://github.com/igcook/Aether-Ibex.git
cd Aether-Ibex
```

### 2. One-Time Install & Voice Setup
```powershell
pip install -r requirements.txt
python scripts/generate_voice_assets.py
python scripts/setup_windows_1click.py
```
- `scripts/generate_voice_assets.py` generates the 4 local WAV voice prompts (`greet_morning.wav`, `greet_afternoon.wav`, `greet_evening.wav`, `complete.wav`) using `kokoro-onnx`, `edge-tts`, or offline Windows SAPI5 (`pyttsx3`).
- `scripts/setup_windows_1click.py` creates a **`Ibex Planner`** shortcut on your Desktop that launches with zero console popups (you can also pin it to your Taskbar).

### 3. 1-Click Launch (No Console Window)
- Double-click **`Ibex Planner`** on your Desktop, **or**
- Double-click **`Launch Ibex.vbs`** (or **`IbexPlanner.pyw`**) inside the repository folder.

Logs are written silently to `%APPDATA%\IbexPlanner\ibex.log`.

---

## Optional: Build a Standalone Windows `.exe`

Package everything into a single `--onedir --windowed` Windows build:
```powershell
pyinstaller --clean build_exe.spec
```
Output executable: **`dist\IbexPlanner\IbexPlanner.exe`** (automatically picked up by `Launch Ibex.vbs` and `scripts/setup_windows_1click.py`).

---

## Customization

- **Custom `"Hey Ibex"` Wake Word**: By default, Ibex uses openWakeWord's bundled `hey_jarvis` model until a custom model is provided. Train `hey_ibex.onnx` via openWakeWord's training notebook and drop it into `assets/models/hey_ibex.onnx` — it is detected automatically on next launch.
- **Custom 3D Hologram Bust**: Drop any shoulders-up `.glb` mesh into `assets/models/ibex_bust.glb`. Ibex automatically normalizes it, applies the hologram GLSL shader, and binds jaw/mouth morph targets (`jawOpen`, `viseme_aa`, `mouthOpen`). When absent, the built-in procedural CyberLife android bust is used with zero network requests.

---

## Running Tests

```powershell
pytest -v
```
Runs the deterministic command-parser, atomic storage, and 4-state machine unit test suites (`tests/test_command_parser.py` and `tests/test_state_machine.py`).