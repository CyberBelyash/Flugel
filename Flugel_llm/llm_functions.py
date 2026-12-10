import requests
import json
import dotenv
import os
import uuid
from typing import Any

from process_runner import isolated_process

dotenv.load_dotenv()

DEFAULT_MODEL = os.getenv("FLUGEL_LLM_MODEL", "nvidia/nemotron-3-ultra-550b-a55b:free")
DEFAULT_OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")


def _ollama_chat(
    system_prompt: str,
    user_prompt: str,
    model: str,
    base_url: str,
) -> tuple[str, None]:
    from ollama import Client

    response = Client(host=base_url).chat(
        model=model,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    )
    content = response.message.content
    if not isinstance(content, str):
        raise TypeError("Ollama returned non-text chat content")
    return content, None


def _ollama_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    tool_names: dict[str, str] = {}
    converted: list[dict[str, Any]] = []
    for message in messages:
        role = message.get("role")
        content = message.get("content") or ""
        if role in {"system", "user"}:
            converted.append({"role": role, "content": content})
        elif role == "assistant":
            tool_calls = []
            for tool_call in message.get("tool_calls") or []:
                function = tool_call.get("function", {})
                arguments = function.get("arguments", {})
                if isinstance(arguments, str):
                    arguments = json.loads(arguments)
                if not isinstance(arguments, dict):
                    raise ValueError("Tool call arguments must be a JSON object")
                name = function.get("name")
                if not isinstance(name, str) or not name:
                    raise ValueError("Tool call is missing a function name")
                call_id = tool_call.get("id")
                if isinstance(call_id, str) and call_id:
                    tool_names[call_id] = name
                tool_calls.append({
                    "function": {
                        "name": name,
                        "arguments": arguments,
                    },
                })
            converted_message: dict[str, Any] = {
                "role": "assistant",
                "content": content,
            }
            if tool_calls:
                converted_message["tool_calls"] = tool_calls
            converted.append(converted_message)
        elif role == "tool":
            converted_message = {"role": "tool", "content": content}
            tool_name = tool_names.get(message.get("tool_call_id", ""))
            if tool_name:
                converted_message["tool_name"] = tool_name
            converted.append(converted_message)
        else:
            raise ValueError(f"Unsupported Ollama conversation role: {role!r}")
    return converted


def _ollama_completion(
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]],
    model: str,
    base_url: str,
) -> dict[str, Any]:
    from ollama import Client

    from Flugel_router.tools import LOCAL_TOOLS

    function_names = []
    for item in tools:
        function = item.get("function") if isinstance(item, dict) else None
        name = function.get("name") if isinstance(function, dict) else None
        if not isinstance(name, str) or not name:
            raise ValueError("Ollama tool schema is missing a function name")
        function_names.append(name)
    client_tools = []
    for name in function_names:
        local_tool = LOCAL_TOOLS.get(name)
        if local_tool is None or local_tool.coroutine is None:
            raise ValueError(f"No local Python function is registered for tool {name!r}")
        client_tools.append(local_tool.coroutine)

    response = Client(host=base_url).chat(
        model=model,
        messages=_ollama_messages(messages),
        tools=client_tools,
    )
    response_message = response.message
    tool_calls = [
        {
            "id": str(uuid.uuid4()),
            "type": "function",
            "function": {
                "name": tool_call.function.name,
                "arguments": json.dumps(
                    dict(tool_call.function.arguments),
                    ensure_ascii=False,
                ),
            },
        }
        for tool_call in response_message.tool_calls or []
    ]
    if not isinstance(response_message.content, str):
        raise TypeError("Ollama returned non-text completion content")
    result: dict[str, Any] = {
        "role": "assistant",
        "content": response_message.content,
    }
    if tool_calls:
        result["tool_calls"] = tool_calls
    return result

@isolated_process
def llm_message(
    system_prompt,
    user_prompt,
    model=DEFAULT_MODEL,
    is_local_model=False,
    ollama_base_url=DEFAULT_OLLAMA_BASE_URL,
):
    if is_local_model:
        return _ollama_chat(system_prompt, user_prompt, model, ollama_base_url)

    # First API call with reasoning
    response = requests.post(
    url="https://openrouter.ai/api/v1/chat/completions",
    headers={
        "Authorization": f"Bearer {os.getenv('OPENROUTER_API_KEY')}",
        "Content-Type": "application/json",
    },
    data=json.dumps({
        "model": model,
        "messages": [
            {
            "role": "user",
            "content": system_prompt + "\n\n" + user_prompt
            }
        ],
        "reasoning": {"enabled": True}
    })
    )

    # Extract the assistant message with reasoning_details
    response = response.json()
    try:
        response = response['choices'][0]['message']
    except (KeyError, IndexError):
        response = {"content": f"{response}", "reasoning_details": None}

    return response['content'], response.get('reasoning_details', None)


@isolated_process
def llm_completion(
    messages,
    tools,
    model=DEFAULT_MODEL,
    is_local_model=False,
    ollama_base_url=DEFAULT_OLLAMA_BASE_URL,
):
    if is_local_model:
        return _ollama_completion(messages, tools, model, ollama_base_url)

    response = requests.post(
        url="https://openrouter.ai/api/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {os.getenv('OPENROUTER_API_KEY')}",
            "Content-Type": "application/json",
        },
        json={
            "model": model,
            "messages": messages,
            "tools": tools,
            "tool_choice": "auto",
            "reasoning": {"enabled": True},
        },
        timeout=(10, 120),
    )
    response.raise_for_status()
    data = response.json()
    message = data["choices"][0]["message"]
    if not isinstance(message, dict):
        raise ValueError("OpenRouter returned an invalid assistant message")
    return message


@isolated_process
def llm_transcribe(audio_base64, audio_format="mp3"):
    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        raise RuntimeError("OPENROUTER_API_KEY is not configured")

    response = requests.post(
        url="https://openrouter.ai/api/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json={
            "model": os.getenv("FLUGEL_STT_MODEL", "google/gemma-3n-e2b-it:free"),
            "messages": [{
                "role": "user",
                "content": [
                    {
                        "type": "input_audio",
                        "input_audio": {
                            "data": audio_base64,
                            "format": audio_format,
                        },
                    },
                    {
                        "type": "text",
                        "text": "Точно транскрибируй речь из аудио. Сохрани язык оригинала. "
                        "Верни только распознанный текст, без пояснений и оформления.",
                    },
                ],
            }],
        },
        timeout=(10, 180),
    )
    response.raise_for_status()
    message = response.json()["choices"][0]["message"]
    transcript = message.get("content") if isinstance(message, dict) else None
    if not isinstance(transcript, str) or not transcript.strip():
        raise ValueError("Google Gemma returned an empty transcription")
    return transcript.strip()