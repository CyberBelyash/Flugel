import asyncio
import os
from contextlib import asynccontextmanager
from typing import Any, Literal

from fastapi import FastAPI, Request
from pydantic import BaseModel, Field

from core.bootstrap import build_jarvis_core
from document_tools import DOCUMENT_TOOL_SPECS, DocumentService


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.registry = await build_jarvis_core(
        search_provider=os.getenv("FLUGEL_WEB_SEARCH_PROVIDER", "ddgs"),
        workspace_root=os.getenv("FLUGEL_WORKSPACE_ROOT"),
    )
    app.state.documents = DocumentService(app.state.registry.tools["file_crud"]["instance"].roots[0])
    try:
        yield
    finally:
        web_module = app.state.registry.tools["web_search"]["instance"]
        if web_module.cache:
            await web_module.cache.close()


app = FastAPI(title="Flugel Files and Internet Service", lifespan=lifespan)


class WebSearchRequest(BaseModel):
    query: str


class WebFetchRequest(BaseModel):
    url: str = Field(min_length=1, max_length=2048)


class FileSearchRequest(BaseModel):
    query: str = Field(min_length=1)
    k: int = Field(default=5, ge=1, le=10)


class WorkspaceUsageRequest(BaseModel):
    paths: list[str] = Field(default_factory=list, max_length=100)
    operations: dict[str, Literal["nothing", "read", "create", "update", "delete"]] = Field(
        default_factory=dict,
    )


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "flugel-files-internet"}


@app.get("/tools")
def get_tools(request: Request) -> dict[str, list[dict[str, Any]]]:
    schemas = request.app.state.registry.get_llm_schemas()
    return {
        "tools": [
            {"type": "function", "function": schema}
            for schema in schemas
        ] + [
            {"type": "function", "function": {
                "name": name, "description": description,
                "parameters": model.model_json_schema(),
            }}
            for name, (model, description) in DOCUMENT_TOOL_SPECS.items()
        ]
    }


@app.post("/document/{tool_name}")
async def document_operation(tool_name: str, request: Request, params: dict[str, Any]) -> dict[str, Any]:
    return await asyncio.to_thread(request.app.state.documents.execute, tool_name, params)


@app.post("/file/search")
async def file_search(request: Request, body: FileSearchRequest) -> dict[str, Any]:
    result = await request.app.state.registry.execute(
        "file_search",
        {"query": body.query, "k": body.k},
    )
    return result.model_dump()


@app.post("/file")
async def file_operation(request: Request, params: dict[str, Any]) -> dict[str, Any]:
    result = await request.app.state.registry.execute("file_crud", params)
    return result.model_dump()


@app.post("/web/search")
async def web_search(request: Request, body: WebSearchRequest) -> dict[str, Any]:
    result = await request.app.state.registry.execute(
        "web_search",
        {"query": body.query},
    )
    return result.model_dump()


@app.post("/web/fetch")
async def web_fetch(request: Request, body: WebFetchRequest) -> dict[str, Any]:
    result = await request.app.state.registry.execute(
        "web_fetch",
        {"url": body.url},
    )
    return result.model_dump()


@app.post("/memory")
async def memory_operation(request: Request, params: dict[str, Any]) -> dict[str, Any]:
    result = await request.app.state.registry.execute("memory", params)
    return result.model_dump()


@app.get("/workspace/points")
def workspace_points(request: Request) -> dict[str, Any]:
    file_index = request.app.state.registry.file_index
    if file_index is None:
        return {"total": 0, "used_count": 0, "points": []}
    return file_index.visualization()


@app.post("/workspace/usage")
def mark_workspace_usage(
    request: Request,
    body: WorkspaceUsageRequest,
) -> dict[str, int]:
    file_index = request.app.state.registry.file_index
    if file_index is None:
        return {"used_count": 0}
    return {
        "used_count": file_index.mark_last_used_paths(
            body.paths,
            body.operations,
        )
    }
