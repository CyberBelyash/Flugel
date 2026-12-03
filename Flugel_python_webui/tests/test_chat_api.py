import asyncio
from types import SimpleNamespace

from Flugel_python_webui import service


class FakeResponse:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


class FakeHttpClient:
    def __init__(self, responses):
        self.responses = responses
        self.requests = []

    async def post(self, url, json):
        self.requests.append((url, json))
        return self.responses.pop(0)


def test_chat_forwards_full_history_without_mode(monkeypatch):
    client = FakeHttpClient([
        FakeResponse(200, {"result": {"content": "Answer with context"}}),
    ])
    monkeypatch.setattr(service.app.state, "http_client", client, raising=False)
    request = service.ChatRequest(messages=[
        service.ChatMessage(role="user", content="First question"),
        service.ChatMessage(role="assistant", content="First answer"),
        service.ChatMessage(role="user", content="Follow-up"),
    ])

    result = asyncio.run(service.chat(request))

    assert result == {"reply": "Answer with context"}
    url, payload = client.requests[0]
    assert url.endswith("/route")
    assert payload["source"] == "llm"
    assert payload["payload"]["messages"][-2:] == [
        {"role": "assistant", "content": "First answer"},
        {"role": "user", "content": "Follow-up"},
    ]


def test_archiving_saves_cache_and_vector_memory(monkeypatch):
    client = FakeHttpClient([
        FakeResponse(200, {"archived": True}),
        FakeResponse(200, {"success": True, "data": {"id": "vector-id"}}),
    ])
    monkeypatch.setattr(service.app.state, "http_client", client, raising=False)
    request = service.ChatArchiveRequest(
        session_id="chat-id",
        title="Previous chat",
        messages=[
            service.ChatMessage(role="user", content="Find a topic"),
            service.ChatMessage(role="assistant", content="Here is the result"),
        ],
    )

    result = asyncio.run(service.archive_chat(request))

    assert result["cache_saved"] is True
    assert result["vector_db_saved"] is True
    cache_url, cache_payload = client.requests[0]
    memory_url, memory_payload = client.requests[1]
    assert cache_url.endswith("/conversations/archive")
    assert cache_payload["session_id"] == "chat-id"
    assert memory_url.endswith("/memory")
    assert memory_payload["operation"] == "add"
    assert "user: Find a topic" in memory_payload["text"]
