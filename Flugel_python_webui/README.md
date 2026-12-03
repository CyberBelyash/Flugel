# Flugel Python WebUI

Локальный интерфейс Flugel: чат с контекстом, индикаторы состояния backend-служб, голосовой ввод/озвучивание и список разрешённых приложений. HTML, CSS и JavaScript находятся в `static/`, FastAPI-сервис отдаёт страницу и проксирует обращения к Router и Executor.

## Запуск

Рекомендуемый вариант — `start.bat` из корня репозитория. WebUI слушает `127.0.0.1:8100` и для внутренних запросов использует `trust_env=False`, чтобы системный proxy не перехватывал localhost.

Самостоятельный запуск из корня:

```powershell
python -m uvicorn Flugel_python_webui.service:app --host 127.0.0.1 --port 8100
```

Откройте `http://127.0.0.1:8100`; OpenAPI API — `/docs`.

## Возможности

- Один режим диалога: вся текущая история передаётся Router и модели.
- Активная история восстанавливается из `localStorage` браузера.
- «Новый чат» сначала архивирует предыдущие сообщения в persistent cache, затем пытается сохранить транскрипт в vector DB. Если vector DB недоступна, архив в кэше остаётся сохранён.
- Модель использует инструменты через Router; WebUI не обращается к OpenRouter напрямую.
- Состояние Router, Executor, LLM, Logs Cache и Files/Internet обновляется каждые 15 секунд.
- Можно запускать только приложения из корневого allowlist.
- Голосовые функции зависят от поддержки `SpeechRecognition` и `speechSynthesis` браузером и разрешения на микрофон.

## API

- `GET /api/health` — состояние всех backend-служб.
- `GET /api/apps` — включённые записи `apps.json`.
- `POST /api/chat` — передать сообщения текущего чата Router.
- `POST /api/chats/archive` — архивировать историю в кэш и vector DB.
- `POST /api/execute` — попросить Executor запустить приложение.

Адреса Router, Executor и остальных служб можно переопределить переменными `FLUGEL_ROUTER_URL`, `FLUGEL_EXECUTOR_URL`, `FLUGEL_LLM_URL`, `FLUGEL_LOGS_CACHE_URL`, `FLUGEL_FILES_INTERNET_URL`.

## Тесты

```powershell
python -m pytest Flugel_python_webui/tests
```

Тесты API используют имитацию backend-сервисов; для сквозного чата необходимы запущенные службы и настроенный `OPENROUTER_API_KEY`.