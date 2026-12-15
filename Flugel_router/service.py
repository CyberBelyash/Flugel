import json
import os
import re
from contextlib import asynccontextmanager
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from Flugel_abstract_classes_interfases_handlers.environment_abstractions import (
    EnvironmentData,
)
from Flugel_abstract_classes_interfases_handlers.environment_handlers import (
    DefaultEnvironmentHandler,
    FileEnvironmentHandler,
    LLMEnvironmentHandler,
    MemoryEnvironmentHandler,
    WebSearchEnvironmentHandler,
)
from Flugel_router.tools import LOCAL_TOOLS, local_tool_schemas
from Flugel_files_internet.document_tools import DOCUMENT_TOOL_SPECS


class RouteRequest(BaseModel):
    source: str
    action: str
    payload: dict[str, Any]
    context: dict[str, Any] | None = None


ROUTES = {
    ("llm", "chat"): (LLMEnvironmentHandler(), "FLUGEL_LLM_URL", "/chat"),
    ("logs_cache", "chat"): (
        LLMEnvironmentHandler(),
        "FLUGEL_LOGS_CACHE_URL",
        "/chat",
    ),
    ("files_internet", "file"): (
        FileEnvironmentHandler(),
        "FLUGEL_FILES_INTERNET_URL",
        "/file",
    ),
    ("files_internet", "web_search"): (
        WebSearchEnvironmentHandler(),
        "FLUGEL_FILES_INTERNET_URL",
        "/web/search",
    ),
    ("files_internet", "memory"): (
        MemoryEnvironmentHandler(),
        "FLUGEL_FILES_INTERNET_URL",
        "/memory",
    ),
}
TOOL_ENDPOINTS = {
    "file_crud": ("files", "POST", "/file"),
    "file_search": ("files", "POST", "/file/search"),
    "web_search": ("files", "POST", "/web/search"),
    "web_fetch": ("files", "POST", "/web/fetch"),
    "memory": ("files", "POST", "/memory"),
    "list_applications": ("executor", "GET", "/applications"),
    "list_windows": ("executor", "GET", "/windows"),
    "launch_application": ("executor", "POST", "/execute"),
    "activate_window": ("executor", "POST", "/windows/activate"),
    "type_text": ("executor", "POST", "/windows/type"),
    **{name: ("files", "POST", f"/document/{name}") for name in DOCUMENT_TOOL_SPECS},
}
MAX_TOOL_ROUNDS = 100
DOCUMENT_CONFIRMATION_MARKER = "\nОжидается подтверждение удаления документа. "


def _document_confirmation_allowed(messages: list[dict], token: str | None) -> bool:
    if not token or len(messages) < 2:
        return False
    previous, latest = messages[-2:]
    if previous.get("role") != "assistant" or latest.get("role") != "user":
        return False
    answer = str(latest.get("content", "")).strip().lower().strip(" .!?,")
    if answer not in {"да", "подтверждаю", "подтвердить", "удали", "yes", "confirm"}:
        return False
    content = previous.get("content", "")
    if not isinstance(content, str) or DOCUMENT_CONFIRMATION_MARKER not in content:
        return False
    try:
        pending = json.loads(content.rsplit(DOCUMENT_CONFIRMATION_MARKER, 1)[1])
    except (ValueError, TypeError):
        return False
    return isinstance(pending, dict) and pending.get("confirmation_token") == token

WEB_SEARCH_INTENT = re.compile(
    r"погод|новост|актуальн|сейчас|сегодня|на этой неделе|последн|"
    r"найди.{0,30}(?:интернет|сайт|информац|данн)|поищи|"
    r"web search|search results|weather|latest|current",
    re.IGNORECASE,
)
def _requested_web_search(messages: list[dict[str, Any]]) -> str | None:
    user_messages = [
        message.get("content", "").strip()
        for message in messages
        if isinstance(message, dict)
        and message.get("role") == "user"
        and isinstance(message.get("content"), str)
        and message.get("content", "").strip()
    ]
    if not user_messages:
        return None

    latest = user_messages[-1]
    return latest if WEB_SEARCH_INTENT.search(latest) else None


def _format_web_search_result(result: Any, query: str) -> str:
    if not isinstance(result, dict):
        return f"Не удалось выполнить поиск по запросу «{query}»: некорректный ответ поискового сервиса."
    if result.get("success") is not True:
        error = result.get("error") or "поисковый сервис сообщил об ошибке"
        return f"Не удалось выполнить поиск по запросу «{query}»: {error}"

    data = result.get("data")
    search_results = data.get("results", []) if isinstance(data, dict) else []
    if not isinstance(search_results, list) or not search_results:
        return f"По запросу «{query}» поисковая выдача не содержит результатов."

    lines = [f"Результаты поиска по запросу «{query}»:"]
    for index, item in enumerate(search_results[:5], start=1):
        if not isinstance(item, dict):
            continue
        title = item.get("title") or item.get("url") or "Без названия"
        url = item.get("url")
        snippet = item.get("snippet")
        lines.append(f"{index}. {title}")
        if isinstance(url, str) and url:
            lines.append(f"   {url}")
        if isinstance(snippet, str) and snippet:
            lines.append(f"   {snippet[:500]}")
    return "\n".join(lines)


def _file_action(operation: str | None, arguments: dict[str, Any]) -> str | None:
    if operation in {"create", "update"}:
        return operation
    if operation == "confirm":
        return "delete"
    if operation in {"read", "list", "info", "search"}:
        return "read"
    if operation == "write":
        return "update" if arguments.get("overwrite") else "create"
    if operation in {"append", "move"}:
        return "update"
    if operation == "mkdir":
        return "create"
    if operation == "delete":
        return "delete"
    return None


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.http_client = httpx.AsyncClient(timeout=180.0, trust_env=False)
    try:
        yield
    finally:
        await app.state.http_client.aclose()


app = FastAPI(title="Flugel Router", lifespan=lifespan)
input_handler = DefaultEnvironmentHandler()


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "flugel-router"}


@app.post("/route")
async def route(data: RouteRequest, request: Request) -> JSONResponse:
    environment_data = EnvironmentData(
        source=data.source,
        action=data.action,
        payload=data.payload,
        context=data.context,
    )
    if not input_handler.validate(environment_data):
        raise HTTPException(status_code=422, detail="Invalid environment request")

    environment_data = input_handler.process(environment_data)
    route_config = ROUTES.get((environment_data.source, environment_data.action))
    if route_config is None:
        raise HTTPException(status_code=404, detail="Unknown service or action")

    handler, base_url_env, endpoint = route_config
    if not handler.validate(environment_data):
        raise HTTPException(
            status_code=422,
            detail="Payload is invalid for the requested service action",
        )

    processed_data = handler.process(environment_data)
    defaults = {
        "FLUGEL_LLM_URL": "http://127.0.0.1:8006",
        "FLUGEL_LOGS_CACHE_URL": "http://127.0.0.1:8002",
        "FLUGEL_FILES_INTERNET_URL": "http://127.0.0.1:8003",
        "FLUGEL_EXECUTOR_URL": "http://127.0.0.1:8005",
    }

    if processed_data.source in {"llm", "logs_cache"} and processed_data.action == "chat":
        return await _route_llm_with_tools(processed_data.payload, request, defaults)

    base_url = os.getenv(base_url_env, defaults[base_url_env]).rstrip("/")

    try:
        response = await request.app.state.http_client.post(
            f"{base_url}{endpoint}",
            json=processed_data.payload,
        )
    except httpx.TimeoutException as exc:
        raise HTTPException(status_code=504, detail="Target service timed out") from exc
    except httpx.RequestError as exc:
        raise HTTPException(status_code=502, detail="Target service is unavailable") from exc

    try:
        result = response.json()
    except ValueError:
        result = {"detail": response.text}

    return JSONResponse(
        status_code=response.status_code,
        content={
            "source": processed_data.source,
            "action": processed_data.action,
            "result": result,
            "context": processed_data.context,
        },
    )


async def _route_llm_with_tools(
    payload: dict[str, Any],
    request: Request,
    defaults: dict[str, str],
) -> JSONResponse:
    client = request.app.state.http_client
    llm_cache_url = os.getenv(
        "FLUGEL_LOGS_CACHE_URL",
        defaults["FLUGEL_LOGS_CACHE_URL"],
    ).rstrip("/")
    files_url = os.getenv(
        "FLUGEL_FILES_INTERNET_URL",
        defaults["FLUGEL_FILES_INTERNET_URL"],
    ).rstrip("/")
    executor_url = os.getenv(
        "FLUGEL_EXECUTOR_URL",
        defaults["FLUGEL_EXECUTOR_URL"],
    ).rstrip("/")

    is_local_model = bool(payload.get("is_local_model", False))
    if is_local_model:
        tools = local_tool_schemas()
    else:
        try:
            tools_response = await client.get(f"{files_url}/tools")
        except httpx.RequestError as exc:
            raise HTTPException(status_code=503, detail="Files/Internet tools are unavailable") from exc
        if tools_response.status_code != 200:
            raise HTTPException(status_code=503, detail="Could not load Files/Internet tools")
        try:
            tools = tools_response.json()["tools"]
        except (ValueError, KeyError, TypeError) as exc:
            raise HTTPException(status_code=502, detail="Files/Internet returned invalid tool schemas") from exc
        if not isinstance(tools, list) or not tools:
            raise HTTPException(status_code=503, detail="Files/Internet did not publish any tools")

        try:
            executor_tools_response = await client.get(f"{executor_url}/tools")
            if executor_tools_response.status_code == 200:
                executor_tools = executor_tools_response.json().get("tools", [])
                if isinstance(executor_tools, list):
                    tools.extend(executor_tools)
        except (httpx.RequestError, ValueError):
            pass

    used_file_actions: dict[str, str] = {}
    last_mutation_failure: tuple[str, str] | None = None
    messages = payload.get("messages")
    if messages is None:
        messages = [{"role": "user", "content": payload["user_prompt"]}]
    messages = [
        {
            "role": "system",
            "content": payload.get(
                "system_prompt",
                "Ты Flugel, русскоязычный помощник. Учитывай историю диалога. "
                "Для актуальных сведений используй веб-поиск. "
                "Если пользователь прислал URL и просит прочитать страницу, вызови web_fetch. "
                "Если пользователь спрашивает о прошлых чатах или сохранённых предпочтениях, "
                "ищи их в долговременной памяти. Для чтения или изменения существующего файла "
                "сначала найди его через file_search. Для создания нового файла используй write_file "
                "и укажи путь относительно корня workspace, например 'huh/poem-1.txt'; "
                "не добавляй префикс '/workspace'. "
                "Если пользователь просит создать папку или каталог, используй create_directory "
                "и передай путь папки; не используй для этого write_file. "
                "Если пользователь просит поместить файлы в ранее созданную папку, возьми её имя "
                "из истории и используй пути вида '<имя_папки>/<имя_файла>'; не создавай вместо неё "
                "другую папку. "
                "Изменяй и удаляй файлы только по явной просьбе. Запускай приложения, активируй окна "
                "и вводи текст только по явной просьбе пользователя. Для ввода сначала вызови "
                "list_windows, затем activate_window и только после этого type_text. "
                "Если пользователь просит записать текст в файл, используй write_file и передай полный "
                "текст в content. Для существующего файла укажи overwrite=true; "
                "не удаляй файл перед записью. Ответ пользователя «да» или «yes» на вопрос о подтверждении "
                "означает подтверждение последнего действия: продолжи эту операцию, не меняй тему и отвечай "
                "по-русски. Не сообщай об успешном выполнении операции, если соответствующий инструмент "
                "не вернул success=true. "
                "Никогда не вводи пароли, коды доступа или команды оболочки.",
            ),
        },
        *messages,
    ]
    messages.insert(1, {
        "role": "system",
        "content": (
            "Для PDF и DOCX используй document_crud с полным Markdown. "
            "Формулы записывай как $...$ или отдельным блоком $$, таблицы как Markdown. "
            "document_formula и document_table помогают подготовить фрагменты. "
            "Перед точечной правкой прочитай исходный Markdown через document_crud read. "
            "Удаление через confirm выполняй только после явного подтверждения пользователя "
            "и передачи полученного confirmation_token. После запроса удаления спроси подтверждение. "
            "При ответе «да» используй токен из записи об ожидающем подтверждении в истории. "
            "Для отчёта о балансировке доступен schedule_report."
        ),
    })

    requested_search = _requested_web_search(messages)
    web_search_text = None
    tool_outputs: list[dict[str, Any]] = []
    if requested_search is not None:
        search_query = requested_search
        try:
            search_result = await LOCAL_TOOLS["web_search"].ainvoke(
                {"query": search_query}
            )
        except (httpx.RequestError, ValueError) as exc:
            search_result = {
                "success": False,
                "error": f"{type(exc).__name__}: {exc}",
            }
        tool_outputs.append({
            "function": "web_search",
            "arguments": {"query": search_query},
            "output": search_result,
        })
        web_search_text = _format_web_search_result(search_result, search_query)
        search_data = search_result.get("data") if isinstance(search_result, dict) else None
        search_items = search_data.get("results") if isinstance(search_data, dict) else None
        has_search_results = (
            isinstance(search_items, list)
            and any(isinstance(item, dict) for item in search_items)
        )

        if not has_search_results:
            await _publish_file_usage(client, files_url, used_file_actions)
            return JSONResponse(
                content={
                    "source": "llm",
                    "action": "chat",
                    "result": {
                        "content": web_search_text,
                        "tool_outputs": tool_outputs,
                    },
                    "context": None,
                }
            )

        messages.insert(
            1,
            {
                "role": "system",
                "content": (
                    "Результат фактического веб-поиска для текущего запроса. "
                    "Используй только эти данные для актуальных фактов; не выдумывай "
                    "температуры, даты или источники. Отвечай по-русски.\n"
                    + web_search_text
                ),
            },
        )
        tools = [
            item
            for item in tools
            if not (
                isinstance(item, dict)
                and isinstance(item.get("function"), dict)
                and item["function"].get("name") == "web_search"
            )
        ]

    for _ in range(MAX_TOOL_ROUNDS):
        try:
            completion_response = await client.post(
                f"{llm_cache_url}/completion",
                json={
                    "messages": messages,
                    "tools": tools,
                    "model": payload.get("model")
                    or os.getenv(
                        "FLUGEL_LLM_MODEL",
                        "nvidia/nemotron-3-ultra-550b-a55b:free",
                    ),
                    "is_local_model": bool(payload.get("is_local_model", False)),
                    "ollama_base_url": payload.get(
                        "ollama_base_url",
                        os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"),
                    ),
                },
            )
        except httpx.TimeoutException as exc:
            raise HTTPException(status_code=504, detail="LLM completion timed out") from exc
        except httpx.RequestError as exc:
            raise HTTPException(status_code=502, detail="LLM service is unavailable") from exc

        try:
            completion_data = completion_response.json()
        except ValueError as exc:
            raise HTTPException(status_code=502, detail="LLM returned a non-JSON response") from exc
        if completion_response.status_code >= 400:
            detail = completion_data.get("detail") if isinstance(completion_data, dict) else None
            raise HTTPException(
                status_code=completion_response.status_code,
                detail=detail or "LLM completion failed",
            )

        assistant_message = completion_data.get("message") if isinstance(completion_data, dict) else None
        if not isinstance(assistant_message, dict):
            raise HTTPException(status_code=502, detail="LLM returned an invalid assistant message")

        tool_calls = assistant_message.get("tool_calls") or []
        if not tool_calls:
            content = assistant_message.get("content")
            if not isinstance(content, str):
                raise HTTPException(status_code=502, detail="LLM returned no text")
            if last_mutation_failure is not None:
                function_name, error = last_mutation_failure
                content = (
                    f"Операция не выполнена: {function_name} вернул ошибку: {error}. "
                    "Не удалось подтвердить успешное изменение."
                )
            if web_search_text:
                content = f"{content.rstrip()}\n\n{web_search_text}"
            await _publish_file_usage(client, files_url, used_file_actions)
            return JSONResponse(
                content={
                    "source": "llm",
                    "action": "chat",
                    "result": {
                        "content": content,
                        "tool_outputs": tool_outputs,
                    },
                    "context": None,
                }
            )

        messages.append(assistant_message)
        for tool_call in tool_calls:
            tool_call_id = tool_call.get("id", "") if isinstance(tool_call, dict) else ""
            function = tool_call.get("function", {}) if isinstance(tool_call, dict) else {}
            tool_name = function.get("name") if isinstance(function, dict) else None
            raw_arguments = function.get("arguments", "{}") if isinstance(function, dict) else "{}"
            arguments: dict[str, Any] = {}

            try:
                arguments = json.loads(raw_arguments)
                if not isinstance(arguments, dict):
                    raise ValueError("Tool arguments must be a JSON object")
            except (TypeError, ValueError) as exc:
                tool_result: Any = {"error": f"Invalid tool arguments: {exc}"}
            else:
                if (tool_name == "document_crud" and arguments.get("operation") == "confirm"
                    and not _document_confirmation_allowed(
                        payload.get("messages") or [], arguments.get("confirmation_token"))):
                    tool_result = {"success": False, "error": "Требуется явное подтверждение пользователя"}
                elif is_local_model:
                    local_tool = LOCAL_TOOLS.get(tool_name)
                    if local_tool is None:
                        tool_result = {"error": f"Unknown local tool: {tool_name}"}
                    else:
                        try:
                            tool_result = await local_tool.ainvoke(arguments)
                        except (httpx.RequestError, ValueError) as exc:
                            tool_result = {
                                "error": f"Tool execution failed: {type(exc).__name__}: {exc}"
                            }
                else:
                    route_config = TOOL_ENDPOINTS.get(tool_name)
                    if route_config is None:
                        tool_result = {"error": f"Unknown tool: {tool_name}"}
                    else:
                        service_name, method, endpoint = route_config
                        service_url = files_url if service_name == "files" else executor_url
                        try:
                            if method == "GET":
                                tool_response = await client.get(f"{service_url}{endpoint}")
                            else:
                                tool_response = await client.post(
                                    f"{service_url}{endpoint}",
                                    json=arguments,
                                )
                            try:
                                tool_result = tool_response.json()
                            except ValueError:
                                tool_result = {"error": tool_response.text[:1000]}
                        except httpx.RequestError as exc:
                            tool_result = {"error": f"Tool service unavailable: {type(exc).__name__}"}

            tool_outputs.append({
                "function": tool_name or "unknown",
                "arguments": arguments,
                "output": tool_result,
            })

            is_mutation = tool_name in {
                "write_file",
                "append_file",
                "create_directory",
                "schedule_report",
            } or (
                tool_name == "file_crud"
                and arguments.get("operation") in {"write", "append", "delete", "move", "mkdir"}
            ) or (
                tool_name == "document_crud"
                and arguments.get("operation") in {"create", "update", "delete", "confirm"}
            )
            if is_mutation:
                if isinstance(tool_result, dict) and tool_result.get("success") is True:
                    last_mutation_failure = None
                elif isinstance(tool_result, dict) and tool_result.get("requires_confirmation"):
                    last_mutation_failure = None
                else:
                    error = (
                        tool_result.get("error", "инструмент не подтвердил успех")
                        if isinstance(tool_result, dict)
                        else "инструмент вернул некорректный результат"
                    )
                    last_mutation_failure = (
                        tool_name or "unknown",
                        str(error)[:500],
                    )

            if tool_name in {
                "file_crud",
                "write_file",
                "append_file",
                "create_directory",
                "document_crud",
                "schedule_report",
            } and isinstance(tool_result, dict):
                if tool_result.get("success") is True:
                    operation = tool_result.get("operation", arguments.get("operation"))
                    result_data = tool_result.get("data")
                    result_data = result_data if isinstance(result_data, dict) else {}
                    primary_path = result_data.get("path", arguments.get("path"))
                    destination = result_data.get(
                        "destination",
                        arguments.get("destination"),
                    )
                    action = _file_action(operation, arguments)
                    if action and isinstance(primary_path, str):
                        used_file_actions[primary_path] = action
                    if operation == "move" and isinstance(destination, str):
                        used_file_actions[destination] = "create"

            if (
                tool_name == "file_search"
                and isinstance(tool_result, dict)
                and tool_result.get("success") is True
            ):
                result_data = tool_result.get("data")
                results = result_data.get("results", []) if isinstance(result_data, dict) else []
                for result in results:
                    if isinstance(result, dict) and isinstance(result.get("path"), str):
                        used_file_actions[result["path"]] = "read"

            messages.append({
                "role": "tool",
                "tool_call_id": tool_call_id,
                "content": json.dumps(tool_result, ensure_ascii=False),
            })

    raise HTTPException(status_code=502, detail="LLM exceeded the maximum tool-call rounds")


async def _publish_file_usage(
    client: httpx.AsyncClient,
    files_url: str,
    file_actions: dict[str, str],
) -> None:
    try:
        await client.post(
            f"{files_url}/workspace/usage",
            json={
                "paths": sorted(file_actions),
                "operations": file_actions,
            },
            timeout=3.0,
        )
    except httpx.RequestError:
        pass
