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

    async def get(self, url):
        assert url == "http://files/tools"
        return FakeResponse(200, {"tools": [{"type": "function", "function": {"name": "web_search"}}]})

    async def post(self, url, json):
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
                        }],
                    },
                })

            assert json["messages"][-1]["role"] == "tool"
            assert json["messages"][-1]["tool_call_id"] == "call-search-1"
            assert "search result" in json["messages"][-1]["content"]
            return FakeResponse(200, {
                "message": {"role": "assistant", "content": "Here is the answer."},
            })

        self.executed_tools.append((url, json))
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
            },
        )

    response = asyncio.run(run_agent())
    result = json.loads(response.body)

    assert response.status_code == 200
    assert result["result"]["content"] == "Here is the answer."
    assert client.completion_count == 2
    assert client.executed_tools == [
        ("http://files/web/search", {"query": "weather today"}),
    ]
