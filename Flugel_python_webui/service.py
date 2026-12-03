import asyncio
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field


PROJECT_ROOT = Path(__file__).resolve().parents[1]
STATIC_DIR = Path(__file__).resolve().parent / "static"
ROUTER_URL = os.getenv("FLUGEL_ROUTER_URL", "http://127.0.0.1:8004").rstrip("/")
EXECUTOR_URL = os.getenv("FLUGEL_EXECUTOR_URL", "http://127.0.0.1:8005").rstrip("/")


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.http_client = httpx.AsyncClient(timeout=180.0, trust_env=False)
    try:
        yield
    finally:
        await app.state.http_client.aclose()


app = FastAPI(title="Flugel WebUI", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


class ChatRequest(BaseModel):
    messages: list["ChatMessage"] = Field(min_length=1, max_length=40)


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=10000)


class ChatArchiveRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=128)
    title: str = Field(min_length=1, max_length=120)
    messages: list[ChatMessage] = Field(min_length=1, max_length=200)


class ExecuteRequest(BaseModel):
    app_name: str = Field(min_length=1, max_length=128)


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
async def health() -> dict[str, dict[str, bool]]:
    targets = {
        "router": f"{ROUTER_URL}/health",
        "executor": f"{EXECUTOR_URL}/health",
        "llm": f"{os.getenv('FLUGEL_LLM_URL', 'http://127.0.0.1:8006').rstrip('/')}/health",
        "logs_cache": f"{os.getenv('FLUGEL_LOGS_CACHE_URL', 'http://127.0.0.1:8002').rstrip('/')}/health",
        "files_internet": f"{os.getenv('FLUGEL_FILES_INTERNET_URL', 'http://127.0.0.1:8003').rstrip('/')}/health",
    }

    async def check(name: str, url: str) -> tuple[str, bool]:
        try:
            response = await app.state.http_client.get(url, timeout=2.0)
            return name, response.status_code == 200
        except httpx.RequestError:
            return name, False

    statuses = await asyncio.gather(*(check(name, url) for name, url in targets.items()))
    return {"services": dict(statuses)}


@app.get("/api/apps")
def list_apps() -> dict[str, list[dict[str, str]]]:
    apps_path = PROJECT_ROOT / "apps.json"
    try:
        data = json.loads(apps_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=503, detail="Cannot read root apps.json") from exc

    applications = data.get("applications") if isinstance(data, dict) else None
    if not isinstance(applications, list):
        raise HTTPException(status_code=503, detail="Invalid root apps.json format")

    return {
        "apps": [
            {"name": application["name"]}
            for application in applications
            if isinstance(application, dict)
            and isinstance(application.get("name"), str)
            and application.get("enabled") is True
        ]
    }


@app.post("/api/chat")
async def chat(request: ChatRequest) -> dict[str, str]:
    messages = [
        {"role": message.role, "content": message.content.strip()}
        for message in request.messages
    ]
    payload = {
        "source": "llm",
        "action": "chat",
        "payload": {"messages": messages},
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

    return {"reply": result["content"]}


@app.post("/api/chats/archive")
async def archive_chat(request: ChatArchiveRequest) -> dict[str, Any]:
    messages = [message.model_dump() for message in request.messages]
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