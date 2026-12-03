from typing import Dict, Any, List
from pydantic import BaseModel
from core.schemas import OperationResult
from modules.file_crud.module import FileCRUD
from modules.web.module import WebModule
from modules.vector_db.module import VectorDB


class ToolRegistry:
    def __init__(self, file_crud: FileCRUD, web: WebModule, vector_db: VectorDB):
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

    def get_llm_schemas(self) -> List[Dict]:
        """Возвращает список схем для LLM tool calling"""
        return [t["schema"] for t in self.tools.values()]

    async def execute(self, tool_name: str, params: Dict[str, Any]) -> OperationResult:
        """Выполняет инструмент по имени и параметрам"""
        if tool_name not in self.tools:
            return OperationResult(success=False, operation=tool_name, error="Инструмент не найден")

        instance = self.tools[tool_name]["instance"]

        # WebModule и VectorDB используют разные названия методов,
        # приведем их к единому execute или вызовем напрямую
        if tool_name == "web_search":
            result_data = await instance.search_and_fetch(params.get("query", ""))
            return OperationResult(success=True, operation="web_search", data=result_data)
        elif tool_name == "file_crud":
            return instance.execute(params)
        elif tool_name == "memory":
            return instance.execute(params)

        return OperationResult(success=False, operation=tool_name, error="Ошибка маршрутизации инструмента")