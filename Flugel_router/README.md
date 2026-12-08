# Flugel Router

Router принимает унифицированные `EnvironmentData`, нормализует и проверяет их обработчиками, направляет действие в нужный сервис. Для LLM он получает схемы инструментов из Files/Internet, передаёт их модели через cache-proxy и исполняет возвращённые `tool_calls` через Files API.

## Запуск

```powershell
python -m uvicorn Flugel_router.service:app --host 127.0.0.1 --port 8004
```

Из корня репозитория сервис также запускается командой `start.bat` в Anaconda-окружении `flugel`. Проверка: `GET /health`; OpenAPI UI: `/docs`.

## API

`POST /route` принимает:

```json
{
  "source": "llm",
  "action": "chat",
  "payload": {
    "messages": [
      {"role": "user", "content": "Найди свежую информацию о проекте"}
    ]
  },
  "context": null
}
```

Поддерживаются направления `llm/chat`, `logs_cache/chat`, `files_internet/file`, `files_internet/web_search` и `files_internet/memory`. Для LLM Router добавляет system-инструкцию, получает инструменты с `/tools`, выполняет до 10 раундов tool-calling и возвращает финальный текст в `result.content`.

Доступные инструменты:

- `file_crud` — файловые операции в настроенном sandbox.
- `web_search` — поиск и извлечение страниц.
- `memory` — операции поиска/добавления/удаления в векторной памяти.
- `list_applications`, `launch_application` — доступные PATH/allowlist-программы и запуск приложения.
- `list_windows`, `activate_window`, `type_text` — поиск окна разрешённого приложения, активация и ввод обычного текста.

Модель выбирает инструмент по запросу и описанию схемы. Изменять файлы, запускать приложения, переключать окна и вводить текст она должна только по явной просьбе пользователя. Для набора текста требуется последовательность `list_windows` → `activate_window` → `type_text`; ввод в shell/console и ввод паролей/кодов не поддерживается.

## Адреса сервисов

| Переменная | По умолчанию |
| --- | --- |
| `FLUGEL_LLM_URL` | `http://127.0.0.1:8006` |
| `FLUGEL_LOGS_CACHE_URL` | `http://127.0.0.1:8002` |
| `FLUGEL_FILES_INTERNET_URL` | `http://127.0.0.1:8003` |

Для локальных межсервисных вызовов используется `httpx` с отключённым чтением proxy-настроек окружения (`trust_env=False`).

## Проверки

```powershell
python -m pytest Flugel_router/tests
```

Unit-тест tool-call цикла использует фейковые ответы и не вызывает OpenRouter или сеть.