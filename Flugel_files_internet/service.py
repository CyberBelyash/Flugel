import os
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from pydantic import BaseModel

from core.bootstrap import build_jarvis_core


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.registry = await build_jarvis_core(
        search_provider=os.getenv("FLUGEL_WEB_SEARCH_PROVIDER", "ddgs")
    )
    try:
        yield
    finally:
        web_module = app.state.registry.tools["web_search"]["instance"]
        if web_module.cache:
            await web_module.cache.close()


app = FastAPI(title="Flugel Files and Internet Service", lifespan=lifespan)


class WebSearchRequest(BaseModel):
    query: str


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
        ]
    }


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


@app.post("/memory")
async def memory_operation(request: Request, params: dict[str, Any]) -> dict[str, Any]:
    result = await request.app.state.registry.execute("memory", params)
    return result.model_dump()