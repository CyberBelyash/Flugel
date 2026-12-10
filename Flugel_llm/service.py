import base64
import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, UploadFile
from pydantic import AnyHttpUrl, BaseModel, Field

from llm_functions import DEFAULT_MODEL, llm_completion, llm_message, llm_transcribe


app = FastAPI(title="Flugel LLM Service")
MAX_AUDIO_BYTES = 15 * 1024 * 1024
STT_MODEL = os.getenv("FLUGEL_STT_MODEL", "google/gemma-3n-e2b-it:free")


class ChatRequest(BaseModel):
    system_prompt: str
    user_prompt: str
    timeout_seconds: float = Field(default=120, gt=0, le=600)
    model: str = Field(default=DEFAULT_MODEL, min_length=1, max_length=128)
    is_local_model: bool = False
    ollama_base_url: AnyHttpUrl = "http://localhost:11434"


class CompletionRequest(BaseModel):
    messages: list[dict[str, Any]] = Field(min_length=1)
    tools: list[dict[str, Any]] = Field(min_length=1)
    timeout_seconds: float = Field(default=150, gt=0, le=600)
    model: str = Field(default=DEFAULT_MODEL, min_length=1, max_length=128)
    is_local_model: bool = False
    ollama_base_url: AnyHttpUrl = "http://localhost:11434"


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "flugel-llm"}


@app.post("/chat")
def chat(request: ChatRequest) -> dict[str, Any]:
    if not request.is_local_model and not os.getenv("OPENROUTER_API_KEY"):
        raise HTTPException(status_code=503, detail="OPENROUTER_API_KEY is not configured")

    manager, task_id = llm_message(
        request.system_prompt,
        request.user_prompt,
        request.model,
        request.is_local_model,
        str(request.ollama_base_url).rstrip("/"),
    )
    try:
        content, reasoning_details = manager.get_result(
            task_id,
            timeout=request.timeout_seconds,
        )
        return {"content": content, "reasoning_details": reasoning_details}
    except TimeoutError as exc:
        raise HTTPException(status_code=504, detail="LLM request timed out") from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"LLM request failed: {type(exc).__name__}",
        ) from exc
    finally:
        manager.cleanup()


@app.post("/completion")
def completion(request: CompletionRequest) -> dict[str, Any]:
    if not request.is_local_model and not os.getenv("OPENROUTER_API_KEY"):
        raise HTTPException(status_code=503, detail="OPENROUTER_API_KEY is not configured")

    manager, task_id = llm_completion(
        request.messages,
        request.tools,
        request.model,
        request.is_local_model,
        str(request.ollama_base_url).rstrip("/"),
    )
    try:
        message = manager.get_result(task_id, timeout=request.timeout_seconds)
        return {"message": message}
    except TimeoutError as exc:
        raise HTTPException(status_code=504, detail="LLM completion timed out") from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"LLM completion failed: {type(exc).__name__}: {exc}",
        ) from exc
    finally:
        manager.cleanup()


@app.post("/transcribe")
async def transcribe(file: UploadFile = File(...)) -> dict[str, str]:
    if Path(file.filename or "").suffix.casefold() != ".mp3":
        raise HTTPException(status_code=415, detail="Upload an MP3 file")
    audio = await file.read(MAX_AUDIO_BYTES + 1)
    if len(audio) > MAX_AUDIO_BYTES:
        raise HTTPException(status_code=413, detail="MP3 file exceeds the 15 MB limit")
    if not audio:
        raise HTTPException(status_code=422, detail="MP3 file is empty")
    if not os.getenv("OPENROUTER_API_KEY"):
        raise HTTPException(status_code=503, detail="OPENROUTER_API_KEY is not configured")

    manager, task_id = llm_transcribe(base64.b64encode(audio).decode("ascii"), "mp3")
    try:
        transcript = manager.get_result(task_id, timeout=190)
        return {"text": transcript, "model": STT_MODEL}
    except TimeoutError as exc:
        raise HTTPException(status_code=504, detail="Audio transcription timed out") from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Audio transcription failed: {type(exc).__name__}: {exc}",
        ) from exc
    finally:
        manager.cleanup()