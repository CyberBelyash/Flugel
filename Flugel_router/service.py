import json
import os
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
    "file_crud": "/file",
    "web_search": "/web/search",
    "memory": "/memory",
}
MAX_TOOL_ROUNDS = 10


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
                "Если пользователь спрашивает о прошлых чатах или сохранённых предпочтениях, "
                "ищи их в долговременной памяти. Файлы изменяй только по явной просьбе.",
            ),
        },
        *messages,
    ]

    for _ in range(MAX_TOOL_ROUNDS):
        try:
            completion_response = await client.post(
                f"{llm_cache_url}/completion",
                json={"messages": messages, "tools": tools},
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
            return JSONResponse(
                content={
                    "source": "llm",
                    "action": "chat",
                    "result": {"content": content},
                    "context": None,
                }
            )

        messages.append(assistant_message)
        for tool_call in tool_calls:
            tool_call_id = tool_call.get("id", "") if isinstance(tool_call, dict) else ""
            function = tool_call.get("function", {}) if isinstance(tool_call, dict) else {}
            tool_name = function.get("name") if isinstance(function, dict) else None
            raw_arguments = function.get("arguments", "{}") if isinstance(function, dict) else "{}"

            try:
                arguments = json.loads(raw_arguments)
                if not isinstance(arguments, dict):
                    raise ValueError("Tool arguments must be a JSON object")
            except (TypeError, ValueError) as exc:
                tool_result: Any = {"error": f"Invalid tool arguments: {exc}"}
            else:
                endpoint = TOOL_ENDPOINTS.get(tool_name)
                if endpoint is None:
                    tool_result = {"error": f"Unknown tool: {tool_name}"}
                else:
                    try:
                        tool_response = await client.post(
                            f"{files_url}{endpoint}",
                            json=arguments,
                        )
                        try:
                            tool_result = tool_response.json()
                        except ValueError:
                            tool_result = {"error": tool_response.text[:1000]}
                    except httpx.RequestError as exc:
                        tool_result = {"error": f"Tool service unavailable: {type(exc).__name__}"}

            messages.append({
                "role": "tool",
                "tool_call_id": tool_call_id,
                "content": json.dumps(tool_result, ensure_ascii=False),
            })

    raise HTTPException(status_code=502, detail="LLM exceeded the maximum tool-call rounds")