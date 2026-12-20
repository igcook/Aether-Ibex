#!/usr/bin/env python3
"""
Generate the 4 local Ibex voice WAV assets in assets/audio/:
  - greet_morning.wav    -> "Good morning. How can I help?"
  - greet_afternoon.wav  -> "Good afternoon. How can I help?"
  - greet_evening.wav    -> "Good evening. How can I help?"
  - complete.wav         -> "Complete."

Backends tried in priority order:
  1. kokoro-onnx (offline neural, highest quality)
  2. edge-tts (build-time high quality neural voice, converted to mono 24kHz WAV)
  3. pyttsx3 (guaranteed offline Windows SAPI5 / local TTS fallback)
  4. espeak-ng / espeak (Linux offline CLI fallback)
  5. Pure-Python formant-chime placeholder WAV (last resort so assets always exist)
"""

from __future__ import annotations

import asyncio
import math
import shutil
import struct
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

PHRASES: dict[str, str] = {
    "greet_morning.wav": "Good morning. How can I help?",
    "greet_afternoon.wav": "Good afternoon. How can I help?",
    "greet_evening.wav": "Good evening. How can I help?",
    "complete.wav": "Complete.",
}


def try_kokoro(out_dir: Path) -> bool:
    try:
        from kokoro_onnx import Kokoro  # type: ignore
        import numpy as np
    except ImportError:
        return False

    model_candidates = [
        out_dir.parent / "models" / "kokoro-v1.0.onnx",
        Path("kokoro-v1.0.onnx"),
    ]
    voices_candidates = [
        out_dir.parent / "models" / "voices-v1.0.bin",
        Path("voices-v1.0.bin"),
    ]
    model_path = next((p for p in model_candidates if p.exists()), None)
    voices_path = next((p for p in voices_candidates if p.exists()), None)
    if not model_path or not voices_path:
        return False

    print("[voice] Using kokoro-onnx backend...")
    kokoro = Kokoro(str(model_path), str(voices_path))
    for filename, text in PHRASES.items():
        samples, sample_rate = kokoro.create(text, voice="am_michael", speed=1.02, lang="en-us")
        pcm = (np.clip(samples, -1.0, 1.0) * 32767.0).astype("<i2")
        with wave.open(str(out_dir / filename), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(int(sample_rate))
            wf.writeframes(pcm.tobytes())
        print(f"  Generated {filename}")
    return True


def _decode_mp3_to_wav(mp3_path: Path, wav_path: Path, sample_rate: int = 24000) -> bool:
    # Try PyAV (often pre-installed alongside faster-whisper)
    try:
        import av  # type: ignore

        container = av.open(str(mp3_path))
        resampler = av.AudioResampler(format="s16", layout="mono", rate=sample_rate)
        frames_bytes = bytearray()
        for frame in container.decode(audio=0):
            for resampled in resampler.resample(frame):
                frames_bytes.extend(bytes(resampled.planes[0]))
        container.close()
        with wave.open(str(wav_path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            wf.writeframes(bytes(frames_bytes))
        return True
    except Exception:
        pass

    # Try ffmpeg
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        res = subprocess.run(
            [ffmpeg, "-y", "-i", str(mp3_path), "-ac", "1", "-ar", str(sample_rate), "-f", "wav", str(wav_path)],
            capture_output=True,
        )
        return res.returncode == 0

    return False


def try_edge_tts(out_dir: Path) -> bool:
    try:
        import edge_tts  # type: ignore
    except ImportError:
        return False

    voices = ("en-GB-RyanNeural", "en-US-AndrewNeural")
    print(f"[voice] Using edge-tts backend ({voices[0]})...")

    async def _run() -> bool:
        with tempfile.TemporaryDirectory() as tmp:
            for idx, (filename, text) in enumerate(PHRASES.items()):
                if idx > 0:
                    await asyncio.sleep(0.8)
                mp3_path = Path(tmp) / f"{filename}.mp3"
                wav_path = out_dir / filename
                succeeded = False
                for attempt in range(3):
                    voice = voices[min(attempt, len(voices) - 1)]
                    try:
                        communicate = edge_tts.Communicate(text, voice=voice, rate="+0%")
                        await communicate.save(str(mp3_path))
                        if mp3_path.exists() and mp3_path.stat().st_size > 200:
                            if _decode_mp3_to_wav(mp3_path, wav_path):
                                print(f"  Generated {filename} ({voice}, {wav_path.stat().st_size:,} bytes)")
                                succeeded = True
                                break
                    except Exception as exc:
                        print(f"  [retry {attempt + 1}/3] {filename} ({voice}): {exc}", file=sys.stderr)
                        await asyncio.sleep(1.5)
                if not succeeded:
                    return False
        return True

    try:
        return asyncio.run(_run())
    except Exception as exc:
        print(f"[voice] edge-tts failed: {exc}", file=sys.stderr)
        return False


def try_windows_sapi_powershell(out_dir: Path) -> bool:
    """Zero-dependency offline Windows SAPI5 TTS via PowerShell System.Speech."""
    if sys.platform != "win32":
        return False
    print("[voice] Using built-in Windows SAPI5 (PowerShell System.Speech)...")
    for filename, text in PHRASES.items():
        wav_path = out_dir / filename
        safe_text = text.replace("'", "''")
        safe_path = str(wav_path).replace("'", "''")
        ps = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$s.Rate = 0; "
            f"$s.SetOutputToWaveFile('{safe_path}'); "
            f"$s.Speak('{safe_text}'); "
            "$s.Dispose()"
        )
        res = subprocess.run(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0 or not wav_path.exists() or wav_path.stat().st_size <= 44:
            return False
        print(f"  Generated {filename} ({wav_path.stat().st_size:,} bytes)")
    return True


def try_pyttsx3(out_dir: Path) -> bool:
    try:
        import pyttsx3  # type: ignore
    except ImportError:
        return False

    print("[voice] Using pyttsx3 backend...")
    try:
        engine = pyttsx3.init()
        engine.setProperty("rate", 172)
        for filename, text in PHRASES.items():
            wav_path = out_dir / filename
            engine.save_to_file(text, str(wav_path))
        engine.runAndWait()
        return all((out_dir / fn).exists() and (out_dir / fn).stat().st_size > 44 for fn in PHRASES)
    except Exception as exc:
        print(f"[voice] pyttsx3 failed: {exc}", file=sys.stderr)
        return False


def try_espeak(out_dir: Path) -> bool:
    espeak = shutil.which("espeak-ng") or shutil.which("espeak")
    if not espeak:
        return False
    print(f"[voice] Using {Path(espeak).name} backend...")
    for filename, text in PHRASES.items():
        wav_path = out_dir / filename
        res = subprocess.run(
            [espeak, "-v", "en-us+m3", "-s", "160", "-p", "46", "-w", str(wav_path), text],
            capture_output=True,
        )
        if res.returncode != 0 or not wav_path.exists():
            return False
        print(f"  Generated {filename}")
    return True


def generate_cyberlife_chime_fallback(out_dir: Path) -> None:
    """
    Pure-Python deterministic harmonic chime fallback (16kHz mono 16-bit WAV).
    Ensures all 4 WAV files exist and have clean audio envelopes for lip-sync even
    in minimal headless build environments without TTS engines installed.
    """
    print("[voice] Using pure-Python CyberLife acoustic placeholder fallback...")
    sr = 16000
    specs = {
        "greet_morning.wav": [(523.25, 0.18), (659.25, 0.18), (783.99, 0.24), (0.0, 0.10), (587.33, 0.20), (659.25, 0.30)],
        "greet_afternoon.wav": [(493.88, 0.18), (622.25, 0.18), (739.99, 0.24), (0.0, 0.10), (554.37, 0.20), (622.25, 0.30)],
        "greet_evening.wav": [(440.00, 0.18), (554.37, 0.18), (659.25, 0.24), (0.0, 0.10), (493.88, 0.20), (554.37, 0.30)],
        "complete.wav": [(587.33, 0.14), (880.00, 0.28)],
    }
    for filename, notes in specs.items():
        samples = bytearray()
        for freq, dur in notes:
            n = int(sr * dur)
            for i in range(n):
                t = i / sr
                env = math.sin(math.pi * i / max(1, n - 1)) ** 0.7
                if freq <= 0:
                    val = 0.0
                else:
                    val = (
                        0.55 * math.sin(2 * math.pi * freq * t)
                        + 0.25 * math.sin(2 * math.pi * freq * 1.5 * t)
                        + 0.12 * math.sin(2 * math.pi * freq * 2.0 * t)
                    ) * env * 0.45
                samples.extend(struct.pack("<h", int(max(-32767, min(32767, val * 32767)))))
        with wave.open(str(out_dir / filename), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(bytes(samples))
        print(f"  Generated {filename}")


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    out_dir = root / "assets" / "audio"
    out_dir.mkdir(parents=True, exist_ok=True)

    for backend in (try_kokoro, try_edge_tts, try_windows_sapi_powershell, try_pyttsx3, try_espeak):
        if backend(out_dir):
            print("[voice] Voice assets generated successfully.")
            return 0

    generate_cyberlife_chime_fallback(out_dir)
    print("[voice] Placeholder WAV assets generated. Re-run with edge-tts, kokoro-onnx, or pyttsx3 on Windows for spoken voice.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
