import requests
import json
import dotenv
import os
from process_runner import isolated_process

dotenv.load_dotenv()


@isolated_process
def llm_message(system_prompt, user_prompt):

    # First API call with reasoning
    response = requests.post(
    url="https://openrouter.ai/api/v1/chat/completions",
    headers={
        "Authorization": f"Bearer {os.getenv('OPENROUTER_API_KEY')}",
        "Content-Type": "application/json",
    },
    data=json.dumps({
        "model": "nvidia/nemotron-3-ultra-550b-a55b:free",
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
def llm_completion(messages, tools):
    response = requests.post(
        url="https://openrouter.ai/api/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {os.getenv('OPENROUTER_API_KEY')}",
            "Content-Type": "application/json",
        },
        json={
            "model": "nvidia/nemotron-3-ultra-550b-a55b:free",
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