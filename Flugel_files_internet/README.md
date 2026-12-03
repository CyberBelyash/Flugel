# Files, Web и векторная память

`Flugel_files_internet` предоставляет инструменты, которые Router публикует для LLM: операции над файлами в sandbox, веб-поиск с извлечением страниц и долговременную векторную память на ChromaDB.

## Компоненты

- `modules/file_crud` — список, чтение, запись, добавление, поиск, информация о файлах, создание каталогов, перемещение и удаление.
- `modules/web` — провайдеры DDGS и Jiro, загрузка HTTP/HTTPS-страниц, извлечение текста через Trafilatura, необязательный Redis-кэш.
- `modules/vector_db` — добавление, поиск и удаление документов через ChromaDB и Sentence Transformers.
- `core/tool_registry.py` — схемы инструментов для LLM и единая диспетчеризация.
- `core/bootstrap.py` — создание реестра, Redis-кэша, sandbox, WebModule и VectorDB.
- `service.py` — HTTP API для инструментов.

## Запуск

Из корня установите зависимости, затем запустите службу в окружении `flugel`:

```powershell
conda activate flugel
python -m pip install -r requirements.txt
Set-Location Flugel_files_internet
python -m uvicorn service:app --host 127.0.0.1 --port 8003
```

В общем запуске используйте `start.bat`. Сервис по умолчанию выбирает `ddgs`; `FLUGEL_WEB_SEARCH_PROVIDER=jiro` направляет запросы в Jiro по адресу `http://localhost:8000`. Веб-поиск и загрузка страниц требуют доступа к сети. Redis необязателен: при недоступности приложение продолжает без веб-кэша. Векторная модель может скачиваться при первом старте.

## HTTP API

| Метод и путь | Назначение |
| --- | --- |
| `GET /health` | Проверка состояния процесса |
| `GET /tools` | Схемы для `file_crud`, `web_search`, `memory` |
| `POST /file` | Вызов `FileCRUD.execute(params)` |
| `POST /web/search` | Поиск и извлечение текста страниц по `query` |
| `POST /memory` | Вызов векторной памяти через `operation` |

Swagger UI доступен на `http://127.0.0.1:8003/docs`.

Пример поиска:

```json
{
	"query": "последние новости о климате"
}
```

Пример файловой операции:

```json
{
	"operation": "list",
	"path": "."
}
```

Пример добавления записи в память:

```json
{
	"operation": "add",
	"text": "Предпочитает краткие ответы",
	"metadata": {"kind": "preference"}
}
```

Ответы содержат `success`, `operation`, `data` и при необходимости `error`. Для памяти используются `add`, `search` и `delete`.

## Sandbox и подтверждения

Bootstrap разрешает файловому инструменту каталоги пользователя `Documents` и `Downloads`. Путь за их пределами отклоняется. Лимиты FileCRUD по умолчанию — 1 MB на чтение и запись; доступные расширения можно ограничить через `SandboxConfig`.

Перемещение и удаление возвращают `requires_confirmation` и токен. Для подтверждения передайте `{"operation":"confirm","confirmation_token":"..."}`. Запись существующего файла требует `overwrite: true`; удаление и перемещение не выполняются без подтверждения.

## Тесты

Из корня проекта:

```powershell
python -m pytest Flugel_files_internet/tests
```

Тесты FileCRUD используют временный каталог, тесты веб-поиска подменяют провайдера и не требуют реального интернет-поиска.
