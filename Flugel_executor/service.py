import ctypes
import json
import logging
import os
import subprocess
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from ctypes import wintypes

import httpx
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field


PROJECT_ROOT = Path(__file__).resolve().parents[1]
APPS_FILE = PROJECT_ROOT / "apps.json"
logger = logging.getLogger("flugel.executor")
SHELL_EXECUTABLES = {
    "bash.exe",
    "cmd.exe",
    "conhost.exe",
    "powershell.exe",
    "pwsh.exe",
    "sh.exe",
    "ssh.exe",
    "wsl.exe",
    "wt.exe",
    "windowsterminal.exe",
}


class ExecuteRequest(BaseModel):
    app_name: str = Field(min_length=1, max_length=128)
    arguments: list[str] = Field(default_factory=list, max_length=32)


class WindowRequest(BaseModel):
    window_id: int = Field(gt=0)


class TypeTextRequest(WindowRequest):
    text: str = Field(min_length=1, max_length=5000)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.http_client = httpx.AsyncClient(timeout=5.0, trust_env=False)
    try:
        yield
    finally:
        await app.state.http_client.aclose()


app = FastAPI(title="Flugel Executor", lifespan=lifespan)


def _require_windows() -> None:
    if os.name != "nt":
        raise HTTPException(status_code=501, detail="Window control is available only on Windows")


def _find_application(app_name: str) -> dict[str, Any]:
    for application in _all_applications():
        if application["name"].casefold() != app_name.strip().casefold():
            continue
        if application.get("enabled") is not True:
            raise HTTPException(status_code=403, detail="Application is disabled")
        return application

    raise HTTPException(status_code=403, detail="Application is not allowlisted")


def _read_configured_applications() -> list[dict[str, Any]]:
    try:
        data = json.loads(APPS_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=503, detail="Cannot read root apps.json") from exc

    applications = data.get("applications") if isinstance(data, dict) else None
    if not isinstance(applications, list):
        raise HTTPException(status_code=503, detail="Invalid root apps.json format")

    return [application for application in applications if isinstance(application, dict)]


def _path_applications(configured: list[dict[str, Any]]) -> list[dict[str, Any]]:
    configured_paths = {
        str(Path(path).resolve()).casefold()
        for application in configured
        for path in application.get("paths", [])
        if isinstance(path, str)
    }
    configured_names = {
        application["name"].casefold()
        for application in configured
        if isinstance(application.get("name"), str)
    }
    candidates: list[Path] = []
    seen_paths: set[str] = set(configured_paths)

    for path_entry in os.environ.get("PATH", "").split(os.pathsep):
        path_entry = path_entry.strip().strip('"')
        if not path_entry:
            continue
        directory = Path(path_entry).expanduser()
        try:
            directory = directory.resolve(strict=True)
            if not directory.is_dir():
                continue
            entries = directory.iterdir()
            for entry in entries:
                if entry.suffix.casefold() != ".exe" or not entry.is_file():
                    continue
                resolved = entry.resolve(strict=True)
                path_key = str(resolved).casefold()
                if path_key in seen_paths or not resolved.is_file():
                    continue
                seen_paths.add(path_key)
                candidates.append(resolved)
        except OSError:
            continue

    stem_counts: dict[str, int] = {}
    for candidate in candidates:
        stem_counts[candidate.stem.casefold()] = stem_counts.get(candidate.stem.casefold(), 0) + 1

    applications = []
    used_names = set(configured_names)
    for candidate in candidates:
        name = candidate.stem
        if stem_counts[name.casefold()] > 1 or name.casefold() in used_names:
            name = f"{name} — {candidate.parent.name or candidate.parent}"
        if name.casefold() in used_names:
            name = f"{candidate.stem} — {candidate.parent}"
        used_names.add(name.casefold())
        applications.append({
            "name": name,
            "executables": [candidate.name],
            "paths": [str(candidate)],
            "enabled": True,
            "source": "PATH",
        })
    return applications


def _all_applications() -> list[dict[str, Any]]:
    configured = _read_configured_applications()
    return [*configured, *_path_applications(configured)]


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


@app.get("/tools")
def get_tools() -> dict[str, list[dict[str, Any]]]:
    return {
        "tools": [
            {"type": "function", "function": {
                "name": "list_applications",
                "description": "Показать приложения, разрешённые через apps.json или найденные в PATH.",
                "parameters": {"type": "object", "properties": {}, "required": []},
            }},
            {"type": "function", "function": {
                "name": "list_windows",
                "description": "Показать видимые окна разрешённых приложений и их window_id.",
                "parameters": {"type": "object", "properties": {}, "required": []},
            }},
            {"type": "function", "function": {
                "name": "launch_application",
                "description": "Запустить разрешённое приложение по точному имени из списка приложений.",
                "parameters": {
                    "type": "object",
                    "properties": {"app_name": {"type": "string"}},
                    "required": ["app_name"],
                },
            }},
            {"type": "function", "function": {
                "name": "activate_window",
                "description": "Сделать foreground выбранное окно разрешённого приложения по window_id из list_windows.",
                "parameters": {
                    "type": "object",
                    "properties": {"window_id": {"type": "integer"}},
                    "required": ["window_id"],
                },
            }},
            {"type": "function", "function": {
                "name": "type_text",
                "description": "Ввести обычный Unicode-текст в уже активное выбранное окно. Используй только по явной просьбе пользователя; не вводи пароли, коды доступа или команды оболочки.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "window_id": {"type": "integer"},
                        "text": {"type": "string", "maxLength": 5000},
                    },
                    "required": ["window_id", "text"],
                },
            }},
        ]
    }


@app.get("/windows")
def list_windows() -> dict[str, list[dict[str, Any]]]:
    _require_windows()
    allowed_paths = {
        str(Path(path).resolve()).casefold(): application["name"]
        for application in _all_applications()
        if application.get("enabled") is True
        for path in application.get("paths", [])
        if isinstance(path, str)
    }
    windows = []
    for window in _enumerate_windows():
        executable = window["executable"]
        application_name = allowed_paths.get(executable.casefold())
        if not application_name:
            continue
        if Path(executable).name.casefold() in SHELL_EXECUTABLES:
            continue
        windows.append({
            "window_id": window["window_id"],
            "title": window["title"],
            "application": application_name,
            "executable": executable,
        })
    return {"windows": windows}


@app.post("/windows/activate")
def activate_window(request: WindowRequest) -> dict[str, Any]:
    window = _find_allowed_window(request.window_id)
    activated = _activate_foreground_window(request.window_id)
    if not activated:
        raise HTTPException(status_code=409, detail="Windows refused to activate this window")
    return {
        "activated": True,
        "window_id": request.window_id,
        "title": window["title"],
        "application": window["application"],
    }


@app.post("/windows/type")
def type_text(request: TypeTextRequest) -> dict[str, Any]:
    window = _find_allowed_window(request.window_id)
    user32 = ctypes.windll.user32
    if int(user32.GetForegroundWindow()) != request.window_id:
        raise HTTPException(status_code=409, detail="Selected window is not the active foreground window")
    if "\x00" in request.text:
        raise HTTPException(status_code=422, detail="Text cannot contain a null character")

    code_units = request.text.encode("utf-16-le")
    inputs = (_INPUT * (len(code_units) // 2 * 2))()
    for index, (code_unit,) in enumerate(__import__("struct").iter_unpack("<H", code_units)):
        for key_index, flags in ((index * 2, 0x0004), (index * 2 + 1, 0x0004 | 0x0002)):
            inputs[key_index].type = 1
            inputs[key_index].ki = _KEYBDINPUT(
                wVk=0,
                wScan=code_unit,
                dwFlags=flags,
                time=0,
                dwExtraInfo=0,
            )

    sent = user32.SendInput(len(inputs), inputs, ctypes.sizeof(_INPUT))
    if sent != len(inputs):
        raise HTTPException(status_code=500, detail="Windows accepted only part of the text input")
    return {
        "typed": True,
        "characters": len(request.text),
        "window_id": request.window_id,
        "title": window["title"],
    }


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUTUNION(ctypes.Union):
    _fields_ = [
        ("mi", _MOUSEINPUT),
        ("ki", _KEYBDINPUT),
        ("hi", _HARDWAREINPUT),
    ]


class _INPUT(ctypes.Structure):
    _anonymous_ = ("union",)
    _fields_ = [("type", wintypes.DWORD), ("union", _INPUTUNION)]


def _enumerate_windows() -> list[dict[str, Any]]:
    _require_windows()
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    windows = []
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
    user32.EnumWindows.restype = wintypes.BOOL
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.restype = ctypes.c_int
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    def callback(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        title_length = user32.GetWindowTextLengthW(hwnd)
        if title_length <= 0:
            return True
        title_buffer = ctypes.create_unicode_buffer(title_length + 1)
        user32.GetWindowTextW(hwnd, title_buffer, len(title_buffer))
        title = title_buffer.value.strip()
        if not title:
            return True

        process_id = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(process_id))
        process = kernel32.OpenProcess(0x1000, False, process_id.value)
        if not process:
            return True
        try:
            path_buffer = ctypes.create_unicode_buffer(32768)
            path_size = wintypes.DWORD(len(path_buffer))
            if not kernel32.QueryFullProcessImageNameW(
                process,
                0,
                path_buffer,
                ctypes.byref(path_size),
            ):
                return True
            executable = str(Path(path_buffer.value).resolve())
        finally:
            kernel32.CloseHandle(process)

        class_buffer = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, class_buffer, len(class_buffer))
        windows.append({
            "window_id": int(hwnd),
            "title": title,
            "process_id": process_id.value,
            "executable": executable,
            "window_class": class_buffer.value,
        })
        return True

    user32.EnumWindows(callback_type(callback), 0)
    return windows


def _find_allowed_window(window_id: int) -> dict[str, Any]:
    for window in list_windows()["windows"]:
        if window["window_id"] == window_id:
            raw = next(
                item for item in _enumerate_windows()
                if item["window_id"] == window_id
            )
            if raw["window_class"].casefold() == "consolewindowclass":
                raise HTTPException(status_code=403, detail="Console windows cannot receive automated text")
            return window
    raise HTTPException(status_code=403, detail="Window is not an allowed application window")


@app.get("/applications")
def list_applications() -> dict[str, list[dict[str, str]]]:
    return {
        "apps": [
            {
                "name": application["name"],
                "source": application.get("source", "apps.json"),
            }
            for application in _all_applications()
            if isinstance(application.get("name"), str)
            and application.get("enabled") is True
        ]
    }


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
    except httpx.RequestError as exc:
        logger.warning(
            "Whitelist service unavailable; using local apps.json allowlist",
            exc_info=exc,
        )
    else:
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


def _activate_foreground_window(window_id: int) -> bool:
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    target_hwnd = wintypes.HWND(window_id)
    foreground_hwnd = user32.GetForegroundWindow()
    current_thread = kernel32.GetCurrentThreadId()
    target_thread = user32.GetWindowThreadProcessId(target_hwnd, None)
    foreground_thread = (
        user32.GetWindowThreadProcessId(foreground_hwnd, None)
        if foreground_hwnd
        else 0
    )

    attached_threads = []
    for thread_id in {foreground_thread, target_thread}:
        if thread_id and thread_id != current_thread:
            if user32.AttachThreadInput(current_thread, thread_id, True):
                attached_threads.append(thread_id)

    try:
        user32.ShowWindow(target_hwnd, 9)
        user32.BringWindowToTop(target_hwnd)
        user32.SetForegroundWindow(target_hwnd)
        user32.SetActiveWindow(target_hwnd)
        user32.SetFocus(target_hwnd)
        return int(user32.GetForegroundWindow()) == window_id
    finally:
        for thread_id in attached_threads:
            user32.AttachThreadInput(current_thread, thread_id, False)