import hashlib
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

import httpx
from fastapi import FastAPI, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

from core.cache import TTLCache
from core.logger import JarvisLogger
from core.whitelist import WhitelistStore

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SERVICE_ROOT = Path(__file__).resolve().parent
LLM_URL = os.getenv("FLUGEL_LLM_URL", "http://127.0.0.1:8006").rstrip("/")
MAX_AUDIO_BYTES = 15 * 1024 * 1024
DEFAULT_LLM_MODEL = os.getenv(
    "FLUGEL_LLM_MODEL",
    "nvidia/nemotron-3-ultra-550b-a55b:free",
)


def _completion_cache_key(
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]],
    model: str = DEFAULT_LLM_MODEL,
    is_local_model: bool = False,
    ollama_base_url: str = "http://localhost:11434",
) -> str:
    serialized = json.dumps(
        {
            "messages": messages,
            "tools": tools,
            "model": model,
            "is_local_model": is_local_model,
            "ollama_base_url": ollama_base_url,
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    digest = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
    return f"completion:{digest}"


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.http_client = httpx.AsyncClient(timeout=180.0, trust_env=False)
    app.state.llm_cache = TTLCache(
        name="llm",
        persist_path=SERVICE_ROOT / "data" / "llm_cache.json",
    )
    app.state.whitelist = WhitelistStore(
        PROJECT_ROOT / "apps.json",
        cache=TTLCache(name="apps-whitelist", default_ttl=300),
    )
    try:
        yield
    finally:
        await app.state.http_client.aclose()
        JarvisLogger.close()


app = FastAPI(title="Flugel LLM Cache Service", lifespan=lifespan)


class ChatRequest(BaseModel):
    system_prompt: str
    user_prompt: str
    timeout_seconds: float = Field(default=120, gt=0, le=600)
    model: str = Field(default=DEFAULT_LLM_MODEL)
    is_local_model: bool = False
    ollama_base_url: str = "http://localhost:11434"


class CompletionRequest(BaseModel):
    messages: list[dict[str, Any]] = Field(min_length=1)
    tools: list[dict[str, Any]] = Field(min_length=1)
    timeout_seconds: float = Field(default=150, gt=0, le=600)
    model: str = Field(default=DEFAULT_LLM_MODEL)
    is_local_model: bool = False
    ollama_base_url: str = "http://localhost:11434"


class ArchiveMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=20000)
    tool_outputs: list[dict[str, Any]] | None = None


class ArchiveRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=128)
    title: str = Field(default="Новый чат", max_length=120)
    messages: list[ArchiveMessage] = Field(min_length=1, max_length=200)


class AppCheckRequest(BaseModel):
    application: str = Field(min_length=1)
    executable: str | None = None
    path: str | None = None


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "flugel-llm-cache"}


@app.post("/apps/check")
def check_application(request: AppCheckRequest) -> dict[str, Any]:
    if not request.application.strip():
        raise HTTPException(status_code=422, detail="Application name cannot be empty")
    if not request.executable and not request.path:
        raise HTTPException(
            status_code=422,
            detail="Provide an executable name or path",
        )

    allowed, matched_application = app.state.whitelist.check(
        name=request.executable,
        path=request.path,
        application=request.application,
    )
    return {"allowed": allowed, "application": matched_application}


@app.post("/chat")
async def chat(request: ChatRequest) -> dict[str, Any]:
    cache_key = hashlib.md5(
        json.dumps(
            {
                "system_prompt": request.system_prompt,
                "user_prompt": request.user_prompt,
                "model": request.model,
                "is_local_model": request.is_local_model,
                "ollama_base_url": request.ollama_base_url,
            },
            ensure_ascii=False,
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()
    cached_content = app.state.llm_cache.get(cache_key)
    if cached_content is not None:
        return {"content": cached_content, "cached": True}

    try:
        response = await app.state.http_client.post(
            f"{LLM_URL}/chat",
            json={
                "system_prompt": request.system_prompt,
                "user_prompt": request.user_prompt,
                "timeout_seconds": request.timeout_seconds,
                "model": request.model,
                "is_local_model": request.is_local_model,
                "ollama_base_url": request.ollama_base_url,
            },
            timeout=request.timeout_seconds + 5,
        )
    except httpx.TimeoutException as exc:
        raise HTTPException(status_code=504, detail="LLM request timed out") from exc
    except httpx.RequestError as exc:
        raise HTTPException(status_code=503, detail="Flugel LLM service is unavailable") from exc

    try:
        response_data = response.json()
    except ValueError as exc:
        raise HTTPException(status_code=502, detail="Flugel LLM returned a non-JSON response") from exc
    if response.status_code >= 400:
        detail = response_data.get("detail") if isinstance(response_data, dict) else None
        raise HTTPException(status_code=response.status_code, detail=detail or "LLM request failed")

    content = response_data.get("content") if isinstance(response_data, dict) else None
    if not isinstance(content, str):
        raise HTTPException(status_code=502, detail="Flugel LLM returned no text")
    app.state.llm_cache.set(cache_key, content)
    app.state.llm_cache.save()
    return {"content": content, "cached": False}


@app.post("/completion")
async def completion(request: CompletionRequest) -> dict[str, Any]:
    cache_key = _completion_cache_key(
        request.messages,
        request.tools,
        request.model,
        request.is_local_model,
        request.ollama_base_url,
    )
    cached_message = app.state.llm_cache.get(cache_key)
    if cached_message is not None:
        return {"message": cached_message, "cached": True}

    try:
        response = await app.state.http_client.post(
            f"{LLM_URL}/completion",
            json={
                "messages": request.messages,
                "tools": request.tools,
                "timeout_seconds": request.timeout_seconds,
                "model": request.model,
                "is_local_model": request.is_local_model,
                "ollama_base_url": request.ollama_base_url,
            },
            timeout=request.timeout_seconds + 5,
        )
    except httpx.TimeoutException as exc:
        raise HTTPException(status_code=504, detail="LLM completion timed out") from exc
    except httpx.RequestError as exc:
        raise HTTPException(
            status_code=503,
            detail="Flugel LLM service is unavailable",
        ) from exc

    try:
        response_data = response.json()
    except ValueError as exc:
        raise HTTPException(status_code=502, detail="Flugel LLM returned a non-JSON response") from exc
    if response.status_code >= 400:
        detail = response_data.get("detail") if isinstance(response_data, dict) else None
        raise HTTPException(status_code=response.status_code, detail=detail or "LLM completion failed")

    message = response_data.get("message") if isinstance(response_data, dict) else None
    if not isinstance(message, dict):
        raise HTTPException(status_code=502, detail="Flugel LLM returned an invalid message")
    app.state.llm_cache.set(cache_key, message)
    app.state.llm_cache.save()
    return {"message": message, "cached": False}


@app.post("/transcribe")
async def transcribe_audio(file: UploadFile = File(...)) -> dict[str, Any]:
    filename = Path(file.filename or "").name
    if Path(filename).suffix.casefold() != ".mp3":
        raise HTTPException(status_code=415, detail="Upload an MP3 file")

    audio = await file.read(MAX_AUDIO_BYTES + 1)
    if len(audio) > MAX_AUDIO_BYTES:
        raise HTTPException(status_code=413, detail="MP3 file exceeds the 15 MB limit")
    if not audio:
        raise HTTPException(status_code=422, detail="MP3 file is empty")

    cache_key = "transcription:" + hashlib.sha256(audio).hexdigest()
    cached_text = app.state.llm_cache.get(cache_key)
    if cached_text is not None:
        return {"text": cached_text, "cached": True}

    try:
        response = await app.state.http_client.post(
            f"{LLM_URL}/transcribe",
            files={"file": (filename, audio, "audio/mpeg")},
            timeout=190.0,
        )
    except httpx.TimeoutException as exc:
        raise HTTPException(status_code=504, detail="Audio transcription timed out") from exc
    except httpx.RequestError as exc:
        raise HTTPException(status_code=503, detail="Flugel LLM service is unavailable") from exc

    try:
        response_data = response.json()
    except ValueError as exc:
        raise HTTPException(status_code=502, detail="Flugel LLM returned a non-JSON transcription") from exc
    if response.status_code >= 400:
        detail = response_data.get("detail") if isinstance(response_data, dict) else None
        raise HTTPException(status_code=response.status_code, detail=detail or "Transcription failed")

    transcript = response_data.get("text") if isinstance(response_data, dict) else None
    if not isinstance(transcript, str) or not transcript.strip():
        raise HTTPException(status_code=502, detail="Flugel LLM returned an empty transcription")

    app.state.llm_cache.set(cache_key, transcript)
    app.state.llm_cache.save()
    return {"text": transcript, "cached": False}


@app.post("/conversations/archive")
def archive_conversation(request: ArchiveRequest) -> dict[str, Any]:
    messages = [
        message.model_dump(exclude_none=True)
        for message in request.messages
    ]
    transcript = "\n\n".join(
        f"{message['role']}: {message['content']}"
        for message in messages
    )
    cache_key = f"conversation:{request.session_id}"
    app.state.llm_cache.set(
        cache_key,
        {
            "session_id": request.session_id,
            "title": request.title,
            "messages": messages,
            "transcript": transcript,
        },
        ttl=0,
    )
    app.state.llm_cache.save()
    return {"archived": True, "cache_key": cache_key, "message_count": len(messages)}