import os
import re
from typing import Any, Literal

import httpx
from langchain_core.tools import StructuredTool, tool
from Flugel_files_internet.document_tools import DOCUMENT_TOOL_SPECS


def _normalize_workspace_path(path: str) -> str:
    """Convert common virtual workspace-root paths to sandbox-relative paths."""
    normalized = path.strip().replace("\\", "/")
    match = re.match(r"^(?:[A-Za-z]:)?/?workspace(?:/|$)", normalized, re.IGNORECASE)
    if match is None:
        return path
    relative_path = normalized[match.end():].lstrip("/")
    return relative_path or "."


async def _call_tool_service(
    service: Literal["files", "executor"],
    method: Literal["GET", "POST"],
    endpoint: str,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    base_urls = {
        "files": os.getenv(
            "FLUGEL_FILES_INTERNET_URL",
            "http://127.0.0.1:8003",
        ).rstrip("/"),
        "executor": os.getenv(
            "FLUGEL_EXECUTOR_URL",
            "http://127.0.0.1:8005",
        ).rstrip("/"),
    }
    async with httpx.AsyncClient(timeout=180.0, trust_env=False) as client:
        if method == "GET":
            response = await client.get(f"{base_urls[service]}{endpoint}")
        else:
            response = await client.post(
                f"{base_urls[service]}{endpoint}",
                json=payload or {},
            )

    try:
        result = response.json()
    except ValueError:
        result = {"error": response.text[:1000]}
    if not isinstance(result, dict):
        return {"error": "Tool service returned an unexpected response"}
    return result


@tool
async def file_crud(
    operation: Literal[
        "list", "read", "write", "append", "search", "delete",
        "move", "info", "mkdir", "confirm",
    ],
    path: str | None = None,
    content: str | None = None,
    pattern: str | None = None,
    contains: str | None = None,
    recursive: bool | None = None,
    overwrite: bool | None = None,
    destination: str | None = None,
    confirmation_token: str | None = None,
) -> dict[str, Any]:
    """Выполняет файловую операцию в workspace.

    Для записи передавай полный текст в content и используй overwrite=true,
    если файл существует. Не удаляй файл, чтобы заменить его содержимое.
    """
    if operation in {"write", "append"} and (content is None or not content.strip()):
        return {
            "success": False,
            "operation": operation,
            "error": "Для операции write или append требуется непустой content с текстом.",
        }

    if path is not None:
        path = _normalize_workspace_path(path)
    if destination is not None:
        destination = _normalize_workspace_path(destination)

    arguments = {
        key: value
        for key, value in {
            "operation": operation,
            "path": path,
            "content": content,
            "pattern": pattern,
            "contains": contains,
            "recursive": recursive,
            "overwrite": overwrite,
            "destination": destination,
            "confirmation_token": confirmation_token,
        }.items()
        if value is not None
    }
    return await _call_tool_service("files", "POST", "/file", arguments)


@tool
async def write_file(
    path: str,
    content: str,
    overwrite: bool | None = None,
) -> dict[str, Any]:
    """Записывает переданный полный текст в файл в workspace.

    Передавай весь текст, который нужно сохранить. Если файл существует,
    укажи overwrite=true; не удаляй его перед перезаписью.
    """
    if not content.strip():
        return {
            "success": False,
            "operation": "write",
            "error": "Для записи требуется непустой content с текстом.",
        }
    path = _normalize_workspace_path(path)
    return await _call_tool_service(
        "files",
        "POST",
        "/file",
        {
            "operation": "write",
            "path": path,
            "content": content,
            "overwrite": overwrite,
        },
    )


@tool
async def append_file(path: str, content: str) -> dict[str, Any]:
    """Добавляет переданный текст в конец файла в workspace."""
    if not content.strip():
        return {
            "success": False,
            "operation": "append",
            "error": "Для добавления требуется непустой content с текстом.",
        }
    path = _normalize_workspace_path(path)
    return await _call_tool_service(
        "files",
        "POST",
        "/file",
        {"operation": "append", "path": path, "content": content},
    )


@tool
async def create_directory(path: str) -> dict[str, Any]:
    """Создаёт каталог (папку) по указанному пути внутри workspace.

    Используй только для создания папок. Не вызывай write_file: для каталога
    не требуется содержимое файла. Путь задавай относительно workspace, без
    префикса `/workspace`.
    """
    path = _normalize_workspace_path(path)
    return await _call_tool_service(
        "files",
        "POST",
        "/file",
        {"operation": "mkdir", "path": path},
    )


@tool
async def file_search(query: str, k: int = 5) -> dict[str, Any]:
    """Ищет файлы по имени и содержимому в текущем рабочем каталоге."""
    return await _call_tool_service(
        "files",
        "POST",
        "/file/search",
        {"query": query, "k": k},
    )


@tool
async def web_search(query: str) -> dict[str, Any]:
    """Ищет актуальную информацию в интернете."""
    return await _call_tool_service(
        "files",
        "POST",
        "/web/search",
        {"query": query},
    )


@tool
async def web_fetch(url: str) -> dict[str, Any]:
    """Загружает страницу по публичному URL и возвращает только текстовое содержимое."""
    return await _call_tool_service(
        "files",
        "POST",
        "/web/fetch",
        {"url": url},
    )


@tool
async def memory(
    operation: Literal["add", "search", "delete"],
    text: str | None = None,
    query: str | None = None,
    k: int | None = None,
    id: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Ищет, сохраняет или удаляет записи в долговременной памяти."""
    arguments = {
        key: value
        for key, value in {
            "operation": operation,
            "text": text,
            "query": query,
            "k": k,
            "id": id,
            "metadata": metadata,
        }.items()
        if value is not None
    }
    return await _call_tool_service("files", "POST", "/memory", arguments)


@tool
async def list_applications() -> dict[str, Any]:
    """Показывает приложения, разрешённые через allowlist."""
    return await _call_tool_service("executor", "GET", "/applications")


@tool
async def list_windows() -> dict[str, Any]:
    """Показывает видимые окна разрешённых приложений и их window_id."""
    return await _call_tool_service("executor", "GET", "/windows")


@tool
async def launch_application(app_name: str) -> dict[str, Any]:
    """Запускает разрешённое приложение по точному имени из списка приложений."""
    return await _call_tool_service(
        "executor",
        "POST",
        "/execute",
        {"app_name": app_name},
    )


@tool
async def activate_window(window_id: int) -> dict[str, Any]:
    """Активирует указанное окно разрешённого приложения."""
    return await _call_tool_service(
        "executor",
        "POST",
        "/windows/activate",
        {"window_id": window_id},
    )


@tool
async def type_text(window_id: int, text: str) -> dict[str, Any]:
    """Вводит обычный текст в активное разрешённое окно по явной просьбе пользователя."""
    return await _call_tool_service(
        "executor",
        "POST",
        "/windows/type",
        {"window_id": window_id, "text": text},
    )


def _document_tool(name, model, description) -> StructuredTool:
    async def invoke(**kwargs):
        return await _call_tool_service("files", "POST", f"/document/{name}", kwargs)

    return StructuredTool(name=name, description=description, args_schema=model, coroutine=invoke)


LOCAL_TOOLS: dict[str, StructuredTool] = {
    item.name: item
    for item in (
        file_crud,
        write_file,
        append_file,
        create_directory,
        file_search,
        web_search,
        web_fetch,
        memory,
        list_applications,
        list_windows,
        launch_application,
        activate_window,
        type_text,
    )
}
LOCAL_TOOLS.update({
    name: _document_tool(name, model, description)
    for name, (model, description) in DOCUMENT_TOOL_SPECS.items()
})


def local_tool_schemas() -> list[dict[str, Any]]:
    schemas = []
    for item in LOCAL_TOOLS.values():
        parameters = item.tool_call_schema.model_json_schema()
        if item.name == "file_crud":
            parameters["properties"]["operation"]["enum"] = [
                operation
                for operation in parameters["properties"]["operation"]["enum"]
                if operation not in {"write", "append"}
            ]
        schemas.append({
            "type": "function",
            "function": {
                "name": item.name,
                "description": item.description,
                "parameters": parameters,
            },
        })
    return schemas
