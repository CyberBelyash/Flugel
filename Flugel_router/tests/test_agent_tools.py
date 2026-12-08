import asyncio
import json
from types import SimpleNamespace

from Flugel_router.service import _route_llm_with_tools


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
    assert client.completion_count == 2
    assert client.executed_tools == [
        ("http://files/web/search", {"query": "weather today"}),
        ("http://files/file/search", {"query": "project notes"}),
    ]
    assert client.last_file_usage == ["C:/workspace/notes.md"]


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
