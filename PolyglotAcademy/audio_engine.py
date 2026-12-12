from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path
from typing import Any


class AudioError(Exception):
    """Raised when local speech generation or transcription is unavailable."""


PREFERRED_VOICES = {
    "german": ("Anna", "Petra"),
    "italian": ("Alice", "Luca"),
    "japanese": ("Kyoko", "Otoya"),
}


class AudioEngine:
    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config

    def select_voice(self, language: str) -> str:
        try:
            result = subprocess.run(
                ["say", "-v", "?"],
                check=True,
                capture_output=True,
                text=True,
                timeout=10,
            )
        except (FileNotFoundError, subprocess.SubprocessError) as exc:
            raise AudioError("macOS 'say' is unavailable; listening requires macOS speech voices.") from exc
        voices = result.stdout.splitlines()
        preferred = PREFERRED_VOICES.get(language.casefold(), ())
        for name in preferred:
            if any(line.startswith(f"{name} ") for line in voices):
                return name
        language_tags = {"german": "de_", "italian": "it_", "japanese": "ja_"}
        tag = language_tags.get(language.casefold())
        if tag:
            for line in voices:
                if tag in line:
                    return line.split()[0]
        if not voices:
            raise AudioError("No macOS speech voices were detected.")
        return voices[0].split()[0]

    def speak(self, text: str, language: str) -> None:
        voice = self.select_voice(language)
        with tempfile.TemporaryDirectory(prefix="polyglot-audio-") as directory:
            audio_path = Path(directory) / "lesson.aiff"
            try:
                subprocess.run(
                    ["say", "-v", voice, "-o", str(audio_path), text],
                    check=True,
                    capture_output=True,
                    text=True,
                    timeout=180,
                )
                subprocess.run(
                    ["afplay", str(audio_path)],
                    check=True,
                    capture_output=True,
                    text=True,
                    timeout=300,
                )
            except (FileNotFoundError, subprocess.SubprocessError) as exc:
                raise AudioError(f"Could not generate or play lesson audio: {exc}") from exc

    def record_and_transcribe(self) -> str:
        executable = Path(self.config["whisper_cpp_path"]).expanduser()
        model = Path(self.config["whisper_model_path"]).expanduser()
        if not executable.is_file():
            raise AudioError(f"whisper.cpp executable not found: {executable}")
        if not model.is_file():
            raise AudioError(f"whisper.cpp model not found: {model}")
        try:
            import sounddevice as sd
            from scipy.io import wavfile
        except ImportError as exc:
            raise AudioError("Install sounddevice and scipy to record speaking practice.") from exc
        seconds = int(self.config.get("recording_seconds", 15))
        if not 1 <= seconds <= 300:
            raise AudioError("recording_seconds must be between 1 and 300.")
        try:
            recording = sd.rec(seconds * 16_000, samplerate=16_000, channels=1, dtype="int16")
            sd.wait()
        except Exception as exc:
            raise AudioError(f"Microphone recording failed: {exc}") from exc
        with tempfile.TemporaryDirectory(prefix="polyglot-whisper-") as directory:
            audio_path = Path(directory) / "speaking.wav"
            wavfile.write(audio_path, 16_000, recording)
            try:
                result = subprocess.run(
                    [str(executable), "-m", str(model), "-f", str(audio_path), "-nt", "-np"],
                    check=True,
                    capture_output=True,
                    text=True,
                    timeout=600,
                )
            except (FileNotFoundError, subprocess.SubprocessError) as exc:
                raise AudioError(f"whisper.cpp transcription failed: {exc}") from exc
        transcript = result.stdout.strip()
        if not transcript:
            raise AudioError("whisper.cpp returned an empty transcript.")
        return transcript
