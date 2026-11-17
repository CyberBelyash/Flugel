import requests
import json
import dotenv
import os
import hashlib
from process_runner import isolated_process
from core.cache import TTLCache
from core.logger import get_logger

dotenv.load_dotenv()
log = get_logger("llm")

# Инициализируем кэш прямо в файле (или передавай его извне)
llm_cache = TTLCache(name="llm", persist_path="data/llm_cache.json")

@isolated_process
def llm_message(system_prompt, user_prompt):
    # 1. Проверяем кэш
    prompt_hash = hashlib.md5((system_prompt + user_prompt).encode()).hexdigest()
    cached = llm_cache.get(prompt_hash)
    if cached:
        log.info("Ответ взят из кэша!")
        return cached

    log.info("Запрос к OpenRouter...")
    response = requests.post(
        url="https://openrouter.ai/api/v1/chat/completions",
        headers={"Authorization": f"Bearer {os.getenv('OPENROUTER_API_KEY')}"},
        json={
            "model": "nvidia/nemotron-3-ultra-550b-a55b:free",
            "messages": [{"role": "user", "content": system_prompt + "\n\n" + user_prompt}],
        }
    )

    res_data = response.json()
    try:
        content = res_data['choices'][0]['message']['content']
    except (KeyError, IndexError):
        content = f"Ошибка API: {res_data}"

    # 2. Сохраняем в кэш
    llm_cache.set(prompt_hash, content)
    return content