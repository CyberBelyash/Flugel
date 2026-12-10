import asyncio
import io

import service
from starlette.datastructures import UploadFile


class MemoryCache:
    def __init__(self, values=None):
        self.values = values or {}
        self.saved = False
        self.last_set = None

    def get(self, key, default=None):
        return self.values.get(key, default)

    def set(self, key, value, ttl=None):
        self.values[key] = value
        self.last_set = (key, value, ttl)

    def save(self):
        self.saved = True


def test_completion_uses_cached_result_without_calling_llm(monkeypatch):
    messages = [
        {"role": "system", "content": "system"},
        {"role": "user", "content": "question"},
    ]
    tools = [{"type": "function", "function": {"name": "web_search"}}]
    cache_key = service._completion_cache_key(messages, tools)
    cached_message = {"role": "assistant", "content": "cached answer"}
    cache = MemoryCache({cache_key: cached_message})
    monkeypatch.setattr(service.app.state, "llm_cache", cache, raising=False)

    class NoCallClient:
        async def post(self, *args, **kwargs):
            raise AssertionError("cache hit must not call Flugel_llm")

    monkeypatch.setattr(service.app.state, "http_client", NoCallClient(), raising=False)
    request = service.CompletionRequest(messages=messages, tools=tools)

    result = asyncio.run(service.completion(request))

    assert result == {"message": cached_message, "cached": True}


def test_completion_miss_calls_llm_api_and_caches_response(monkeypatch):
    cache = MemoryCache()
    monkeypatch.setattr(service.app.state, "llm_cache", cache, raising=False)
    monkeypatch.setattr(service, "LLM_URL", "http://llm-api")
    llm_message = {"role": "assistant", "content": "generated answer"}

    class FakeResponse:
        status_code = 200

        def json(self):
            return {"message": llm_message}

    class FakeClient:
        async def post(self, url, json, timeout):
            assert url == "http://llm-api/completion"
            assert json["messages"][-1]["content"] == "question"
            assert json["model"] == "openai/gpt-4o-mini"
            assert json["is_local_model"] is False
            assert json["ollama_base_url"] == "http://localhost:11434"
            return FakeResponse()

    monkeypatch.setattr(service.app.state, "http_client", FakeClient(), raising=False)
    messages = [{"role": "user", "content": "question"}]
    tools = [{"type": "function", "function": {"name": "web_search"}}]

    request = service.CompletionRequest(
        messages=messages,
        tools=tools,
        model="openai/gpt-4o-mini",
    )
    result = asyncio.run(service.completion(request))

    assert result == {"message": llm_message, "cached": False}
    cache_key, cached_value, _ = cache.last_set
    assert cache_key == service._completion_cache_key(messages, tools, "openai/gpt-4o-mini")
    assert cached_value == llm_message
    assert cache.saved


def test_completion_cache_key_is_model_specific():
    messages = [{"role": "user", "content": "question"}]
    tools = [{"type": "function"}]

    assert service._completion_cache_key(messages, tools, "model-a") != (
        service._completion_cache_key(messages, tools, "model-b")
    )


def test_completion_cache_key_is_backend_specific():
    messages = [{"role": "user", "content": "question"}]
    tools = [{"type": "function"}]

    assert service._completion_cache_key(messages, tools) != (
        service._completion_cache_key(
            messages,
            tools,
            is_local_model=True,
        )
    )


def test_archive_saves_full_conversation_without_expiration(monkeypatch):
    cache = MemoryCache()
    monkeypatch.setattr(service.app.state, "llm_cache", cache, raising=False)
    request = service.ArchiveRequest(
        session_id="chat-123",
        title="Planning",
        messages=[
            service.ArchiveMessage(role="user", content="Make a plan"),
            service.ArchiveMessage(
                role="assistant",
                content="Here is a plan",
                tool_outputs=[{
                    "function": "file_search",
                    "arguments": {"query": "plan"},
                    "output": {"success": True},
                }],
            ),
        ],
    )

    result = service.archive_conversation(request)

    cache_key, archive, ttl = cache.last_set
    assert result["archived"] is True
    assert ttl == 0
    assert cache.saved is True
    assert cache_key == "conversation:chat-123"
    assert archive["transcript"] == "user: Make a plan\n\nassistant: Here is a plan"
    assert archive["messages"][1]["tool_outputs"] == [{
        "function": "file_search",
        "arguments": {"query": "plan"},
        "output": {"success": True},
    }]


def test_transcription_cache_miss_calls_llm_api_and_saves_text(monkeypatch):
    cache = MemoryCache()
    monkeypatch.setattr(service.app.state, "llm_cache", cache, raising=False)
    monkeypatch.setattr(service, "LLM_URL", "http://llm-api")

    class FakeResponse:
        status_code = 200

        def json(self):
            return {"text": "recognised speech"}

    class FakeClient:
        async def post(self, url, files, timeout):
            assert url == "http://llm-api/transcribe"
            assert files["file"][1] == b"fake mp3 data"
            return FakeResponse()

    monkeypatch.setattr(service.app.state, "http_client", FakeClient(), raising=False)
    upload = UploadFile(filename="prompt.mp3", file=io.BytesIO(b"fake mp3 data"))

    result = asyncio.run(service.transcribe_audio(upload))

    assert result == {"text": "recognised speech", "cached": False}
    cache_key, cached_text, _ = cache.last_set
    assert cache_key.startswith("transcription:")
    assert cached_text == "recognised speech"
    assert cache.saved
