from __future__ import annotations

import asyncio
import hashlib
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import AnyHttpUrl, BaseModel, Field
from starlette.background import BackgroundTask

from api.model_download import SILERO_MODEL_URL, ensure_silero_model
from api.tts import MODEL_PATH, tts_silero

logger = logging.getLogger("flugel.tts_service")
_synthesis_lock = asyncio.Lock()
CURRENT_MODEL_PATH: Path | None = None


class ModelConfigRequest(BaseModel):
    model_url: AnyHttpUrl


def _model_path_for_url(model_url: str) -> Path:
    if model_url == SILERO_MODEL_URL:
        return MODEL_PATH
    digest = hashlib.sha256(model_url.encode("utf-8")).hexdigest()[:12]
    return MODEL_PATH.with_name(f"{MODEL_PATH.stem}-{digest}{MODEL_PATH.suffix}")


def _current_model_path() -> Path:
    return CURRENT_MODEL_PATH or MODEL_PATH


@asynccontextmanager
async def lifespan(app: FastAPI):
    model_url = os.getenv("SILERO_TTS_MODEL_URL", SILERO_MODEL_URL)
    model_path = _model_path_for_url(model_url)
    await asyncio.to_thread(ensure_silero_model, model_path, model_url)
    global CURRENT_MODEL_PATH
    CURRENT_MODEL_PATH = model_path
    yield


app = FastAPI(title="Flugel TTS Service", lifespan=lifespan)


class SynthesisRequest(BaseModel):
    text: str = Field(min_length=1, max_length=10000)


@app.get("/health")
def health() -> dict[str, str]:
    if not _current_model_path().is_file():
        raise HTTPException(status_code=503, detail="Silero model is not installed")
    return {"status": "ok", "service": "flugel-tts"}


@app.post("/configure")
async def configure_model(request: ModelConfigRequest) -> dict[str, str]:
    model_url = str(request.model_url)
    model_path = _model_path_for_url(model_url)
    try:
        async with _synthesis_lock:
            await asyncio.to_thread(ensure_silero_model, model_path, model_url)
            global CURRENT_MODEL_PATH
            CURRENT_MODEL_PATH = model_path
    except Exception as exc:
        logger.exception("Could not install requested Silero model")
        raise HTTPException(
            status_code=502,
            detail="Не удалось загрузить модель синтеза речи",
        ) from exc
    return {"model_url": model_url, "model_path": str(model_path)}


@app.post("/synthesize")
async def synthesize(request: SynthesisRequest) -> FileResponse:
    model_path = _current_model_path()
    if not model_path.is_file():
        raise HTTPException(status_code=503, detail="Silero model is not installed")
    try:
        async with _synthesis_lock:
            if model_path == MODEL_PATH:
                result = await asyncio.to_thread(tts_silero, request.text)
            else:
                result = await asyncio.to_thread(
                    tts_silero,
                    request.text,
                    None,
                    model_path,
                )
    except Exception as exc:
        logger.exception("Speech synthesis failed")
        raise HTTPException(status_code=503, detail="Speech synthesis failed") from exc

    audio_path = Path(result.audio_path)
    if not audio_path.is_file() or audio_path.stat().st_size == 0:
        raise HTTPException(status_code=502, detail="TTS returned an empty audio file")
    return FileResponse(
        audio_path,
        media_type="audio/wav",
        filename="flugel-answer.wav",
        background=BackgroundTask(audio_path.unlink, missing_ok=True),
    )
