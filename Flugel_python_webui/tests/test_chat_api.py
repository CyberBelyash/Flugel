import asyncio
import io
from types import SimpleNamespace

import pytest
from starlette.datastructures import UploadFile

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
        self.get_responses = []
        self.get_requests = []
        self.uploads = []

    async def get(self, url):
        self.get_requests.append(url)
        return self.get_responses.pop(0)

    async def post(self, url, json=None, files=None):
        if files is not None:
            self.uploads.append((url, files))
            return self.responses.pop(0)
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


def test_apps_list_includes_executor_path_discovery(monkeypatch):
    client = FakeHttpClient([])
    client.get_responses.append(FakeResponse(200, {
        "apps": [
            {"name": "Блокнот", "source": "apps.json"},
            {"name": "python", "source": "PATH"},
        ],
    }))
    monkeypatch.setattr(service.app.state, "http_client", client, raising=False)

    result = asyncio.run(service.list_apps())

    assert result["apps"][1]["source"] == "PATH"
    assert client.get_requests[0].endswith("/applications")


def test_document_points_are_forwarded_from_files_service(monkeypatch):
    points = {
        "workspace": "C:/workspace",
        "total": 1,
        "used_count": 1,
        "points": [{"id": "doc-id", "x": 0.4, "y": 0.8, "used": True}],
    }
    client = FakeHttpClient([])
    client.get_responses.append(FakeResponse(200, points))
    monkeypatch.setattr(service.app.state, "http_client", client, raising=False)

    result = asyncio.run(service.document_points())

    assert result == points
    assert client.get_requests[0].endswith("/workspace/points")


def test_mp3_upload_is_forwarded_to_logs_cache_transcription(monkeypatch):
    client = FakeHttpClient([
        FakeResponse(200, {"text": "Распознанная фраза", "cached": False}),
    ])
    monkeypatch.setattr(service.app.state, "http_client", client, raising=False)
    monkeypatch.setattr(service, "LOGS_CACHE_URL", "http://cache")
    audio_file = UploadFile(filename="question.mp3", file=io.BytesIO(b"fake mp3 bytes"))

    result = asyncio.run(service.transcribe_audio(audio_file))

    assert result["text"] == "Распознанная фраза"
    url, files = client.uploads[0]
    assert url == "http://cache/transcribe"
    assert files["file"][0] == "question.mp3"
    assert files["file"][1] == b"fake mp3 bytes"


def test_audio_chat_returns_downloadable_mp3_url(monkeypatch, tmp_path):
    client = FakeHttpClient([
        FakeResponse(200, {"result": {"content": "Ответ голосом."}}),
    ])
    monkeypatch.setattr(service.app.state, "http_client", client, raising=False)
    audio_file = tmp_path / "reply.mp3"
    audio_file.write_bytes(b"mock mp3")

    async def fake_synthesize(text):
        assert text == "Ответ голосом."
        return audio_file

    monkeypatch.setattr(service, "_synthesize_speech", fake_synthesize)
    request = service.ChatRequest(
        messages=[service.ChatMessage(role="user", content="Привет")],
        audio_response=True,
    )

    result = asyncio.run(service.chat(request))

    assert result["reply"] == "Ответ голосом."
    assert result["audio_url"].endswith("/api/audio/reply.mp3")
