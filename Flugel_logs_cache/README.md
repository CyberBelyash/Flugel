# Кэш, логирование и allowlist

`Flugel_logs_cache` — инфраструктурный сервис. Он не содержит клиент OpenRouter и не генерирует ответы самостоятельно: сначала проверяет persistent-кэш, а при промахе проксирует запрос в `Flugel_llm` по HTTP. Кроме того, сервис сохраняет архивы чатов и проверяет приложения по корневому `apps.json` для Executor.

## Компоненты

- `core/cache.py` — потокобезопасный TTL-кэш с JSON-персистентностью.
- `core/logger.py` — консольное и ротационное логирование.
- `core/whitelist.py` — загрузка allowlist и проверка имени/пути приложения; файл перечитывается при изменении.
- `process_runner.py` — запуск функций сервисной обвязки в отдельном процессе.
- `service.py` — HTTP proxy, архив чатов и endpoint проверки allowlist.

## Запуск

Из корня установите зависимости, активируйте `flugel`, затем запустите:

```powershell
Set-Location Flugel_logs_cache
python -m uvicorn service:app --host 127.0.0.1 --port 8002
```

В общем режиме используйте `start.bat`. Адрес LLM задаётся через `FLUGEL_LLM_URL`, по умолчанию `http://127.0.0.1:8006`. Этот сервис не должен напрямую вызывать OpenRouter; ключ хранится и используется в `Flugel_llm`.

## API

| Метод и путь | Назначение |
| --- | --- |
| `GET /health` | Проверить сервис |
| `POST /chat` | Кэшировать и проксировать legacy-запрос в LLM `/chat` |
| `POST /completion` | Cache-aside proxy для сообщений и tool-схем |
| `POST /conversations/archive` | Бессрочно записать транскрипт завершённого чата |
| `POST /apps/check` | Проверить приложение по общему allowlist |

Completion-ключ вычисляется из сериализованных `messages` и `tools`. Cache hit не обращается к LLM. При cache miss запрос отправляется в `FLUGEL_LLM_URL/completion`, а ответ сохраняется на диск.

Пример архивирования:

```json
{
	"session_id": "chat-123",
	"title": "Планирование",
	"messages": [
		{"role": "user", "content": "Составь план"},
		{"role": "assistant", "content": "Вот план"}
	]
}
```

## Хранилище

LLM-кэш и архивы сохраняются в `data/llm_cache.json`; записи архива создаются без срока истечения. Allowlist читается из `../apps.json` относительно каталога сервиса, то есть из корня репозитория. Сгенерированный кэш и логи не коммитятся.

Redis для этой службы не требуется: TTLCache хранится локально. Не используйте его как распределённый кэш между несколькими процессами без дополнительной синхронизации.

## Тесты

```powershell
python -m pytest tests
```

Из корня репозитория: `python -m pytest Flugel_logs_cache/tests`. Тесты проверяют cache hit без вызова LLM, proxy при промахе и постоянное сохранение архива без OpenRouter-запросов.
