import json
import os
import subprocess
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field


PROJECT_ROOT = Path(__file__).resolve().parents[1]
APPS_FILE = PROJECT_ROOT / "apps.json"


class ExecuteRequest(BaseModel):
    app_name: str = Field(min_length=1, max_length=128)
    arguments: list[str] = Field(default_factory=list, max_length=32)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.http_client = httpx.AsyncClient(timeout=5.0, trust_env=False)
    try:
        yield
    finally:
        await app.state.http_client.aclose()


app = FastAPI(title="Flugel Executor", lifespan=lifespan)


def _find_application(app_name: str) -> dict[str, Any]:
    try:
        data = json.loads(APPS_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=503, detail="Cannot read root apps.json") from exc

    applications = data.get("applications") if isinstance(data, dict) else None
    if not isinstance(applications, list):
        raise HTTPException(status_code=503, detail="Invalid root apps.json format")

    for application in applications:
        if (
            isinstance(application, dict)
            and isinstance(application.get("name"), str)
            and application["name"].casefold() == app_name.strip().casefold()
        ):
            if application.get("enabled") is not True:
                raise HTTPException(status_code=403, detail="Application is disabled")
            return application

    raise HTTPException(status_code=403, detail="Application is not allowlisted")


def _resolve_executable(application: dict[str, Any]) -> Path:
    executable_names = {
        Path(name).name.casefold()
        for name in application.get("executables", [])
        if isinstance(name, str)
    }
    configured_paths = application.get("paths", [])
    if not isinstance(configured_paths, list):
        configured_paths = []

    for configured_path in configured_paths:
        if not isinstance(configured_path, str):
            continue
        candidate = Path(configured_path)
        if not candidate.is_absolute():
            continue
        try:
            resolved = candidate.resolve(strict=True)
        except (OSError, RuntimeError):
            continue
        if (
            resolved.is_file()
            and resolved.suffix.casefold() == ".exe"
            and resolved.name.casefold() in executable_names
        ):
            return resolved

    raise HTTPException(
        status_code=403,
        detail="Allowlisted application has no existing absolute .exe path",
    )


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "flugel-executor"}


@app.post("/execute")
async def execute(request: ExecuteRequest, http_request: Request) -> dict[str, Any]:
    application = _find_application(request.app_name)
    executable = _resolve_executable(application)
    logs_cache_url = os.getenv(
        "FLUGEL_LOGS_CACHE_URL",
        "http://127.0.0.1:8002",
    ).rstrip("/")

    try:
        authorization = await http_request.app.state.http_client.post(
            f"{logs_cache_url}/apps/check",
            json={
                "application": application["name"],
                "executable": executable.name,
                "path": str(executable),
            },
        )
    except httpx.TimeoutException as exc:
        raise HTTPException(status_code=503, detail="Whitelist service timed out") from exc
    except httpx.RequestError as exc:
        raise HTTPException(status_code=503, detail="Whitelist service is unavailable") from exc

    if authorization.status_code != 200:
        raise HTTPException(status_code=503, detail="Whitelist service rejected the check")
    try:
        authorization_data = authorization.json()
    except ValueError as exc:
        raise HTTPException(status_code=503, detail="Invalid whitelist response") from exc
    if not isinstance(authorization_data, dict):
        raise HTTPException(status_code=503, detail="Invalid whitelist response")
    if not authorization_data.get("allowed"):
        raise HTTPException(status_code=403, detail="Application is not allowlisted")

    try:
        process = subprocess.Popen(
            [str(executable), *request.arguments],
            cwd=str(executable.parent),
            shell=False,
        )
    except OSError as exc:
        raise HTTPException(status_code=500, detail="Could not start application") from exc

    return {
        "started": True,
        "application": application["name"],
        "executable": str(executable),
        "pid": process.pid,
    }