# api/tts.py
import logging
import os
import tempfile
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from process_runner import isolated_process

log = logging.getLogger("tts")

BASE_DIR = Path(__file__).resolve().parent.parent
MODEL_PATH = Path(
    os.getenv("SILERO_TTS_MODEL_PATH", str(BASE_DIR / "models" / "v5_ru.pt"))
)

_model = None
_loaded_model_path: Path | None = None
_spk ="eugene" #"aidar"


@dataclass
class TTSResponse:
    audio_path: str
    duration_sec: float = 0.0
    format: str = "wav"


#@isolated_process
def tts_silero(
    text: str,
    speaker: str = None,
    model_path: str | Path | None = None,
) -> TTSResponse:

    global _model, _loaded_model_path, _spk
    if speaker:
        _spk = speaker

    selected_model_path = Path(model_path) if model_path else MODEL_PATH
    if _model is None or _loaded_model_path != selected_model_path:
        if not selected_model_path.exists():
            raise RuntimeError(f"Silero model not found: {selected_model_path}")

        log.info(f"Loading Silero model from {selected_model_path} ...")
        import torch

        _model = torch.package.PackageImporter(str(selected_model_path)).load_pickle(
            "tts_models", "model"
        )
        _model.to(torch.device("cpu"))
        _loaded_model_path = selected_model_path
        log.info("Silero model loaded")

    import torch
    started = time.time()

    # Генерируем аудио
    audio = _model.apply_tts(
        text=text,
        speaker=_spk,
        sample_rate=48000,
    )

    out_dir = os.path.join(tempfile.gettempdir(), "flugel_tts")
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, f"tts_{uuid.uuid4().hex}.wav")

    import soundfile as sf
    sf.write(out_path, audio.numpy(), 48000)

    duration = time.time() - started
    log.info(f"TTS generated: {out_path} ({duration:.2f}s)")

    return TTSResponse(
        audio_path=out_path,
        duration_sec=duration,
        format="wav",
    )