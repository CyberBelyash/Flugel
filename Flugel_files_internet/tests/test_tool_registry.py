import pytest
from unittest.mock import MagicMock, AsyncMock
from core.tool_registry import ToolRegistry
from core.schemas import OperationResult
from modules.web.module import WebFetchResult


# Фикстура создает реестр с фейковыми модулями
@pytest.fixture
def registry():
    # Фейковый FileCRUD
    file_crud = MagicMock()
    file_crud.execute.return_value = OperationResult(success=True, operation="read", data={"content": "file text"})

    # Фейковый WebModule (метод async)
    web = MagicMock()
    web.search_and_fetch = AsyncMock(return_value={"query": "test", "fetched": []})
    web.fetch = AsyncMock(return_value=WebFetchResult(
        url="https://example.com",
        content="Page text",
        content_length=9,
    ))

    # Фейковый VectorDB
    vector_db = MagicMock()
    vector_db.execute.return_value = OperationResult(success=True, operation="search", data={"results": []})

    return ToolRegistry(file_crud=file_crud, web=web, vector_db=vector_db)


def test_llm_schemas_structure(registry):
    schemas = registry.get_llm_schemas()

    assert len(schemas) == 4
    tool_names = [s["name"] for s in schemas]
    assert "file_crud" in tool_names
    assert "web_search" in tool_names
    assert "web_fetch" in tool_names
    assert "memory" in tool_names

    for schema in schemas:
        assert "parameters" in schema
        assert schema["parameters"]["type"] == "object"
        assert "properties" in schema["parameters"]


@pytest.mark.asyncio
async def test_execute_file_crud(registry):
    # registry.tools["file_crud"]["instance"] — это наш MagicMock
    result = await registry.execute("file_crud", {"operation": "read", "path": "test.txt"})

    assert result.success is True
    assert result.operation == "read"
    # Проверяем, что метод execute фейкового модуля был вызван с нужными аргументами
    registry.tools["file_crud"]["instance"].execute.assert_called_once_with(
        {"operation": "read", "path": "test.txt"}
    )


@pytest.mark.asyncio
async def test_execute_web_search(registry):
    result = await registry.execute("web_search", {"query": "python"})

    assert result.success is True
    assert result.operation == "web_search"
    # Проверяем, что был вызван именно search_and_fetch (а не execute)
    registry.tools["web_search"]["instance"].search_and_fetch.assert_called_once_with("python")


@pytest.mark.asyncio
async def test_execute_web_fetch_returns_page_text(registry):
    result = await registry.execute("web_fetch", {"url": "https://example.com"})

    assert result.success is True
    assert result.operation == "web_fetch"
    assert result.data == {
        "url": "https://example.com",
        "content": "Page text",
        "content_length": 9,
    }
    registry.tools["web_fetch"]["instance"].fetch.assert_awaited_once_with(
        "https://example.com"
    )


@pytest.mark.asyncio
async def test_execute_unknown_tool(registry):
    result = await registry.execute("unknown_tool", {})

    assert result.success is False
    assert "не найден" in result.error


@pytest.mark.asyncio
async def test_execute_returns_operation_result(registry):
    res1 = await registry.execute("file_crud", {})
    res2 = await registry.execute("web_search", {"query": "test"})
    res3 = await registry.execute("memory", {})

    assert isinstance(res1, OperationResult)
    assert isinstance(res2, OperationResult)
    assert isinstance(res3, OperationResult)