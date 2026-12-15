import service
import llm_functions
from types import SimpleNamespace
import uuid

from Flugel_router.tools import local_tool_schemas


class FakeManager:
    def get_result(self, task_id, timeout):
        assert task_id == "task"
        assert timeout == 150
        return {"role": "assistant", "content": "answer"}

    def cleanup(self):
        pass


def test_completion_uses_requested_openrouter_model(monkeypatch):
    calls = []
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setattr(
        service,
        "llm_completion",
        lambda messages, tools, model, is_local_model, ollama_base_url: (
            calls.append((model, is_local_model, ollama_base_url))
            or FakeManager(),
            "task",
        ),
    )
    request = service.CompletionRequest(
        messages=[{"role": "user", "content": "question"}],
        tools=[{"type": "function"}],
        model="openai/gpt-4o-mini",
    )

    result = service.completion(request)

    assert result == {"message": {"role": "assistant", "content": "answer"}}
    assert calls == [("openai/gpt-4o-mini", False, "http://localhost:11434")]


def test_local_completion_does_not_require_openrouter_key(monkeypatch):
    calls = []
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setattr(
        service,
        "llm_completion",
        lambda messages, tools, model, is_local_model, ollama_base_url: (
            calls.append((model, is_local_model, ollama_base_url))
            or FakeManager(),
            "task",
        ),
    )
    request = service.CompletionRequest(
        messages=[{"role": "user", "content": "question"}],
        tools=[{"type": "function"}],
        model="llama3.1:8b",
        is_local_model=True,
        ollama_base_url="http://127.0.0.1:11434",
    )

    result = service.completion(request)

    assert result == {"message": {"role": "assistant", "content": "answer"}}
    assert calls == [("llama3.1:8b", True, "http://127.0.0.1:11434")]


def test_ollama_completion_passes_schemas_and_converts_tool_calls(monkeypatch):
    observed = {}

    class FakeOllamaClient:
        def __init__(self, host):
            observed["host"] = host

        def chat(self, model, messages, tools):
            observed["model"] = model
            observed["messages"] = messages
            observed["tools"] = tools
            return SimpleNamespace(message=SimpleNamespace(
                content="",
                tool_calls=[SimpleNamespace(function=SimpleNamespace(
                    name="file_search",
                    arguments={"query": "notes"},
                ))],
            ))

    monkeypatch.setattr("ollama.Client", FakeOllamaClient)
    tools = [{
        "type": "function",
        "function": {
            "name": "file_search",
            "description": "Search files",
            "parameters": {"type": "object", "properties": {"query": {"type": "string"}}},
        },
    }]
    messages = [
        {"role": "system", "content": "system"},
        {"role": "user", "content": "search notes"},
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [{
                "id": "old-call",
                "function": {"name": "file_search", "arguments": "{\"query\":\"old\"}"},
            }],
        },
        {"role": "tool", "tool_call_id": "old-call", "content": "old results"},
    ]

    result = llm_functions._ollama_completion(
        messages,
        tools,
        "llama3.1:8b",
        "http://127.0.0.1:11434",
    )

    assert observed["model"] == "llama3.1:8b"
    assert observed["host"] == "http://127.0.0.1:11434"
    assert observed["tools"] == tools
    assert observed["messages"] == [
        {"role": "system", "content": "system"},
        {"role": "user", "content": "search notes"},
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [{
                "function": {
                    "name": "file_search",
                    "arguments": {"query": "old"},
                },
            }],
        },
        {"role": "tool", "content": "old results", "tool_name": "file_search"},
    ]
    assert result["role"] == "assistant"
    assert result["content"] == ""
    assert len(result["tool_calls"]) == 1
    call = result["tool_calls"][0]
    uuid.UUID(call["id"])
    assert call["type"] == "function"
    assert call["function"] == {
        "name": "file_search",
        "arguments": "{\"query\": \"notes\"}",
    }


def test_ollama_receives_document_tool_names_and_parameters(monkeypatch):
    observed = {}

    class FakeOllamaClient:
        def __init__(self, host):
            pass

        def chat(self, model, messages, tools):
            observed["tools"] = tools
            return SimpleNamespace(message=SimpleNamespace(content="ok", tool_calls=[]))

    monkeypatch.setattr("ollama.Client", FakeOllamaClient)
    schemas = local_tool_schemas()
    llm_functions._ollama_completion(
        [{"role": "user", "content": "Создай PDF"}], schemas, "test-model", "http://localhost:11434"
    )
    document = next(tool["function"] for tool in observed["tools"]
                    if tool["function"]["name"] == "document_crud")
    assert {"operation", "path", "markdown"} <= set(document["parameters"]["properties"])


def test_ollama_chat_uses_client_with_messages(monkeypatch):
    observed = {}

    class FakeOllamaClient:
        def __init__(self, host):
            observed["host"] = host

        def chat(self, model, messages):
            observed["model"] = model
            observed["messages"] = messages
            return SimpleNamespace(
                message=SimpleNamespace(content="answer"),
            )

    monkeypatch.setattr("ollama.Client", FakeOllamaClient)

    result = llm_functions._ollama_chat(
        "system prompt",
        "user prompt",
        "llama3.1:8b",
        "http://127.0.0.1:11434",
    )

    assert result == ("answer", None)
    assert observed == {
        "host": "http://127.0.0.1:11434",
        "model": "llama3.1:8b",
        "messages": [
            {"role": "system", "content": "system prompt"},
            {"role": "user", "content": "user prompt"},
        ],
    }
