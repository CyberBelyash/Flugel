# core/bootstrap.py

import logging
from pathlib import Path
from typing import Any

from core.tool_registry import ToolRegistry
from core.whitelist import WhitelistStore
from core.pattern_router import PatternRouter
from core.schemas import OperationResult

from modules.file_crud.module import FileCRUD, SandboxConfig
from modules.web.module import WebModule, WebModuleConfig
from modules.vector_db.module import VectorDB, VectorDBConfig
from modules.redis_cache.module import RedisCache, RedisConfig

log = logging.getLogger("bootstrap")

class WebToolAdapter:

    def __init__(self, web: WebModule):
        self.web = web

    async def execute(self, params: dict) -> OperationResult:
        query = params.get("query", "")
        if not query:
            return OperationResult(
                success=False,
                operation="web_search",
                error="query is empty",
            )
        try:
            data = await self.web.search_and_fetch(query)
            return OperationResult(
                success=True,
                operation="web_search",
                data=data,
            )
        except Exception as e:
            log.exception("web_search failed")
            return OperationResult(
                success=False,
                operation="web_search",
                error=f"{type(e).__name__}: {e}",
            )


class AppLauncherTool:

    def __init__(self, whitelist: WhitelistStore):
        self.whitelist = whitelist

    def execute(self, params: dict) -> OperationResult:
        app_id = params.get("app_id", "")
        try:
            ok, _ = self.whitelist.check(name=app_id)
        except Exception as e:
            return OperationResult(
                success=False,
                operation="app_launch",
                error=f"whitelist check failed: {e}",
            )
        if not ok:
            return OperationResult(
                success=False,
                operation="app_launch",
                error=f"'{app_id}' not in whitelist",
            )
        return OperationResult(
            success=True,
            operation="app_launch",
            data={"app_id": app_id, "note": "launch handled by facade"},
        )


async def build_registry() -> tuple[ToolRegistry, WhitelistStore]:

    log.info("init: redis")
    cache = RedisCache(RedisConfig(url="redis://localhost:6379/0"))
    await cache.connect()

    log.info("init: whitelist")
    whitelist = WhitelistStore("data/whitelist.json", cache=None)

    log.info("init: file_crud")
    file_crud = FileCRUD(SandboxConfig(
        allowed_roots=[
            Path.home() / "Documents",
            Path.home() / "Downloads",
        ],
    ))


    log.info("init: web")
    web = WebModule(WebModuleConfig(search_provider="jiro"), cache=cache)


    log.info("init: vector_db (may take a few seconds)")
    vector_db = VectorDB(VectorDBConfig(persist_directory="./chroma_db"))


    log.info("init: app_launcher")
    from modules.app_launcher.module import AppLauncher
    launcher = AppLauncher()
    log.info("init: tool registry")
    registry = ToolRegistry()

    registry.register("file_crud", file_crud, schema={
        "name": "file_crud",
        "description": "Управление файлами: чтение, запись, поиск, удаление",
        "parameters": {
            "type": "object",
            "properties": {
                "operation": {
                    "type": "string",
                    "enum": ["list", "read", "write", "append", "search",
                             "delete", "move", "info", "mkdir", "confirm"],
                },
                "path": {"type": "string"},
                "content": {"type": "string"},
                "pattern": {"type": "string"},
                "destination": {"type": "string"},
                "overwrite": {
                    "type": "boolean",
                    "description": "Перезаписать существующий файл/папку",
                },
                "confirmation_token": {"type": "string"},
            },
            "required": ["operation"],
        },
    })

    registry.register("web_search", WebToolAdapter(web), schema={
        "name": "web_search",
        "description": "Поиск информации в интернете и загрузка страниц",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Поисковый запрос"},
            },
            "required": ["query"],
        },
    })

    registry.register("memory", vector_db, schema={
        "name": "memory",
        "description": "Долговременная память и поиск по документам",
        "parameters": {
            "type": "object",
            "properties": {
                "operation": {"type": "string",
                              "enum": ["add", "search", "delete"]},
                "text": {"type": "string"},
                "query": {"type": "string"},
                "k": {"type": "integer"},
                "id": {"type": "string"},
                "metadata": {"type": "object"},
            },
            "required": ["operation"],
        },
    })

    registry.register("app_launch", AppLauncherTool(whitelist), schema={
        "name": "app_launch",
        "description": "Запуск разрешённого приложения из белого списка",
        "parameters": {
            "type": "object",
            "properties": {
                "app_id": {"type": "string",
                           "description": "Идентификатор приложения"},
            },
            "required": ["app_id"],
        },
    })

    log.info("registry ready: %s", list(registry.tools.keys()))
    return registry, whitelist


async def build_flugel_core() -> tuple[ToolRegistry, WhitelistStore, PatternRouter]:

    registry, whitelist = await build_registry()
    router = PatternRouter(whitelist=whitelist)
    return registry, whitelist, router