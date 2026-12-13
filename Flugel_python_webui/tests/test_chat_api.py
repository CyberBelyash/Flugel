import asyncio
import io
from types import SimpleNamespace

import pytest
from starlette.datastructures import UploadFile

from Flugel_python_webui import service


class FakeResponse:
    def __init__(self, status_code, payload=None, content=b""):
        self.status_code = status_code
        self._payload = payload
        self.content = content

    def json(self):
        if self._payload is None:
            raise ValueError("No JSON body")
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

    async def post(self, url, json=None, files=None, timeout=None):
        if files is not None:
            self.uploads.append((url, files))
            return self.responses.pop(0)
        self.requests.append((url, json))
        return self.responses.pop(0)


def test_chat_forwards_full_history_without_mode(monkeypatch):
    tool_outputs = [{
        "function": "file_search",
        "arguments": {"query": "notes"},
        "output": {"success": True, "data": {"results": []}},
    }]
    client = FakeHttpClient([
        FakeResponse(200, {"result": {
            "content": "Answer with context",
            "tool_outputs": tool_outputs,
        }}),
    ])
    monkeypatch.setattr(service.app.state, "http_client", client, raising=False)
    request = service.ChatRequest(messages=[
        service.ChatMessage(role="user", content="First question"),
        service.ChatMessage(role="assistant", content="First answer"),
        service.ChatMessage(role="user", content="Follow-up"),
    ],
        model="google/gemma-3n-e2b-it:free",
        is_local_model=True,
        ollama_base_url="http://127.0.0.1:11434",
    )

    result = asyncio.run(service.chat(request))

    assert result == {"reply": "Answer with context", "tool_outputs": tool_outputs}
    url, payload = client.requests[0]
    assert url.endswith("/route")
    assert payload["source"] == "llm"
    assert payload["payload"]["messages"][-2:] == [
        {"role": "assistant", "content": "First answer"},
        {"role": "user", "content": "Follow-up"},
    ]
    assert payload["payload"]["model"] == "google/gemma-3n-e2b-it:free"
    assert payload["payload"]["is_local_model"] is True
    assert payload["payload"]["ollama_base_url"] == "http://127.0.0.1:11434"


def test_log_endpoint_returns_only_requested_tail(monkeypatch, tmp_path):
    log_file = tmp_path / "jarvis.log"
    log_file.write_text("first\nsecond\nthird\n", encoding="utf-8")
    monkeypatch.setattr(service, "LOG_FILE", log_file)

    result = service.read_logs(limit=2)

    assert result == {
        "available": True,
        "lines": ["second", "third"],
        "message": "",
    }


def test_startup_logs_include_each_service(monkeypatch, tmp_path):
    (tmp_path / "executor.log").write_text("executor started\n", encoding="utf-8")
    monkeypatch.setattr(service, "SERVICE_LOG_DIR", tmp_path)

    result = service.read_startup_logs()

    assert [item["key"] for item in result["services"]] == [
        "llm",
        "logs_cache",
        "executor",
        "files_internet",
        "router",
        "desktop_api",
        "stt",
        "tts",
    ]
    executor = next(item for item in result["services"] if item["key"] == "executor")
    assert executor["available"] is True
    assert executor["lines"] == ["executor started"]


def test_model_settings_are_forwarded_to_speech_services(monkeypatch):
    client = FakeHttpClient([
        FakeResponse(200, {}),
        FakeResponse(200, {}),
    ])
    monkeypatch.setattr(service.app.state, "http_client", client, raising=False)
    monkeypatch.setattr(service, "STT_URL", "http://stt")
    monkeypatch.setattr(service, "TTS_URL", "http://tts")
    request = service.ModelSettingsRequest(
        stt_model_url="https://models.example/vosk.zip",
        tts_model_url="https://models.example/silero.pt",
    )

    result = asyncio.run(service.configure_models(request))

    assert result == {
        "stt_model_url": "https://models.example/vosk.zip",
        "tts_model_url": "https://models.example/silero.pt",
    }
    assert {
        url: payload for url, payload in client.requests
    } == {
        "http://stt/configure": {"model_url": "https://models.example/vosk.zip"},
        "http://tts/configure": {"model_url": "https://models.example/silero.pt"},
    }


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
            service.ChatArchiveMessage(role="user", content="Find a topic"),
            service.ChatArchiveMessage(role="assistant", content="Here is the result"),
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


def test_archived_tool_outputs_are_stored_but_not_added_to_transcript(monkeypatch):
    tool_outputs = [{
        "function": "file_search",
        "arguments": {"query": "notes"},
        "output": {"success": True, "data": {"results": []}},
    }]
    client = FakeHttpClient([
        FakeResponse(200, {"archived": True}),
        FakeResponse(200, {"success": True, "data": {"id": "vector-id"}}),
    ])
    monkeypatch.setattr(service.app.state, "http_client", client, raising=False)
    request = service.ChatArchiveRequest(
        session_id="chat-with-tools",
        title="Tool calls",
        messages=[
            service.ChatArchiveMessage(role="user", content="Find notes"),
            service.ChatArchiveMessage(
                role="assistant",
                content="No notes found",
                tool_outputs=tool_outputs,
            ),
        ],
    )

    asyncio.run(service.archive_chat(request))

    archive_payload = client.requests[0][1]
    assert archive_payload["messages"][1]["tool_outputs"] == tool_outputs
    assert client.requests[1][1]["text"] == (
        "user: Find notes\n\nassistant: No notes found"
    )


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
        "files": [{
            "name": "plan.md",
            "relative_path": "plan.md",
            "is_directory": False,
            "action": "read",
            "indexed": True,
        }],
    }
    client = FakeHttpClient([])
    client.get_responses.append(FakeResponse(200, points))
    monkeypatch.setattr(service.app.state, "http_client", client, raising=False)

    result = asyncio.run(service.document_points())

    assert result == points
    assert client.get_requests[0].endswith("/workspace/points")


def test_mp3_upload_is_forwarded_to_stt_service(monkeypatch):
    client = FakeHttpClient([
        FakeResponse(200, {"text": "Распознанная фраза", "cached": False}),
    ])
    monkeypatch.setattr(service.app.state, "http_client", client, raising=False)
    monkeypatch.setattr(service, "STT_URL", "http://stt")
    audio_file = UploadFile(filename="question.mp3", file=io.BytesIO(b"fake mp3 bytes"))

    result = asyncio.run(service.transcribe_audio(audio_file))

    assert result["text"] == "Распознанная фраза"
    url, files = client.uploads[0]
    assert url == "http://stt/transcribe"
    assert files["file"][0] == "question.mp3"
    assert files["file"][1] == b"fake mp3 bytes"


def test_audio_chat_returns_downloadable_wav_url(monkeypatch, tmp_path):
    client = FakeHttpClient([
        FakeResponse(200, {"result": {"content": "Ответ голосом."}}),
    ])
    monkeypatch.setattr(service.app.state, "http_client", client, raising=False)
    audio_file = tmp_path / "reply.wav"
    audio_file.write_bytes(b"mock wav")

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
    assert result["audio_url"].endswith("/api/audio/reply.wav")


def test_tts_synthesis_uses_separate_service(monkeypatch, tmp_path):
    client = FakeHttpClient([
        FakeResponse(200, content=b"wav audio"),
    ])
    monkeypatch.setattr(service.app.state, "http_client", client, raising=False)
    monkeypatch.setattr(service, "AUDIO_DIR", tmp_path)
    monkeypatch.setattr(service, "_cleanup_old_audio", lambda: None)

    audio_file = asyncio.run(service._synthesize_speech("Ответ голосом."))

    assert audio_file.suffix == ".wav"
    assert audio_file.read_bytes() == b"wav audio"
    url, payload = client.requests[0]
    assert url == "http://127.0.0.1:8102/synthesize"
    assert payload == {"text": "Ответ голосом."}
