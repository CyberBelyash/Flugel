
```
# LLM-сервис

`Flugel_llm` — единственный модуль, который содержит логику обращения к OpenRouter. Он предоставляет HTTP API для обычного чата и OpenAI-совместимых tool calls, а тяжёлые запросы выполняет через `process_runner.py` в отдельных процессах.

## Настройка

Сервис ожидает `OPENROUTER_API_KEY`. Установите переменную в PowerShell до запуска `start.bat`:

```powershell
$env:OPENROUTER_API_KEY = "ваш-ключ"
```

Либо задайте её в локальном `.env`, не добавляя файл в Git. Зависимости устанавливаются из корня: `python -m pip install -r requirements.txt`.

## Запуск

Общий запуск: `start.bat`. Для самостоятельного запуска из этого каталога:

```powershell
python -m uvicorn service:app --host 127.0.0.1 --port 8006
```

Используйте Anaconda-окружение `flugel`. Swagger UI доступен по `http://127.0.0.1:8006/docs`.

## HTTP API

| Метод и путь | Назначение |
| --- | --- |
| `GET /health` | Проверить доступность LLM-сервиса |
| `POST /chat` | Обычный запрос с `system_prompt` и `user_prompt` |
| `POST /completion` | Completion с историей `messages` и схемами `tools` |

Пример запроса к `/chat`:

```json
{
  "system_prompt": "Отвечай кратко.",
  "user_prompt": "Что такое Flugel?",
  "timeout_seconds": 120
}
```

Completion возвращает поле `message` в формате OpenRouter; если модель решила вызвать инструмент, в нём присутствует `tool_calls`. Реальное исполнение инструментов выполняет Router, не LLM-сервис.

Для `/chat` и `/completion` можно передать `model`, `is_local_model` и `ollama_base_url`. При `is_local_model: false` (по умолчанию) работает OpenRouter и выбирается идентификатор модели из `model`/`FLUGEL_LLM_MODEL`. При `is_local_model: true` запрос выполняется через `ChatOllama`; `model` принимает тег установленной модели, например `llama3.1:8b`, а `ollama_base_url` по умолчанию равен `http://localhost:11434`. В локальном режиме `OPENROUTER_API_KEY` не требуется.

## Прямой вызов Python

`llm_functions.llm_message(system_prompt, user_prompt)` и `llm_functions.llm_completion(messages, tools)` декорированы `@isolated_process`. Вызов возвращает `(manager, task_id)`, результат читается через `manager.get_result(task_id, timeout=...)`; после получения результатов вызывайте `manager.cleanup()`.

Для готового примера используйте `python example.py`. `main.py` показывает несколько параллельных тем и создаёт реальные запросы к OpenRouter, поэтому для него также нужен ключ и доступ к сети.

## Зависимости и обработка ошибок

Клиент использует `requests`, `python-dotenv` и `Flugel_llm/process_runner.py`. Ошибки OpenRouter и таймауты передаются в API-ответ; ключ не возвращается клиентам. Не включайте HTTP-логи заголовков авторизации и не публикуйте сервис без сетевой защиты.