# api/tts_worker.py
import logging
import os
import tempfile
import uuid
from pathlib import Path

from PySide6.QtCore import QObject, Signal, Slot

log = logging.getLogger("tts_worker")

BASE_DIR = Path(__file__).resolve().parent.parent
MODEL_PATH = BASE_DIR / "models" / "v5_ru.pt"
SPEAKER = "eugene"


class TTSWorker(QObject):
    finished = Signal(str)   # путь к wav
    failed   = Signal(str)
    log      = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._model = None

    @Slot()
    def init_model(self) -> None:
        try:
            if not MODEL_PATH.exists():
                self.failed.emit(f"Silero model not found: {MODEL_PATH}")
                return
            self.log.emit(f"Загружаю Silero модель из {MODEL_PATH}...")
            import torch
            self._model = torch.package.PackageImporter(str(MODEL_PATH)).load_pickle(
                "tts_models", "model"
            )
            self._model.to(torch.device("cpu"))
            self.log.emit("Silero модель готова")
        except Exception as e:
            log.exception("TTS init failed")
            self.failed.emit(f"TTS init failed: {e}")

    @Slot(str)
    def synthesize(self, text: str) -> None:
        if self._model is None:
            self.failed.emit("TTS модель не инициализирована")
            return
        try:
            import torch  # noqa: F401
            import soundfile as sf

            self.log.emit(f"Синтез: «{text[:50]}...»")
            audio = self._model.apply_tts(
                text=text,
                speaker=SPEAKER,
                sample_rate=48000,
            )
            out_dir = os.path.join(tempfile.gettempdir(), "flugel_tts")
            os.makedirs(out_dir, exist_ok=True)
            out_path = os.path.join(out_dir, f"tts_{uuid.uuid4().hex}.wav")
            sf.write(out_path, audio.numpy(), 48000)
            self.log.emit(f"TTS готов: {out_path}")
            self.finished.emit(out_path)
        except Exception as e:
            log.exception("TTS synthesize failed")
            self.failed.emit(f"TTS error: {e}")