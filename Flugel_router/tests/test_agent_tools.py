import asyncio
import json
from types import SimpleNamespace

import Flugel_router.tools as router_tools
from Flugel_router.service import _file_action, _route_llm_with_tools


class FakeResponse:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


class FakeHttpClient:
    def __init__(self):
        self.completion_count = 0
        self.executed_tools = []
        self.last_file_usage = None
        self.last_file_operations = None

    async def get(self, url):
        if url == "http://files/tools":
            return FakeResponse(200, {"tools": [
                {"type": "function", "function": {"name": "web_search"}},
                {"type": "function", "function": {"name": "file_search"}},
            ]})
        assert url == "http://executor/tools"
        return FakeResponse(200, {"tools": []})

    async def post(self, url, json, timeout=None):
        if url == "http://cache/completion":
            self.completion_count += 1
            if self.completion_count == 1:
                assert json["model"] == "openai/gpt-4o-mini"
                assert json["is_local_model"] is False
                assert json["ollama_base_url"] == "http://localhost:11434"
                assert json["messages"][-2:] == [
                    {"role": "user", "content": "earlier question"},
                    {"role": "assistant", "content": "earlier answer"},
                ]
                return FakeResponse(200, {
                    "message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [{
                            "id": "call-search-1",
                            "type": "function",
                            "function": {
                                "name": "web_search",
                                "arguments": "{\"query\": \"weather today\"}",
                            },
                        }, {
                            "id": "call-file-search-1",
                            "type": "function",
                            "function": {
                                "name": "file_search",
                                "arguments": "{\"query\": \"project notes\"}",
                            },
                        }],
                    },
                })

            assert json["messages"][-1]["role"] == "tool"
            assert json["messages"][-1]["tool_call_id"] == "call-file-search-1"
            assert "search result" in json["messages"][-1]["content"]
            return FakeResponse(200, {
                "message": {"role": "assistant", "content": "Here is the answer."},
            })

        if url == "http://files/workspace/usage":
            self.last_file_usage = json["paths"]
            self.last_file_operations = json["operations"]
            return FakeResponse(200, {"used_count": len(json["paths"])})
        self.executed_tools.append((url, json))
        if url.endswith("/file/search"):
            return FakeResponse(200, {
                "success": True,
                "data": {"results": [{
                    "path": "C:/workspace/notes.md",
                    "relative_path": "notes.md",
                    "content": "search result",
                }]},
            })
        return FakeResponse(200, {"success": True, "data": "search result"})


def test_router_executes_model_selected_files_tool(monkeypatch):
    monkeypatch.setenv("FLUGEL_LOGS_CACHE_URL", "http://cache")
    monkeypatch.setenv("FLUGEL_FILES_INTERNET_URL", "http://files")
    client = FakeHttpClient()
    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(http_client=client)),
    )

    async def run_agent():
        return await _route_llm_with_tools(
                {
                    "system_prompt": "system",
                    "messages": [
                        {"role": "user", "content": "earlier question"},
                        {"role": "assistant", "content": "earlier answer"},
                    ],
                    "model": "openai/gpt-4o-mini",
                    "is_local_model": False,
                    "ollama_base_url": "http://localhost:11434",
                },
            request,
            {
                    "FLUGEL_LOGS_CACHE_URL": "http://cache",
                "FLUGEL_FILES_INTERNET_URL": "http://files",
                    "FLUGEL_EXECUTOR_URL": "http://executor",
            },
        )

    response = asyncio.run(run_agent())
    result = json.loads(response.body)

    assert response.status_code == 200
    assert result["result"]["content"] == "Here is the answer."
    assert result["result"]["tool_outputs"] == [
        {
            "function": "web_search",
            "arguments": {"query": "weather today"},
            "output": {"success": True, "data": "search result"},
        },
        {
            "function": "file_search",
            "arguments": {"query": "project notes"},
            "output": {
                "success": True,
                "data": {"results": [{
                    "path": "C:/workspace/notes.md",
                    "relative_path": "notes.md",
                    "content": "search result",
                }]},
            },
        },
    ]
    assert client.completion_count == 2
    assert client.executed_tools == [
        ("http://files/web/search", {"query": "weather today"}),
        ("http://files/file/search", {"query": "project notes"}),
    ]
    assert client.last_file_usage == ["C:/workspace/notes.md"]
    assert client.last_file_operations == {"C:/workspace/notes.md": "read"}


def test_router_forwards_local_ollama_model_settings(monkeypatch):
    monkeypatch.setenv("FLUGEL_LOGS_CACHE_URL", "http://cache")
    monkeypatch.setenv("FLUGEL_FILES_INTERNET_URL", "http://files")
    tool_requests = []
    file_usage = []

    async def call_local_tool(service, method, endpoint, payload=None):
        tool_requests.append((service, method, endpoint, payload))
        return {"success": True, "data": {"results": [{"path": "notes.md"}]}}

    monkeypatch.setattr(router_tools, "_call_tool_service", call_local_tool)

    class LocalModelClient:
        def __init__(self):
            self.completion_count = 0

        async def post(self, url, json, timeout=None):
            if url == "http://cache/completion":
                assert json["model"] == "llama3.1:8b"
                assert json["is_local_model"] is True
                assert json["ollama_base_url"] == "http://ollama:11434"
                assert {item["function"]["name"] for item in json["tools"]} == set(
                    router_tools.LOCAL_TOOLS
                )
                self.completion_count += 1
                if self.completion_count == 1:
                    return FakeResponse(200, {"message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [{
                            "id": "local-search-1",
                            "function": {
                                "name": "file_search",
                                "arguments": "{\"query\": \"notes\"}",
                            },
                        }],
                    }})
                assert json["messages"][-1]["role"] == "tool"
                assert "notes.md" in json["messages"][-1]["content"]
                return FakeResponse(200, {"message": {
                    "role": "assistant",
                    "content": "Локальный ответ",
                }})
            assert url == "http://files/workspace/usage"
            file_usage.append(json)
            return FakeResponse(200, {"used_count": 0})

    client = LocalModelClient()
    request = SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(http_client=client),
        ),
    )
    response = asyncio.run(_route_llm_with_tools(
        {
            "messages": [{"role": "user", "content": "Привет"}],
            "model": "llama3.1:8b",
            "is_local_model": True,
            "ollama_base_url": "http://ollama:11434",
        },
        request,
        {
            "FLUGEL_LOGS_CACHE_URL": "http://cache",
            "FLUGEL_FILES_INTERNET_URL": "http://files",
            "FLUGEL_EXECUTOR_URL": "http://executor",
        },
    ))

    assert response.status_code == 200
    assert json.loads(response.body)["result"]["content"] == "Локальный ответ"
    assert client.completion_count == 2
    assert tool_requests == [
        ("files", "POST", "/file/search", {"query": "notes", "k": 5}),
    ]
    assert file_usage == [{
        "paths": ["notes.md"],
        "operations": {"notes.md": "read"},
    }]


def test_router_includes_verified_search_results_in_current_answer(monkeypatch):
    monkeypatch.setenv("FLUGEL_LOGS_CACHE_URL", "http://cache")
    search_calls = []
    search_result = {
        "success": True,
        "operation": "web_search",
        "data": {
            "query": "погода Минск на этой неделе",
            "results": [{
                "title": "Прогноз погоды Минск",
                "url": "https://weather.example/minsk",
                "snippet": "Прогноз на семь дней.",
            }],
            "fetched": [],
        },
    }

    async def call_local_tool(service, method, endpoint, payload=None):
        search_calls.append((service, method, endpoint, payload))
        return search_result

    monkeypatch.setattr(router_tools, "_call_tool_service", call_local_tool)

    class SearchClient:
        async def post(self, url, json, timeout=None):
            if url == "http://cache/completion":
                assert not any(
                    item["function"]["name"] == "web_search"
                    for item in json["tools"]
                )
                assert "Прогноз погоды Минск" in json["messages"][1]["content"]
                return FakeResponse(200, {"message": {
                    "role": "assistant",
                    "content": "Вот прогноз.",
                }})
            assert url == "http://files/workspace/usage"
            return FakeResponse(200, {"used_count": 0})

    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(http_client=SearchClient())),
    )
    response = asyncio.run(_route_llm_with_tools(
        {
            "messages": [{
                "role": "user",
                "content": "Какая погода будет в Минске на этой неделе?",
            }],
            "model": "llama3.1:8b",
            "is_local_model": True,
        },
        request,
        {
            "FLUGEL_LOGS_CACHE_URL": "http://cache",
            "FLUGEL_FILES_INTERNET_URL": "http://files",
            "FLUGEL_EXECUTOR_URL": "http://executor",
        },
    ))

    content = json.loads(response.body)["result"]["content"]
    assert response.status_code == 200
    assert "Вот прогноз." in content
    assert "Прогноз погоды Минск" in content
    assert "https://weather.example/minsk" in content
    assert json.loads(response.body)["result"]["tool_outputs"] == [{
        "function": "web_search",
        "arguments": {"query": "Какая погода будет в Минске на этой неделе?"},
        "output": search_result,
    }]
    assert search_calls == [(
        "files",
        "POST",
        "/web/search",
        {"query": "Какая погода будет в Минске на этой неделе?"},
    )]


def test_router_does_not_repeat_search_for_search_results_followup(monkeypatch):
    monkeypatch.setenv("FLUGEL_LOGS_CACHE_URL", "http://cache")
    search_calls = []

    class FollowupClient:
        def __init__(self):
            self.completion_payload = None

        async def post(self, url, json, timeout=None):
            if url == "http://cache/completion":
                self.completion_payload = json
                return FakeResponse(200, {"message": {
                    "role": "assistant",
                    "content": "Вот ответ на ваш запрос.",
                }})
            assert url == "http://files/workspace/usage"
            return FakeResponse(200, {"used_count": 0})

    client = FollowupClient()
    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(http_client=client)),
    )
    response = asyncio.run(_route_llm_with_tools(
        {
            "messages": [
                {"role": "user", "content": "Какая погода будет в Минске?"},
                {"role": "assistant", "content": "В Минске будет прохладно."},
                {"role": "user", "content": "выведи поисковую выдачу"},
            ],
            "model": "llama3.1:8b",
            "is_local_model": True,
        },
        request,
        {
            "FLUGEL_LOGS_CACHE_URL": "http://cache",
            "FLUGEL_FILES_INTERNET_URL": "http://files",
            "FLUGEL_EXECUTOR_URL": "http://executor",
        },
    ))

    content = json.loads(response.body)["result"]["content"]
    assert response.status_code == 200
    assert content == "Вот ответ на ваш запрос."
    assert client.completion_payload is not None
    assert any(
        item["function"]["name"] == "web_search"
        for item in client.completion_payload["tools"]
    )
    assert not any(
        "Результаты поиска по запросу" in message.get("content", "")
        for message in client.completion_payload["messages"]
    )
    assert search_calls == []


def test_local_web_fetch_posts_url_to_files_service(monkeypatch):
    requests = []

    async def call_local_tool(service, method, endpoint, payload=None):
        requests.append((service, method, endpoint, payload))
        return {
            "success": True,
            "operation": "web_fetch",
            "data": {
                "url": payload["url"],
                "content": "Readable article text.",
                "content_length": 22,
            },
            "error": None,
        }

    monkeypatch.setattr(router_tools, "_call_tool_service", call_local_tool)
    result = asyncio.run(router_tools.web_fetch.ainvoke({
        "url": "https://example.com/article",
    }))

    assert result["success"] is True
    assert result["data"]["content"] == "Readable article text."
    assert requests == [(
        "files",
        "POST",
        "/web/fetch",
        {"url": "https://example.com/article"},
    )]


def test_openrouter_dispatches_web_fetch_to_files_service(monkeypatch):
    monkeypatch.setenv("FLUGEL_LOGS_CACHE_URL", "http://cache")
    monkeypatch.setenv("FLUGEL_FILES_INTERNET_URL", "http://files")
    monkeypatch.setenv("FLUGEL_EXECUTOR_URL", "http://executor")

    class OpenRouterFetchClient:
        def __init__(self):
            self.posts = []
            self.completions = 0

        async def get(self, url):
            if url == "http://files/tools":
                return FakeResponse(200, {"tools": [{
                    "type": "function",
                    "function": {"name": "web_fetch"},
                }]})
            assert url == "http://executor/tools"
            return FakeResponse(200, {"tools": []})

        async def post(self, url, json, timeout=None):
            self.posts.append((url, json))
            if url == "http://cache/completion":
                self.completions += 1
                if self.completions > 1:
                    return FakeResponse(200, {"message": {
                        "role": "assistant",
                        "content": "Страница содержит Article body.",
                    }})
                return FakeResponse(200, {"message": {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [{
                        "id": "fetch-1",
                        "function": {
                            "name": "web_fetch",
                            "arguments": "{\"url\":\"https://example.com/article\"}",
                        },
                    }],
                }})
            if url == "http://files/web/fetch":
                return FakeResponse(200, {
                    "success": True,
                    "operation": "web_fetch",
                    "data": {
                        "url": "https://example.com/article",
                        "content": "Article body",
                        "content_length": 12,
                    },
                })
            if url == "http://files/workspace/usage":
                return FakeResponse(200, {"used_count": 0})
            raise AssertionError(f"Unexpected URL: {url}")

    client = OpenRouterFetchClient()
    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(http_client=client)),
    )
    response = asyncio.run(_route_llm_with_tools(
        {
            "messages": [{"role": "user", "content": "Read https://example.com/article"}],
            "model": "openai/gpt-4o-mini",
            "is_local_model": False,
        },
        request,
        {
            "FLUGEL_LOGS_CACHE_URL": "http://cache",
            "FLUGEL_FILES_INTERNET_URL": "http://files",
            "FLUGEL_EXECUTOR_URL": "http://executor",
        },
    ))

    assert response.status_code == 200
    assert any(
        url == "http://files/web/fetch"
        and payload == {"url": "https://example.com/article"}
        for url, payload in client.posts
    )
    assert "Article body" in json.loads(response.body)["result"]["content"]


def test_router_does_not_let_model_invent_results_when_search_is_empty(monkeypatch):
    monkeypatch.setenv("FLUGEL_LOGS_CACHE_URL", "http://cache")

    async def empty_search(service, method, endpoint, payload=None):
        return {
            "success": True,
            "operation": "web_search",
            "data": {"query": payload["query"], "results": [], "fetched": []},
        }

    monkeypatch.setattr(router_tools, "_call_tool_service", empty_search)

    class EmptySearchClient:
        def __init__(self):
            self.completion_calls = 0

        async def post(self, url, json, timeout=None):
            if url == "http://cache/completion":
                self.completion_calls += 1
                raise AssertionError("The LLM must not invent data when search is empty")
            return FakeResponse(200, {"used_count": 0})

    client = EmptySearchClient()
    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(http_client=client)),
    )
    response = asyncio.run(_route_llm_with_tools(
        {
            "messages": [{"role": "user", "content": "Какая погода в Минске сегодня?"}],
            "model": "llama3.1:8b",
            "is_local_model": True,
        },
        request,
        {
            "FLUGEL_LOGS_CACHE_URL": "http://cache",
            "FLUGEL_FILES_INTERNET_URL": "http://files",
            "FLUGEL_EXECUTOR_URL": "http://executor",
        },
    ))

    assert response.status_code == 200
    assert "не содержит результатов" in json.loads(response.body)["result"]["content"]
    assert client.completion_calls == 0


def test_local_file_write_passes_content_to_files_service(monkeypatch):
    monkeypatch.setenv("FLUGEL_LOGS_CACHE_URL", "http://cache")
    tool_requests = []
    file_usage = []

    async def call_local_tool(service, method, endpoint, payload=None):
        tool_requests.append((service, method, endpoint, payload))
        return {
            "success": True,
            "operation": "write",
            "data": {"path": "created/stihi.txt", "bytes": len(payload["content"])},
        }

    monkeypatch.setattr(router_tools, "_call_tool_service", call_local_tool)
    write_call_arguments = json.dumps({
        "path": "created/stihi.txt",
        "content": "Солнце взойдет высоко.",
        "overwrite": True,
    }, ensure_ascii=False)

    class LocalWriteClient:
        def __init__(self):
            self.completion_count = 0

        async def post(self, url, json, timeout=None):
            if url == "http://cache/completion":
                self.completion_count += 1
                assert "write_file" in {
                    schema["function"]["name"] for schema in json["tools"]
                }
                if self.completion_count == 1:
                    return FakeResponse(200, {"message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [{
                            "id": "local-write-1",
                            "function": {
                                "name": "write_file",
                                "arguments": write_call_arguments,
                            },
                        }],
                    }})
                assert json["messages"][-1]["role"] == "tool"
                assert '"success": true' in json["messages"][-1]["content"]
                return FakeResponse(200, {"message": {
                    "role": "assistant",
                    "content": "Текст записан.",
                }})
            assert url == "http://files/workspace/usage"
            file_usage.append(json)
            return FakeResponse(200, {"used_count": 1})

    client = LocalWriteClient()
    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(http_client=client)),
    )
    response = asyncio.run(_route_llm_with_tools(
        {
            "messages": [{"role": "user", "content": "Запиши текст в файл"}],
            "model": "llama3.1:8b",
            "is_local_model": True,
        },
        request,
        {
            "FLUGEL_LOGS_CACHE_URL": "http://cache",
            "FLUGEL_FILES_INTERNET_URL": "http://files",
            "FLUGEL_EXECUTOR_URL": "http://executor",
        },
    ))

    assert response.status_code == 200
    assert json.loads(response.body)["result"]["content"] == "Текст записан."
    assert tool_requests == [(
        "files",
        "POST",
        "/file",
        {
            "path": "created/stihi.txt",
            "content": "Солнце взойдет высоко.",
            "overwrite": True,
            "operation": "write",
        },
    )]
    assert file_usage == [{
        "paths": ["created/stihi.txt"],
        "operations": {"created/stihi.txt": "update"},
    }]


def test_local_file_write_rejects_missing_content(monkeypatch):
    async def unexpected_call(*args, **kwargs):
        raise AssertionError("Files service must not be called for a content-less write")

    monkeypatch.setattr(router_tools, "_call_tool_service", unexpected_call)
    result = asyncio.run(router_tools.file_crud.ainvoke({
        "operation": "write",
        "path": "created/stihi.txt",
    }))

    assert result["success"] is False
    assert "content" in result["error"]


def test_local_write_file_schema_requires_content_and_restricts_crud_operations():
    schemas = {
        item["function"]["name"]: item["function"]["parameters"]
        for item in router_tools.local_tool_schemas()
    }

    assert schemas["write_file"]["required"] == ["path", "content"]
    assert schemas["file_crud"]["properties"]["operation"]["enum"] == [
        "list",
        "read",
        "search",
        "delete",
        "move",
        "info",
        "mkdir",
        "confirm",
    ]
    assert schemas["create_directory"]["required"] == ["path"]


def test_local_file_tools_normalize_virtual_workspace_paths(monkeypatch):
    requests = []

    async def call_tool_service(service, method, endpoint, payload=None):
        requests.append((service, method, endpoint, payload))
        return {"success": True}

    monkeypatch.setattr(router_tools, "_call_tool_service", call_tool_service)

    asyncio.run(router_tools.create_directory.ainvoke({
        "path": r"C:\workspace\huh",
    }))
    asyncio.run(router_tools.write_file.ainvoke({
        "path": "/workspace/huh/poem-1.txt",
        "content": "Стихотворение",
    }))
    asyncio.run(router_tools.file_crud.ainvoke({
        "operation": "move",
        "path": "/workspace/poem-1.txt",
        "destination": r"C:\workspace\huh\poem-1.txt",
    }))

    assert requests == [
        ("files", "POST", "/file", {
            "operation": "mkdir",
            "path": "huh",
        }),
        ("files", "POST", "/file", {
            "operation": "write",
            "path": "huh/poem-1.txt",
            "content": "Стихотворение",
            "overwrite": None,
        }),
        ("files", "POST", "/file", {
            "operation": "move",
            "path": "poem-1.txt",
            "destination": "huh/poem-1.txt",
        }),
    ]


def test_local_model_uses_directory_tool_and_cannot_claim_failed_creation(monkeypatch):
    monkeypatch.setenv("FLUGEL_LOGS_CACHE_URL", "http://cache")
    tool_requests = []

    async def call_tool_service(service, method, endpoint, payload=None):
        tool_requests.append((service, method, endpoint, payload))
        return {
            "success": False,
            "operation": "mkdir",
            "error": "Недостаточно прав",
        }

    monkeypatch.setattr(router_tools, "_call_tool_service", call_tool_service)

    class FailedDirectoryClient:
        def __init__(self):
            self.completion_count = 0

        async def post(self, url, json, timeout=None):
            if url == "http://cache/completion":
                self.completion_count += 1
                if self.completion_count == 1:
                    assert "create_directory" in {
                        item["function"]["name"] for item in json["tools"]
                    }
                    return FakeResponse(200, {"message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [{
                            "id": "mkdir-1",
                            "function": {
                                "name": "create_directory",
                                "arguments": '{"path":"huh"}',
                            },
                        }],
                    }})
                assert json["messages"][-1]["role"] == "tool"
                return FakeResponse(200, {"message": {
                    "role": "assistant",
                    "content": "Папка создана.",
                }})
            assert url == "http://files/workspace/usage"
            return FakeResponse(200, {"used_count": 0})

    client = FailedDirectoryClient()
    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(http_client=client)),
    )
    response = asyncio.run(_route_llm_with_tools(
        {
            "messages": [{"role": "user", "content": "Создай папку huh"}],
            "model": "llama3.1:8b",
            "is_local_model": True,
        },
        request,
        {
            "FLUGEL_LOGS_CACHE_URL": "http://cache",
            "FLUGEL_FILES_INTERNET_URL": "http://files",
            "FLUGEL_EXECUTOR_URL": "http://executor",
        },
    ))

    result = json.loads(response.body)["result"]
    assert result["content"] == (
        "Операция не выполнена: create_directory вернул ошибку: "
        "Недостаточно прав. Не удалось подтвердить успешное изменение."
    )
    assert result["tool_outputs"][0]["function"] == "create_directory"
    assert tool_requests == [(
        "files",
        "POST",
        "/file",
        {"operation": "mkdir", "path": "huh"},
    )]


def test_write_file_rejects_blank_content(monkeypatch):
    async def unexpected_call(*args, **kwargs):
        raise AssertionError("Files service must not be called for blank content")

    monkeypatch.setattr(router_tools, "_call_tool_service", unexpected_call)
    result = asyncio.run(router_tools.write_file.ainvoke({
        "path": "created/stihi.txt",
        "content": "   ",
    }))

    assert result["success"] is False
    assert "content" in result["error"]


def test_file_operations_map_to_visualization_actions():
    assert _file_action("read", {}) == "read"
    assert _file_action("write", {}) == "create"
    assert _file_action("write", {"overwrite": True}) == "update"
    assert _file_action("append", {}) == "update"
    assert _file_action("delete", {}) == "delete"
    assert _file_action("unknown", {}) is None


def test_router_routes_model_selected_application_launch(monkeypatch):
    monkeypatch.setenv("FLUGEL_LOGS_CACHE_URL", "http://cache")
    monkeypatch.setenv("FLUGEL_FILES_INTERNET_URL", "http://files")
    monkeypatch.setenv("FLUGEL_EXECUTOR_URL", "http://executor")

    class ApplicationClient:
        def __init__(self):
            self.round = 0
            self.get_requests = []
            self.post_requests = []

        async def get(self, url):
            self.get_requests.append(url)
            if url == "http://files/tools":
                    return FakeResponse(200, {"tools": [{
                        "type": "function",
                        "function": {"name": "file_crud"},
                    }]})
            assert url == "http://executor/tools"
            return FakeResponse(200, {"tools": [{
                "type": "function",
                "function": {"name": "launch_application"},
            }]})

        async def post(self, url, json, timeout=None):
            self.post_requests.append((url, json))
            if url == "http://files/workspace/usage":
                return FakeResponse(200, {"used_count": 0})
            if url == "http://cache/completion":
                self.round += 1
                if self.round == 1:
                    return FakeResponse(200, {"message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [{
                            "id": "launch-1",
                            "function": {
                                "name": "launch_application",
                                "arguments": "{\"app_name\": \"Notepad\"}",
                            },
                        }],
                    }})
                assert "started" in json["messages"][-1]["content"]
                return FakeResponse(200, {"message": {
                    "role": "assistant",
                    "content": "Notepad открыт.",
                }})
            assert url == "http://executor/execute"
            assert json == {"app_name": "Notepad"}
            return FakeResponse(200, {"started": True, "application": "Notepad", "pid": 42})

    client = ApplicationClient()
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(http_client=client)))
    defaults = {
        "FLUGEL_LOGS_CACHE_URL": "http://cache",
        "FLUGEL_FILES_INTERNET_URL": "http://files",
        "FLUGEL_EXECUTOR_URL": "http://executor",
    }

    response = asyncio.run(_route_llm_with_tools(
        {"system_prompt": "system", "messages": [{"role": "user", "content": "Open Notepad"}]},
        request,
        defaults,
    ))

    assert response.status_code == 200
    assert json.loads(response.body)["result"]["content"] == "Notepad открыт."
    assert client.get_requests == ["http://files/tools", "http://executor/tools"]
