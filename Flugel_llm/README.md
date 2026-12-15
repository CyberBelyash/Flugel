# LLM

FastAPI-сервис на порту 8006 обращается к OpenRouter или Ollama. Он предоставляет обычный чат, ответы с вызовами инструментов и отдельный старый маршрут транскрибации через OpenRouter. Основной голосовой интерфейс использует локальный [STT](../voice_assist/README.md).

## Запуск

Из корня проекта в окружении `flugel`

```powershell
conda activate flugel
$env:PYTHONPATH = (Resolve-Path .).Path
Set-Location Flugel_llm
python -m uvicorn service:app --host 127.0.0.1 --port 8006
```

Корень в `PYTHONPATH` нужен для импорта инструментов Router при работе с Ollama. При запуске через `start.bat` он добавляется автоматически. OpenAPI доступен на `http://127.0.0.1:8006/docs`.

## Файлы

| Файл | Назначение |
| --- | --- |
| `service.py` | Проверяет запросы, запускает задачи и преобразует ошибки и тайм-ауты в HTTP-ответы. |
| `llm_functions.py` | Реализует вызовы OpenRouter и Ollama. Передаёт JSON-схемы инструментов и преобразует сообщения и tool calls в формат Ollama. |
| `process_runner.py` | Изолирует вызовы в процессах, предоставляет ожидание результата и очистку. |
| `main.py`, `example.py` | Демонстрационные точки входа прежних сценариев. Для работы приложения используется HTTP-сервис. |
| `tests/` | Проверки формирования запросов и обработки ответов. |

## Конфигурация

- `OPENROUTER_API_KEY` — ключ OpenRouter. `llm_functions.py` загружает локальный `.env` через python-dotenv. Не публикуйте ключ.
- `FLUGEL_LLM_MODEL` — модель по умолчанию для OpenRouter.
- `OLLAMA_BASE_URL` — адрес Ollama по умолчанию, обычно `http://localhost:11434`.
- `FLUGEL_STT_MODEL` — модель OpenRouter для отдельного маршрута `/transcribe`.

Для выбора локальной модели передайте `is_local_model=true`, имя установленной модели и `ollama_base_url`. Ключ OpenRouter для этой ветки не нужен. Поддержка вызовов инструментов зависит от выбранной модели.

## HTTP API

| Метод | Путь | Вход и результат |
| --- | --- | --- |
| GET | `/health` | Состояние сервиса |
| POST | `/chat` | `system_prompt`, `user_prompt`, параметры модели. Возвращает `content`. |
| POST | `/completion` | `messages`, `tools`, параметры модели. Возвращает `message` с возможными tool calls. |
| POST | `/transcribe` | Multipart MP3 до 15 МБ. Использует OpenRouter и возвращает `text` и `model`. |

Можно передать `timeout_seconds`. Сервис завершает ожидание задачи и освобождает ресурсы менеджера в блоке очистки. В обычном чате модели и инструменты координирует [Router](../Flugel_router/README.md).

## Проверки

```powershell
$env:PYTHONPATH = (Resolve-Path .).Path
Set-Location Flugel_llm
python -m pytest tests
```

Для реального запроса к OpenRouter или Ollama нужны доступный сервер и соответствующая конфигурация. Unit-тесты проверяют обработку данных без внешнего запроса.
