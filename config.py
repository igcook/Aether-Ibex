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
ICONS_DIR = ASSETS_DIR / "icons"
ICON_ICO = ICONS_DIR / "ibex.ico"
ICON_PNG = ICONS_DIR / "ibex.png"

APPDATA_DIR = Path(os.environ.get("APPDATA", Path.home())) / "IbexPlanner"
APPDATA_DIR.mkdir(parents=True, exist_ok=True)
DATA_FILE = APPDATA_DIR / "planner_data.json"
BACKUP_DATA_FILE = APPDATA_DIR / "planner_data.bak.json"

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

# Planner schema enums (matched to frontend/index.html)
VALID_CATEGORIES = ("Work", "Research", "Clinical", "Personal", "Milestone")
VALID_PRIORITIES = ("Standard", "Priority", "Critical")
