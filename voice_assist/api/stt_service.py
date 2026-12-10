from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import shutil
import subprocess
import tempfile
import wave
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from pydantic import AnyHttpUrl, BaseModel, Field

from api.model_download import VOSK_MODEL_URL, ensure_vosk_model
from api.stt import DEFAULT_MODEL_PATH, stt_vosk

logger = logging.getLogger("flugel.stt_service")
MAX_AUDIO_BYTES = 15 * 1024 * 1024
CURRENT_MODEL_PATH: Path | None = None


class ModelConfigRequest(BaseModel):
    model_url: AnyHttpUrl


def _model_path_for_url(model_url: str) -> Path:
    default_path = Path(DEFAULT_MODEL_PATH)
    if model_url == VOSK_MODEL_URL:
        return default_path
    digest = hashlib.sha256(model_url.encode("utf-8")).hexdigest()[:12]
    return default_path.with_name(f"{default_path.name}-{digest}")


def _current_model_path() -> Path:
    return CURRENT_MODEL_PATH or Path(DEFAULT_MODEL_PATH)

@asynccontextmanager
async def lifespan(app: FastAPI):
    model_url = os.getenv("VOSK_MODEL_URL", VOSK_MODEL_URL)
    model_path = _model_path_for_url(model_url)
    await asyncio.to_thread(ensure_vosk_model, model_path, model_url)
    global CURRENT_MODEL_PATH
    CURRENT_MODEL_PATH = model_path
    yield


app = FastAPI(title="Flugel STT Service", lifespan=lifespan)


@app.get("/health")
def health() -> dict[str, str]:
    if not _current_model_path().is_dir():
        raise HTTPException(status_code=503, detail="Vosk model is not installed")
    return {"status": "ok", "service": "flugel-stt"}


@app.post("/configure")
async def configure_model(request: ModelConfigRequest) -> dict[str, str]:
    model_url = str(request.model_url)
    model_path = _model_path_for_url(model_url)
    try:
        await asyncio.to_thread(ensure_vosk_model, model_path, model_url)
    except Exception as exc:
        logger.exception("Could not install requested Vosk model")
        raise HTTPException(
            status_code=502,
            detail="Не удалось загрузить модель распознавания речи",
        ) from exc

    global CURRENT_MODEL_PATH
    CURRENT_MODEL_PATH = model_path
    return {"model_url": model_url, "model_path": str(model_path)}


def _convert_mp3(source: Path, destination: Path) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        raise HTTPException(
            status_code=415,
            detail="MP3 conversion requires ffmpeg; use WAV or install ffmpeg",
        )
    try:
        subprocess.run(
            [
                ffmpeg,
                "-nostdin",
                "-v",
                "error",
                "-y",
                "-i",
                str(source),
                "-ac",
                "1",
                "-ar",
                "16000",
                "-sample_fmt",
                "s16",
                str(destination),
            ],
            check=True,
            capture_output=True,
            timeout=30,
        )
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(status_code=422, detail="Audio conversion timed out") from exc
    except subprocess.CalledProcessError as exc:
        raise HTTPException(status_code=422, detail="Could not decode the audio file") from exc
    except OSError as exc:
        raise HTTPException(status_code=503, detail="Could not start ffmpeg") from exc


@app.post("/transcribe")
async def transcribe_audio(file: UploadFile = File(...)) -> dict[str, object]:
    suffix = Path(file.filename or "").suffix.casefold()
    if suffix not in {".wav", ".mp3"}:
        raise HTTPException(status_code=415, detail="Upload a WAV or MP3 audio file")

    audio = await file.read(MAX_AUDIO_BYTES + 1)
    if len(audio) > MAX_AUDIO_BYTES:
        raise HTTPException(status_code=413, detail="Audio file exceeds the 15 MB limit")
    if not audio:
        raise HTTPException(status_code=422, detail="Audio file is empty")
    model_path = _current_model_path()
    if not model_path.is_dir():
        raise HTTPException(status_code=503, detail="Vosk model is not installed")

    with tempfile.TemporaryDirectory(prefix="flugel-stt-") as directory:
        source = Path(directory) / f"input{suffix}"
        source.write_bytes(audio)
        wav_path = source
        if suffix == ".mp3":
            wav_path = Path(directory) / "converted.wav"
            await asyncio.to_thread(_convert_mp3, source, wav_path)
        else:
            try:
                with wave.open(str(source), "rb") as wav_file:
                    if wav_file.getnchannels() != 1 or wav_file.getsampwidth() != 2:
                        raise HTTPException(
                            status_code=422,
                            detail="WAV audio must be mono 16-bit PCM",
                        )
            except (wave.Error, OSError) as exc:
                raise HTTPException(status_code=422, detail="Invalid WAV audio file") from exc

        try:
            manager, task_id = await asyncio.to_thread(
                stt_vosk,
                str(wav_path),
                str(model_path),
            )
            try:
                result = await asyncio.to_thread(manager.get_result, task_id, timeout=60.0)
            finally:
                manager.forget(task_id)
        except (RuntimeError, TimeoutError) as exc:
            logger.exception("Speech recognition failed")
            raise HTTPException(status_code=503, detail="Speech recognition failed") from exc

    return asdict(result)
