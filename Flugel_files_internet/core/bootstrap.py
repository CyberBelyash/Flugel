# core/bootstrap.py
import asyncio
from modules.file_crud.module import FileCRUD, SandboxConfig
from modules.web.module import WebModule, WebModuleConfig
from modules.redis_cache.module import RedisCache, RedisConfig
from modules.vector_db.module import VectorDB, VectorDBConfig
from core.tool_registry import ToolRegistry
from pathlib import Path


async def build_jarvis_core(search_provider: str = "jiro"):
    """Собирает все инструменты и возвращает готовый реестр."""

    # 1. Инициализация кэша (с graceful degradation)
    redis_config = RedisConfig(url="redis://localhost:6379/0")
    cache = RedisCache(redis_config)
    await cache.connect()

    # 2. Файловый CRUD (sandbox в домашней папке пользователя)
    file_config = SandboxConfig(
        allowed_roots=[Path.home() / "Documents", Path.home() / "Downloads"]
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

    # 5. Сборка реестра
    return ToolRegistry(file_crud=file_crud, web=web, vector_db=vector_db)