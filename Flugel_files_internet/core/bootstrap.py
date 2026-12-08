# core/bootstrap.py
import asyncio
import os
from modules.file_crud.module import FileCRUD, SandboxConfig
from modules.file_crud.index import WorkspaceFileIndex
from modules.web.module import WebModule, WebModuleConfig
from modules.redis_cache.module import RedisCache, RedisConfig
from modules.vector_db.module import VectorDB, VectorDBConfig
from core.tool_registry import ToolRegistry
from pathlib import Path


async def build_jarvis_core(
    search_provider: str = "jiro",
    workspace_root: str | Path | None = None,
):
    """Собирает все инструменты и возвращает готовый реестр."""

    workspace = Path(
        workspace_root or os.getenv("FLUGEL_WORKSPACE_ROOT") or Path.cwd()
    ).expanduser().resolve()

    # 1. Инициализация кэша (с graceful degradation)
    redis_config = RedisConfig(url="redis://localhost:6379/0")
    cache = RedisCache(redis_config)
    await cache.connect()

    # 2. FileCRUD доступен только внутри каталога, из которого запущен Flugel.
    file_config = SandboxConfig(
        allowed_roots=[workspace]
    )
    file_crud = FileCRUD(file_config)

    # 3. Веб-модуль (с кэшем)
    # core/bootstrap.py
    web_config = WebModuleConfig(
        search_provider=search_provider, max_results=5)
    web = WebModule(web_config, cache=cache)

    # 4. Векторная память
    vector_config = VectorDBConfig(persist_directory="./chroma_db")
    vector_db = VectorDB(vector_config)
    file_index = WorkspaceFileIndex(workspace, vector_db)
    file_index.rebuild()

    # 5. Сборка реестра
    return ToolRegistry(
        file_crud=file_crud,
        web=web,
        vector_db=vector_db,
        file_index=file_index,
    )