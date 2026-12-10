import logging
from typing import Dict, Any, List
from pydantic import BaseModel
from core.schemas import OperationResult
from modules.file_crud.module import FileCRUD
from modules.file_crud.index import WorkspaceFileIndex
from modules.web.module import WebModule
from modules.vector_db.module import VectorDB

logger = logging.getLogger(__name__)


class ToolRegistry:
    def __init__(
        self,
        file_crud: FileCRUD,
        web: WebModule,
        vector_db: VectorDB,
        file_index: WorkspaceFileIndex | None = None,
    ):
        self.file_index = file_index
        self.tools = {
            "file_crud": {
                "instance": file_crud,
                "schema": {
                    "name": "file_crud",
                    "description": "Управление файлами: чтение, запись, поиск, удаление",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "operation": {"type": "string",
                                          "enum": ["list", "read", "write", "append", "search", "delete", "move",
                                                   "info", "mkdir", "confirm"]},
                            "path": {"type": "string"},
                            "content": {"type": "string"},
                            "pattern": {"type": "string"},
                            "contains": {"type": "string"},
                            "recursive": {"type": "boolean"},
                            "overwrite": {"type": "boolean"},
                            "destination": {"type": "string"},
                            "confirmation_token": {"type": "string"}
                        },
                        "required": ["operation"]
                    }
                }
            },
            "web_search": {
                "instance": web,
                "schema": {
                    "name": "web_search",
                    "description": "Поиск информации в интернете и загрузка страниц",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "query": {"type": "string", "description": "Поисковый запрос"}
                        },
                        "required": ["query"]
                    }
                }
            },
            "web_fetch": {
                "instance": web,
                "schema": {
                    "name": "web_fetch",
                    "description": "Загружает страницу по URL и возвращает только её текстовое содержимое.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "url": {
                                "type": "string",
                                "description": "Публичный URL страницы с http:// или https://",
                            }
                        },
                        "required": ["url"],
                    },
                },
            },
            "memory": {
                "instance": vector_db,
                "schema": {
                    "name": "memory",
                    "description": "Долговременная память и поиск по документам",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "operation": {"type": "string", "enum": ["add", "search", "delete"]},
                            "text": {"type": "string"},
                            "query": {"type": "string"},
                            "k": {"type": "integer"},
                            "id": {"type": "string"},
                            "metadata": {"type": "object"}
                        },
                        "required": ["operation"]
                    }
                }
            }
        }
        if self.file_index is not None:
            self.tools["file_search"] = {
                "instance": self.file_index,
                "schema": {
                    "name": "file_search",
                    "description": (
                        "Находит текстовые файлы в текущем рабочем каталоге по имени и содержимому. "
                        "Возвращает абсолютный path и фрагмент содержимого; для чтения или изменения "
                        "полного файла затем используй file_crud с этим path."
                    ),
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "query": {"type": "string", "description": "Имя файла или смысловой запрос"},
                            "k": {"type": "integer", "minimum": 1, "maximum": 10},
                        },
                        "required": ["query"],
                    },
                },
            }

    def get_llm_schemas(self) -> List[Dict]:
        """Возвращает список схем для LLM tool calling"""
        return [t["schema"] for t in self.tools.values()]

    async def execute(self, tool_name: str, params: Dict[str, Any]) -> OperationResult:
        """Выполняет инструмент по имени и параметрам"""
        if tool_name not in self.tools:
            return OperationResult(success=False, operation=tool_name, error="Инструмент не найден")

        instance = self.tools[tool_name]["instance"]

        if tool_name == "file_search":
            return instance.search(params.get("query", ""), params.get("k", 5))

        # WebModule и VectorDB используют разные названия методов,
        # приведем их к единому execute или вызовем напрямую
        if tool_name == "web_search":
            result_data = await instance.search_and_fetch(params.get("query", ""))
            return OperationResult(success=True, operation="web_search", data=result_data)
        elif tool_name == "web_fetch":
            result = await instance.fetch(params.get("url", ""))
            return OperationResult(
                success=result.error is None,
                operation="web_fetch",
                data={
                    "url": result.url,
                    "content": result.content,
                    "content_length": result.content_length,
                },
                error=result.error,
            )
        elif tool_name == "file_crud":
            result = instance.execute(params)
            if result.success and self.file_index is not None:
                operation = params.get("operation")
                try:
                    if operation in {"write", "append"} and params.get("path"):
                        self.file_index.sync_file(params["path"])
                    elif operation == "confirm":
                        self.file_index.rebuild()
                except Exception as exc:
                    logger.exception("File changed, but Chroma index could not be updated")
                    if isinstance(result.data, dict):
                        result.data["index_warning"] = str(exc)
            return result
        elif tool_name == "memory":
            return instance.execute(params)

        return OperationResult(success=False, operation=tool_name, error="Ошибка маршрутизации инструмента")