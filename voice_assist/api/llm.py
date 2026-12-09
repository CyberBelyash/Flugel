# api/llm.py
import hashlib
import json
import logging
import os
import dotenv
import requests

from process_runner import isolated_process
from core.cache import TTLCache
from dataclasses import dataclass
from typing import Any

dotenv.load_dotenv()
log = logging.getLogger("llm")


llm_cache = TTLCache(name="llm", persist_path="data/llm_cache.json")

DEFAULT_MODEL = "nvidia/nemotron-3-ultra-550b-a55b:free"


@dataclass
class LLMResponse:
    content: str
    reasoning: str | None = None
    model: str | None = None
    usage: dict[str, Any] = None


def _cache_key(system_prompt: str, user_prompt: str, model: str,
               enable_reasoning: bool) -> str:
    payload = json.dumps(
        {
            "system": system_prompt,
            "user": user_prompt,
            "model": model,
            "reasoning": enable_reasoning,
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@isolated_process
def _llm_message_raw(
    system_prompt: str,
    user_prompt: str,
    model: str,
    enable_reasoning: bool,
    timeout: float,
) -> LLMResponse:
    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        raise RuntimeError("OPENROUTER_API_KEY not set")

    payload: dict = {
        "model": model,
        "messages": [
            {"role": "user", "content": f"{system_prompt}\n\n{user_prompt}"}
        ],
    }
    if enable_reasoning:
        payload["reasoning"] = {"enabled": True}

    response = requests.post(
        url="https://openrouter.ai/api/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        data=json.dumps(payload),
        timeout=timeout,
    )
    response.raise_for_status()
    data = response.json()

    try:
        msg = data["choices"][0]["message"]
    except (KeyError, IndexError, TypeError):
        raise RuntimeError(f"Unexpected OpenRouter response: {data!r}")

    return LLMResponse(
        content=msg.get("content") or "",
        reasoning=msg.get("reasoning_details"),
        model=data.get("model", model),
        usage=data.get("usage", {}),
    )


def llm_message(
    system_prompt: str,
    user_prompt: str,
    model: str = DEFAULT_MODEL,
    enable_reasoning: bool = True,
    timeout: float = 60.0,
    use_cache: bool = True,
) -> LLMResponse:

    key = _cache_key(system_prompt, user_prompt, model, enable_reasoning)

    if use_cache:
        cached = llm_cache.get(key)
        if cached is not None:
            log.info("cache hit %s", key[:8])
            if isinstance(cached, dict):
                return LLMResponse(**cached)
            return cached

    log.info("cache miss %s → spawn worker", key[:8])
    manager, task_id = _llm_message_raw(
        system_prompt, user_prompt, model, enable_reasoning, timeout
    )
    try:
        result: LLMResponse = manager.get_result(task_id, timeout=timeout + 10)
    finally:
        manager.forget(task_id)

    if use_cache:
        llm_cache.set(key, result.__dict__)

    return result