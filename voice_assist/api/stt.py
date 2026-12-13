# api/stt.py

import logging
import os
import time
import wave
import json
import ctypes
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path

from process_runner import isolated_process

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_MODEL_PATH = os.getenv(
    "VOSK_MODEL_PATH",
    str(BASE_DIR / "models" / "vosk-model-small-ru-0.22"),
)
log = logging.getLogger("stt")


@dataclass
class STTResponse:
    text: str
    language: str = "ru"
    confidence: float = 1.0
    duration_sec: float = 0.0


@isolated_process
def stt_vosk(audio_path: str, model_path: str | None = None) -> STTResponse:
    from vosk import Model, KaldiRecognizer, SetLogLevel

    SetLogLevel(-1)
    model_path = _windows_short_path(model_path or DEFAULT_MODEL_PATH)
    if not os.path.isdir(model_path):
        raise RuntimeError(f"Vosk model not found: {model_path!r}")
    model = Model(model_path)

    with wave.open(audio_path, "rb") as wav_file:
        if wav_file.getnchannels() != 1 or wav_file.getsampwidth() != 2:
            raise RuntimeError("Vosk expects mono 16-bit PCM wav")
        rec = KaldiRecognizer(model, wav_file.getframerate())
        rec.SetWords(False)

        started = time.time()
        chunks: list[str] = []
        while True:
            data = wav_file.readframes(4000)
            if not data:
                break
            if rec.AcceptWaveform(data):
                part = json.loads(rec.Result())
                if part.get("text"):
                    chunks.append(part["text"])
        final = json.loads(rec.FinalResult())
        if final.get("text"):
            chunks.append(final["text"])

    text = " ".join(chunks).strip()
    return STTResponse(
        text=text,
        language="ru",
        confidence=1.0 if text else 0.0,
        duration_sec=time.time() - started,
    )


def _windows_short_path(path: str) -> str:
    if os.name != "nt":
        return path
    kernel32 = ctypes.windll.kernel32
    kernel32.GetShortPathNameW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.LPWSTR,
        wintypes.DWORD,
    ]
    kernel32.GetShortPathNameW.restype = wintypes.DWORD
    absolute_path = os.path.abspath(path)
    required_size = kernel32.GetShortPathNameW(absolute_path, None, 0)
    if required_size <= 0:
        return absolute_path
    short_path = ctypes.create_unicode_buffer(required_size)
    if kernel32.GetShortPathNameW(absolute_path, short_path, required_size) == 0:
        return absolute_path
    return short_path.value


@isolated_process
def stt_whisper_api(audio_path: str, language: str = "ru"):
    raise NotImplementedError("Whisper API пока не подключён")