# api/stt.py

import json
import logging
import os
import time
import wave
from dataclasses import dataclass

from process_runner import isolated_process
from pathlib import Path

# Абсолютный путь к модели относительно файла stt.py
BASE_DIR = Path(__file__).resolve().parent.parent  # это папка voice_assist
DEFAULT_MODEL_PATH = os.getenv(
    "VOSK_MODEL_PATH",
    str(BASE_DIR / "models" / "vosk-model-small-ru-0.22"),
)
log = logging.getLogger("stt")

#DEFAULT_MODEL_PATH = os.getenv(
 #   "VOSK_MODEL_PATH",
 #   "models/vosk-model-small-ru-0.22",
#)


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

    model_path = model_path or DEFAULT_MODEL_PATH
    if not os.path.isdir(model_path):
        raise RuntimeError(f"Vosk model not found: {model_path!r}")

    model = Model(model_path)

    with wave.open(audio_path, "rb") as wf:
        if wf.getnchannels() != 1 or wf.getsampwidth() != 2:
            raise RuntimeError("Vosk expects mono 16-bit PCM wav")
        rec = KaldiRecognizer(model, wf.getframerate())
        rec.SetWords(False)

        started = time.time()
        chunks: list[str] = []
        while True:
            data = wf.readframes(4000)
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
@isolated_process
def stt_whisper_api(audio_path: str, language: str = "ru"):
    raise NotImplementedError("Whisper API пока не подключён")