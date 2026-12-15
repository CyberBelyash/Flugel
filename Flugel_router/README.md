# Router

Router на порту 8004 принимает унифицированные запросы окружений и выполняет цикл вызовов инструментов для чата. Он передаёт сообщения через Logs/Cache в LLM, исполняет выбранные инструменты через Files/Internet и Executor и возвращает ответ с историей вызовов.

## Запуск

Из корня проекта в окружении `flugel`

```powershell
conda activate flugel
python -m uvicorn Flugel_router.service:app --host 127.0.0.1 --port 8004
```

Обычный запуск выполняет `start.bat`. Проверка — `GET http://127.0.0.1:8004/health`, документация — `/docs`.

## Модули

| Файл | Назначение |
| --- | --- |
| `service.py` | FastAPI, маршруты окружений, проверка входа, цикл tool-calling и публикация отметок использования файлов. |
| `tools.py` | Локальные инструменты LangChain для Ollama, их схемы и HTTP-вызовы сервисов. Нормализует префикс `/workspace` у файловых путей. |
| `tests/` | Проверки маршрутизации, схем инструментов, документов и обработки ошибок. |

Контракты и валидаторы находятся в [общем пакете](../Flugel_abstract_classes_interfases_handlers/README.md). Для LLM используется список сообщений или пара `system_prompt` и `user_prompt`. По умолчанию Router добавляет системную инструкцию. При запросах актуальных сведений он может предварительно выполнить веб-поиск.

## HTTP API

`POST /route` принимает `source`, `action`, `payload` и необязательный `context`. Пример

```json
{
  "source": "llm",
  "action": "chat",
  "payload": {
    "messages": [{"role": "user", "content": "Создай report.pdf с таблицей"}],
    "is_local_model": true,
    "model": "llama3.1:8b",
    "ollama_base_url": "http://localhost:11434"
  }
}
```

Поддерживаются пары `llm/chat`, `logs_cache/chat`, `files_internet/file`, `files_internet/web_search` и `files_internet/memory`. В ответе чата находятся `result.content` и `result.tool_outputs`. Для остальных направлений ответ содержит результат целевого сервиса.

## Инструменты

| Группа | Инструменты |
| --- | --- |
| Файлы | `file_crud`, `file_search`. Для локальной модели также `write_file`, `append_file` и `create_directory`. |
| Веб | `web_search`, `web_fetch` |
| Память | `memory` |
| Документы | `document_crud`, `document_formula`, `document_table`, `schedule_report` |
| Windows | `list_applications`, `launch_application`, `list_windows`, `activate_window`, `type_text` |

Для OpenRouter схемы загружаются из HTTP API инструментальных сервисов. Для Ollama схемы и функции берутся из `LOCAL_TOOLS`. LLM получает JSON-схемы, а Router выполняет выбранную функцию по её имени. Обе ветки исполняют операции документов в Files/Internet. Router ограничивает цикл числом `MAX_TOOL_ROUNDS` и сообщает об ошибке последней неуспешной операции изменения.

Удаление документа запрашивает токен в Files/Internet. Подтверждение через чат требует следующего явного ответа пользователя. Desktop сохраняет сведения об ожидающем подтверждении в контексте модели. Токен действует ограниченное время и связан с конкретным путём.

## Настройка

| Переменная | Значение по умолчанию |
| --- | --- |
| `FLUGEL_LOGS_CACHE_URL` | `http://127.0.0.1:8002` |
| `FLUGEL_FILES_INTERNET_URL` | `http://127.0.0.1:8003` |
| `FLUGEL_EXECUTOR_URL` | `http://127.0.0.1:8005` |
| `FLUGEL_LLM_MODEL` | Идентификатор модели OpenRouter по умолчанию |

Межсервисный HTTP использует `trust_env=False`. Для доступа к OpenRouter настройте ключ в [LLM](../Flugel_llm/README.md). Для локальной модели укажите доступный сервер Ollama.

## Проверки

```powershell
python -m pytest Flugel_router/tests
```

Тесты подставляют ответы модели и HTTP-сервисов. Тесты документов также создают реальные PDF и DOCX во временном каталоге, проверяют формулы, таблицы и подтверждение удаления.
