# Flugel Executor

Executor запускает Windows-приложения только по имени из корневого [`apps.json`](../apps.json). Он повторно проверяет приложение через `Flugel_logs_cache`, сверяет абсолютный путь существующего `.exe` с allowlist и вызывает процесс без shell.

## Запуск

```powershell
Set-Location Flugel_executor
python -m uvicorn service:app --host 127.0.0.1 --port 8005
```

В обычной работе запускайте весь набор через `start.bat`. Сервис должен работать на том же компьютере, где находятся разрешённые приложения.

## API

- `GET /health` — проверить доступность.
- `POST /execute` — запустить приложение по allowlist-имени.

Пример:

```json
{
  "app_name": "Блокнот",
  "arguments": []
}
```

Успешный ответ содержит `started`, `application`, `executable` и `pid`. Swagger UI доступен на `http://127.0.0.1:8005/docs`.

## Allowlist и безопасность

Запись приложения должна иметь `enabled: true`, список имён в `executables` и существующий абсолютный путь `.exe` в `paths`. Само имя файла или найденный через `PATH` бинарник не разрешает запуск. Logs Cache должен быть доступен по `FLUGEL_LOGS_CACHE_URL` (по умолчанию `http://127.0.0.1:8002`), иначе Executor откажет.

Сервис не использует `shell=True`. Не передавайте не проверенные пользовательские аргументы, не добавляйте в allowlist недоверенные бинарники и не выставляйте endpoint в сеть без аутентификации.