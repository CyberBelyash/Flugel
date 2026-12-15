# Desktop API

FastAPI-сервис на порту 8100 связывает Qt-интерфейс с Router, Executor, Files/Internet, STT и TTS. Название каталога сохранено для совместимости. Основной пользовательский интерфейс находится в [voice_assist](../voice_assist/README.md).

## Запуск

Из корня проекта в окружении `flugel`

```powershell
conda activate flugel
python -m uvicorn Flugel_python_webui.service:app --host 127.0.0.1 --port 8100
```

Обычный запуск выполняет `start.bat`. OpenAPI доступен на `http://127.0.0.1:8100/docs`.

## Модули

- `service.py` содержит модели запросов, маршруты и HTTP-клиент для внутренних сервисов. Клиент использует `trust_env=False`.
- `data/voice_responses/` хранит WAV-файлы озвученных ответов. При синтезе сервис очищает файлы старше 24 часов.
- `tests/` содержит проверки API и взаимодействия с подставленными сервисами.

## HTTP API

| Метод | Путь | Назначение |
| --- | --- | --- |
| GET | `/api/health` | Доступность зависимых сервисов |
| POST | `/api/chat` | Чат с историей, моделью и флагом Ollama, при необходимости с озвучиванием |
| POST | `/api/transcribe` | Multipart WAV или MP3 до 15 МБ через локальный STT |
| GET | `/api/audio/{filename}` | Получение сохранённого WAV ответа |
| GET | `/api/apps` | Список приложений Executor |
| POST | `/api/execute` | Запуск приложения |
| GET | `/api/documents/points` | Файлы и точки векторного индекса |
| GET | `/api/logs` | Последние записи журнала, параметр `limit` |
| GET | `/api/startup/logs` | Журналы запуска отдельных сервисов |
| POST | `/api/settings/models` | Настройка URL моделей STT и TTS |
| POST | `/api/chats/archive` | Архивирование беседы через Logs/Cache |

Пример запроса к запущенному сервису

```powershell
Invoke-RestMethod http://127.0.0.1:8100/api/health
```

## Конфигурация

| Переменная | Сервис по умолчанию |
| --- | --- |
| `FLUGEL_ROUTER_URL` | `http://127.0.0.1:8004` |
| `FLUGEL_EXECUTOR_URL` | `http://127.0.0.1:8005` |
| `FLUGEL_LOGS_CACHE_URL` | `http://127.0.0.1:8002` |
| `FLUGEL_LLM_URL` | `http://127.0.0.1:8006`, проверка состояния LLM |
| `FLUGEL_FILES_INTERNET_URL` | `http://127.0.0.1:8003` |
| `FLUGEL_STT_URL` | `http://127.0.0.1:8101` |
| `FLUGEL_TTS_URL` | `http://127.0.0.1:8102` |

При ошибках проверьте `/api/health` и журналы в `Flugel_logs_cache/logs/`. Точный формат полей запросов доступен в OpenAPI.

## Проверки

```powershell
$env:PYTHONPATH = (Resolve-Path .).Path
Set-Location Flugel_python_webui
python -m pytest tests
```
