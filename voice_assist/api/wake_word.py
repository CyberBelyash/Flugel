# api/wake_word.py

import json
import logging
import os
import queue
from pathlib import Path

import numpy as np
import sounddevice as sd
from PySide6.QtCore import QObject, Signal, Slot, QThread
from vosk import Model, KaldiRecognizer, SetLogLevel

log = logging.getLogger("wake_word")

BASE_DIR = Path(__file__).resolve().parent.parent
MODEL_PATH = os.getenv(
    "VOSK_MODEL_PATH",
    str(BASE_DIR / "models" / "vosk-model-small-ru-0.22"),
)


WAKE_GRAMMAR = json.dumps(
    ["слушай", "слушай [unk]", "[unk]"],
    ensure_ascii=False,
)

SAMPLE_RATE = 16000
CHUNK = 4000


class WakeWordListener(QObject):
    detected = Signal()
    log = Signal(str)
    failed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._running = False
        self._model = None
        self._audio_q: queue.Queue = queue.Queue()

    @Slot()
    def start(self) -> None:
        if self._running:
            return
        try:
            SetLogLevel(-1)
            if not os.path.isdir(MODEL_PATH):
                self.failed.emit(f"Vosk model not found: {MODEL_PATH}")
                return
            self.log.emit(f"WakeWord: загружаю модель из {MODEL_PATH}")
            self._model = Model(MODEL_PATH)
            self._running = True
            self.log.emit("WakeWord: слушаю «Слущай»...")
            self._loop()
        except Exception as e:
            log.exception("WakeWord failed")
            self.failed.emit(str(e))
            self._running = False

    def _loop(self) -> None:
        rec = KaldiRecognizer(self._model, SAMPLE_RATE, WAKE_GRAMMAR)
        rec.SetWords(False)

        def callback(indata, frames, time_info, status):
            if status:
                log.warning("audio status: %s", status)
            self._audio_q.put(bytes(indata))

        with sd.RawInputStream(
            samplerate=SAMPLE_RATE,
            blocksize=CHUNK,
            dtype="int16",
            channels=1,
            callback=callback,
        ):
            while self._running:
                try:
                    data = self._audio_q.get(timeout=0.5)
                except queue.Empty:
                    continue
                if rec.AcceptWaveform(data):
                    result = json.loads(rec.Result())
                    text = (result.get("text") or "").strip().lower()
                    if "слушай" in text:
                        self.log.emit(f"WakeWord: услышал «{text}»")
                        self.detected.emit()
                        import time
                        time.sleep(1.5)
    @Slot()
    def stop(self) -> None:
        self._running = False
        self.log.emit("WakeWord: остановлен")