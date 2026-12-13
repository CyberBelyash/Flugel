import asyncio
import logging
import os
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

import httpx
from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import AnyHttpUrl, BaseModel, Field


AUDIO_DIR = Path(__file__).resolve().parent / "data" / "voice_responses"
PROJECT_ROOT = Path(__file__).resolve().parents[1]
LOG_FILE = PROJECT_ROOT / "Flugel_logs_cache" / "logs" / "jarvis.log"
SERVICE_LOG_DIR = PROJECT_ROOT / "Flugel_logs_cache" / "logs"
SERVICE_LOGS = (
    ("llm", "Flugel LLM"),
    ("logs_cache", "Flugel LLM Cache"),
    ("executor", "Flugel Executor"),
    ("files_internet", "Flugel Files Internet"),
    ("router", "Flugel Router"),
    ("desktop_api", "Flugel Desktop API"),
    ("stt", "Flugel STT"),
    ("tts", "Flugel TTS"),
)
ROUTER_URL = os.getenv("FLUGEL_ROUTER_URL", "http://127.0.0.1:8004").rstrip("/")
EXECUTOR_URL = os.getenv("FLUGEL_EXECUTOR_URL", "http://127.0.0.1:8005").rstrip("/")
LOGS_CACHE_URL = os.getenv("FLUGEL_LOGS_CACHE_URL", "http://127.0.0.1:8002").rstrip("/")
STT_URL = os.getenv("FLUGEL_STT_URL", "http://127.0.0.1:8101").rstrip("/")
TTS_URL = os.getenv("FLUGEL_TTS_URL", "http://127.0.0.1:8102").rstrip("/")
MAX_AUDIO_BYTES = 15 * 1024 * 1024
AUDIO_RETENTION_SECONDS = 24 * 60 * 60
logger = logging.getLogger("FlugelDesktopAPI")


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.http_client = httpx.AsyncClient(timeout=180.0, trust_env=False)
    try:
        yield
    finally:
        await app.state.http_client.aclose()


app = FastAPI(title="Flugel Desktop API", lifespan=lifespan)


class ChatRequest(BaseModel):
    messages: list["ChatMessage"] = Field(min_length=1, max_length=40)
    audio_response: bool = False
    model: str = Field(
        default="nvidia/nemotron-3-ultra-550b-a55b:free",
        min_length=1,
        max_length=128,
        pattern=r"^[A-Za-z0-9._:/-]+$",
    )
    is_local_model: bool = False
    ollama_base_url: AnyHttpUrl = "http://localhost:11434"


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=10000)


class ChatArchiveMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=10000)
    tool_outputs: list[dict[str, Any]] | None = None


class ChatArchiveRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=128)
    title: str = Field(min_length=1, max_length=120)
    messages: list[ChatArchiveMessage] = Field(min_length=1, max_length=200)


class ExecuteRequest(BaseModel):
    app_name: str = Field(min_length=1, max_length=128)


class ModelSettingsRequest(BaseModel):
    stt_model_url: str = Field(min_length=1, max_length=2048)
    tts_model_url: str = Field(min_length=1, max_length=2048)


def _cleanup_old_audio() -> None:
    if not AUDIO_DIR.exists():
        return
    cutoff = time.time() - AUDIO_RETENTION_SECONDS
    for path in AUDIO_DIR.glob("*.wav"):
        try:
            if path.stat().st_mtime < cutoff:
                path.unlink()
        except OSError:
            logger.warning("Could not clean up expired audio file")


async def _synthesize_speech(text: str) -> Path:
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    _cleanup_old_audio()
    output_path = AUDIO_DIR / f"{uuid.uuid4().hex}.wav"
    try:
        response = await app.state.http_client.post(
            f"{TTS_URL}/synthesize",
            json={"text": text},
            timeout=120.0,
        )
    except httpx.TimeoutException as exc:
        raise RuntimeError("TTS service timed out") from exc
    except httpx.RequestError as exc:
        raise RuntimeError("TTS service is unavailable") from exc
    if response.status_code >= 400:
        try:
            detail = response.json().get("detail", "TTS request failed")
        except ValueError:
            detail = "TTS request failed"
        raise RuntimeError(detail)
    if not response.content:
        raise RuntimeError("TTS returned an empty audio file")
    output_path.write_bytes(response.content)
    if not output_path.is_file() or output_path.stat().st_size == 0:
        raise RuntimeError("TTS returned an empty audio file")
    return output_path


@app.get("/api/audio/{filename}")
def download_audio(filename: str) -> FileResponse:
    if Path(filename).name != filename or not filename.endswith(".wav"):
        raise HTTPException(status_code=404, detail="Audio file not found")
    path = AUDIO_DIR / filename
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Audio file not found")
    return FileResponse(path, media_type="audio/wav", filename="flugel-answer.wav")


@app.get("/api/health")
async def health() -> dict[str, dict[str, bool]]:
    targets = {
        "router": f"{ROUTER_URL}/health",
        "executor": f"{EXECUTOR_URL}/health",
        "llm": f"{os.getenv('FLUGEL_LLM_URL', 'http://127.0.0.1:8006').rstrip('/')}/health",
        "logs_cache": f"{os.getenv('FLUGEL_LOGS_CACHE_URL', 'http://127.0.0.1:8002').rstrip('/')}/health",
        "files_internet": f"{os.getenv('FLUGEL_FILES_INTERNET_URL', 'http://127.0.0.1:8003').rstrip('/')}/health",
        "stt": f"{STT_URL}/health",
        "tts": f"{TTS_URL}/health",
    }

    async def check(name: str, url: str) -> tuple[str, bool]:
        try:
            response = await app.state.http_client.get(url, timeout=2.0)
            return name, response.status_code == 200
        except httpx.RequestError:
            return name, False

    statuses = await asyncio.gather(*(check(name, url) for name, url in targets.items()))
    return {"services": dict(statuses)}


@app.get("/api/logs")
def read_logs(limit: int = Query(default=500, ge=1, le=1000)) -> dict[str, Any]:
    if not LOG_FILE.is_file():
        return {
            "available": False,
            "lines": [],
            "message": f"Файл журнала пока не создан: {LOG_FILE.name}",
        }

    try:
        with LOG_FILE.open("rb") as log_file:
            log_file.seek(0, os.SEEK_END)
            end = log_file.tell()
            log_file.seek(max(0, end - 1024 * 1024))
            content = log_file.read().decode("utf-8", errors="replace")
    except OSError as exc:
        logger.exception("Could not read application log")
        raise HTTPException(status_code=500, detail="Не удалось прочитать журнал") from exc

    return {
        "available": True,
        "lines": content.splitlines()[-limit:],
        "message": "",
    }


@app.get("/api/startup/logs")
def read_startup_logs() -> dict[str, Any]:
    services = []
    for key, label in SERVICE_LOGS:
        path = SERVICE_LOG_DIR / f"{key}.log"
        lines: list[str] = []
        available = path.is_file()
        if available:
            try:
                with path.open("rb") as log_file:
                    log_file.seek(0, os.SEEK_END)
                    end = log_file.tell()
                    log_file.seek(max(0, end - 256 * 1024))
                    content = log_file.read().decode("utf-8", errors="replace")
                lines = content.splitlines()[-120:]
            except OSError as exc:
                logger.exception("Could not read startup log for %s", label)
                available = False
                lines = [f"Не удалось прочитать журнал: {type(exc).__name__}"]
        services.append({
            "key": key,
            "name": label,
            "available": available,
            "lines": lines,
        })
    return {"services": services}


@app.post("/api/settings/models")
async def configure_models(request: ModelSettingsRequest) -> dict[str, str]:
    settings = {
        "stt": (STT_URL, request.stt_model_url),
        "tts": (TTS_URL, request.tts_model_url),
    }

    async def configure(name: str, url: str, model_url: str) -> None:
        try:
            response = await app.state.http_client.post(
                f"{url}/configure",
                json={"model_url": model_url},
                timeout=180.0,
            )
        except httpx.TimeoutException as exc:
            raise HTTPException(
                status_code=504,
                detail=f"Истекло время ожидания настройки модели {name.upper()}",
            ) from exc
        except httpx.RequestError as exc:
            raise HTTPException(
                status_code=503,
                detail=f"Сервис {name.upper()} недоступен",
            ) from exc
        if response.status_code >= 400:
            try:
                error_data = response.json()
            except ValueError:
                error_data = {}
            detail = (
                error_data.get("detail", "Не удалось настроить модель")
                if isinstance(error_data, dict)
                else "Не удалось настроить модель"
            )
            raise HTTPException(status_code=response.status_code, detail=detail)

    await asyncio.gather(
        *(configure(name, url, model_url) for name, (url, model_url) in settings.items())
    )
    return {
        "stt_model_url": request.stt_model_url,
        "tts_model_url": request.tts_model_url,
    }


@app.get("/api/apps")
async def list_apps() -> dict[str, Any]:
    try:
        response = await app.state.http_client.get(f"{EXECUTOR_URL}/applications")
    except httpx.RequestError as exc:
        raise HTTPException(status_code=503, detail="Executor service is unavailable") from exc
    if response.status_code >= 400:
        raise HTTPException(status_code=503, detail="Could not load allowed applications")
    try:
        data = response.json()
    except ValueError as exc:
        raise HTTPException(status_code=502, detail="Executor returned non-JSON response") from exc
    return data


@app.get("/api/documents/points")
async def document_points() -> dict[str, Any]:
    files_url = os.getenv(
        "FLUGEL_FILES_INTERNET_URL",
        "http://127.0.0.1:8003",
    ).rstrip("/")
    try:
        response = await app.state.http_client.get(f"{files_url}/workspace/points")
    except httpx.RequestError as exc:
        raise HTTPException(status_code=503, detail="Workspace index is unavailable") from exc
    if response.status_code >= 400:
        raise HTTPException(status_code=503, detail="Could not load workspace vector index")
    try:
        return response.json()
    except ValueError as exc:
        raise HTTPException(status_code=502, detail="Files service returned non-JSON response") from exc


@app.post("/api/chat")
async def chat(request: ChatRequest) -> dict[str, Any]:
    messages = [
        {"role": message.role, "content": message.content.strip()}
        for message in request.messages
    ]
    payload = {
        "source": "llm",
        "action": "chat",
        "payload": {
            "messages": messages,
            "model": request.model,
            "is_local_model": request.is_local_model,
            "ollama_base_url": str(request.ollama_base_url).rstrip("/"),
        },
    }
    try:
        response = await app.state.http_client.post(f"{ROUTER_URL}/route", json=payload)
    except httpx.TimeoutException as exc:
        raise HTTPException(status_code=504, detail="Assistant request timed out") from exc
    except httpx.RequestError as exc:
        raise HTTPException(status_code=502, detail="Flugel Router is unavailable") from exc

    try:
        data = response.json()
    except ValueError as exc:
        response_body = response.text.strip()
        detail = f"Flugel Router returned non-JSON HTTP {response.status_code}"
        if response_body:
            detail = f"{detail}: {response_body[:500]}"
        raise HTTPException(status_code=502, detail=detail) from exc

    result = data.get("result") if isinstance(data, dict) else None
    if response.status_code >= 400:
        detail = result.get("detail") if isinstance(result, dict) else None
        if not detail and isinstance(data, dict):
            detail = data.get("detail")
        raise HTTPException(status_code=response.status_code, detail=detail or "Assistant request failed")

    if not isinstance(result, dict) or not isinstance(result.get("content"), str):
        raise HTTPException(status_code=502, detail="Assistant returned no text")

    tool_outputs = result.get("tool_outputs", [])
    if not isinstance(tool_outputs, list):
        raise HTTPException(status_code=502, detail="Assistant returned invalid tool outputs")
    response_data: dict[str, Any] = {
        "reply": result["content"],
        "tool_outputs": tool_outputs,
    }
    if request.audio_response:
        try:
            audio_path = await _synthesize_speech(result["content"])
            response_data["audio_url"] = f"/api/audio/{audio_path.name}"
        except Exception as exc:
            logger.warning("Could not synthesize reply audio: %s", type(exc).__name__)
            response_data["audio_error"] = "Не удалось создать WAV-озвучку ответа"
    return response_data


@app.post("/api/transcribe")
async def transcribe_audio(file: UploadFile = File(...)) -> dict[str, Any]:
    filename = Path(file.filename or "").name
    if Path(filename).suffix.casefold() not in {".mp3", ".wav"}:
        raise HTTPException(status_code=415, detail="Загрузите WAV- или MP3-файл")
    audio = await file.read(MAX_AUDIO_BYTES + 1)
    if len(audio) > MAX_AUDIO_BYTES:
        raise HTTPException(status_code=413, detail="Аудиофайл должен быть не больше 15 МБ")
    if not audio:
        raise HTTPException(status_code=422, detail="Аудиофайл пуст")

    try:
        response = await app.state.http_client.post(
            f"{STT_URL}/transcribe",
            files={
                "file": (
                    filename,
                    audio,
                    "audio/mpeg" if Path(filename).suffix.casefold() == ".mp3" else "audio/wav",
                )
            },
            timeout=90.0,
        )
    except httpx.TimeoutException as exc:
        raise HTTPException(status_code=504, detail="Транскрибация аудио превысила время ожидания") from exc
    except httpx.RequestError as exc:
        raise HTTPException(status_code=503, detail="Сервис STT недоступен") from exc

    try:
        response_data = response.json()
    except ValueError as exc:
        raise HTTPException(status_code=502, detail="Сервис транскрибации вернул некорректный ответ") from exc
    if response.status_code >= 400:
        detail = response_data.get("detail") if isinstance(response_data, dict) else None
        raise HTTPException(status_code=response.status_code, detail=detail or "Не удалось распознать речь")
    if not isinstance(response_data, dict) or not isinstance(response_data.get("text"), str):
        raise HTTPException(status_code=502, detail="В ответе нет распознанного текста")
    return response_data


@app.post("/api/chats/archive")
async def archive_chat(request: ChatArchiveRequest) -> dict[str, Any]:
    messages = [
        message.model_dump(exclude_none=True)
        for message in request.messages
    ]
    transcript = "\n\n".join(
        f"{message['role']}: {message['content']}"
        for message in messages
    )
    archive_payload = {
        "session_id": request.session_id,
        "title": request.title,
        "messages": messages,
    }
    logs_cache_url = os.getenv(
        "FLUGEL_LOGS_CACHE_URL",
        "http://127.0.0.1:8002",
    ).rstrip("/")
    files_url = os.getenv(
        "FLUGEL_FILES_INTERNET_URL",
        "http://127.0.0.1:8003",
    ).rstrip("/")

    try:
        cache_response = await app.state.http_client.post(
            f"{logs_cache_url}/conversations/archive",
            json=archive_payload,
        )
    except httpx.RequestError as exc:
        raise HTTPException(status_code=503, detail="Cache service is unavailable") from exc
    if cache_response.status_code >= 400:
        try:
            detail = cache_response.json().get("detail", "Could not archive chat")
        except ValueError:
            detail = "Could not archive chat"
        raise HTTPException(status_code=cache_response.status_code, detail=detail)

    vector_saved = False
    vector_error = None
    try:
        vector_response = await app.state.http_client.post(
            f"{files_url}/memory",
            json={
                "operation": "add",
                "text": transcript,
                "metadata": {
                    "kind": "chat_archive",
                    "session_id": request.session_id,
                    "title": request.title,
                },
            },
        )
        vector_data = vector_response.json()
        vector_saved = (
            vector_response.status_code < 400
            and isinstance(vector_data, dict)
            and vector_data.get("success") is True
        )
        if not vector_saved:
            vector_error = (
                vector_data.get("error", "Vector DB rejected the transcript")
                if isinstance(vector_data, dict)
                else "Invalid Vector DB response"
            )
    except (httpx.RequestError, ValueError) as exc:
        vector_error = f"Vector DB unavailable: {type(exc).__name__}"

    return {
        "archived": True,
        "cache_saved": True,
        "vector_db_saved": vector_saved,
        "vector_db_error": vector_error,
    }


@app.post("/api/execute")
async def execute(request: ExecuteRequest) -> dict[str, Any]:
    try:
        response = await app.state.http_client.post(
            f"{EXECUTOR_URL}/execute",
            json={"app_name": request.app_name},
        )
    except httpx.TimeoutException as exc:
        raise HTTPException(status_code=504, detail="Executor request timed out") from exc
    except httpx.RequestError as exc:
        raise HTTPException(status_code=502, detail="Flugel Executor is unavailable") from exc

    try:
        data = response.json()
    except ValueError as exc:
        raise HTTPException(status_code=502, detail="Invalid response from Flugel Executor") from exc
    if response.status_code >= 400:
        detail = data.get("detail") if isinstance(data, dict) else None
        raise HTTPException(status_code=response.status_code, detail=detail or "Application launch failed")
    return data