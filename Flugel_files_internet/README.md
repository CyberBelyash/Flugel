# Files/Internet

FastAPI-сервис на порту 8003 предоставляет файловые операции, поиск по рабочему пространству, веб-инструменты, векторную память и генерацию PDF/DOCX. Router получает схемы через `GET /tools` и вызывает инструменты по HTTP.

## Запуск

Из корня проекта в окружении `flugel`

```powershell
conda activate flugel
$env:FLUGEL_WORKSPACE_ROOT = (Resolve-Path .).Path
Set-Location Flugel_files_internet
python -m uvicorn service:app --host 127.0.0.1 --port 8003
```

Для обычной работы используйте [start.bat](../start.bat). Корень файловых операций задаётся через `FLUGEL_WORKSPACE_ROOT`. При самостоятельном запуске без переменной используется текущий каталог процесса. OpenAPI доступен на `http://127.0.0.1:8003/docs`.

## Модули

| Файл или каталог | Назначение |
| --- | --- |
| `service.py` | HTTP-маршруты, жизненный цикл реестра, выдача схем инструментов. |
| `core/bootstrap.py` | Создаёт sandbox, Redis-кэш, веб-модуль, ChromaDB и индекс файлов. |
| `core/tool_registry.py` | Хранит схемы и экземпляры инструментов, передаёт параметры нужному модулю. |
| `core/schemas.py` | Общие модели результата операции и решения маршрутизатора. |
| `modules/file_crud/module.py` | `FileCRUD` выполняет list, read, write, append, search, info, mkdir, move, delete и confirm. Проверяет разрешённые корни и размеры. |
| `modules/file_crud/index.py` | `WorkspaceFileIndex` индексирует текстовые файлы, ищет по эмбеддингам и формирует данные визуализации. |
| `modules/web/module.py` | `WebModule` выполняет поиск и загрузку публичных HTTP/HTTPS-страниц, извлекает текст через Trafilatura. |
| `modules/web/providers.py` | Провайдеры DDGS, Brave и Jiro. При запуске через сервис выбирается `FLUGEL_WEB_SEARCH_PROVIDER`, по умолчанию ddgs. |
| `modules/redis_cache/module.py` | Обёртка Redis для необязательного кэша. При недоступности Redis сервис может работать без него. |
| `modules/vector_db/module.py` | ChromaDB и Sentence Transformers для добавления, поиска и удаления записей памяти. |
| `document_tools.py` | Схемы и реализация CRUD документов, формул, таблиц и отчётов из `lab1_app5.py`. |
| `router/pattern_router.py` | Отдельный маршрутизатор правил для сценариев ядра и примеров. Основной чат использует [Flugel_router](../Flugel_router/README.md). |
| `example.py`, `scripts/` | Демонстрации файловых, веб- и векторных операций. Скрипты могут обращаться к сети и хранилищу. |

Встроенный bootstrap выбирает DDGS или Jiro по имени провайдера. Jiro ожидает отдельный сервер на `http://localhost:8000`. Класс Brave требует ключа в `WebModuleConfig` при создании модуля.

## HTTP API

| Метод | Путь | Назначение |
| --- | --- | --- |
| GET | `/health` | Доступность HTTP-сервиса |
| GET | `/tools` | Схемы инструментов для OpenAI-совместимого вызова |
| POST | `/file` | Файловая операция с полем `operation` |
| POST | `/file/search` | Поиск по `query`, параметр `k` от 1 до 10 |
| POST | `/web/search` | Поиск по `query` |
| POST | `/web/fetch` | Извлечение текста страницы по `url` |
| POST | `/memory` | `add` с text, `search` с query, `delete` с id |
| POST | `/document/{tool_name}` | Инструмент документа и его аргументы |
| GET | `/workspace/points` | Точки индекса для интерфейса |
| POST | `/workspace/usage` | Отметка использованных файлов |

Пример создания документа через HTTP

```powershell
$body = @{
    operation = "create"
    path = "reports/example.pdf"
    markdown = "# Example" + [Environment]::NewLine + [Environment]::NewLine + 'Energy $E=mc^2$.'
} | ConvertTo-Json
Invoke-RestMethod http://127.0.0.1:8003/document/document_crud -Method Post -ContentType "application/json; charset=utf-8" -Body $body
```

## Документы

- `document_crud` принимает `operation`, `path` и при создании полный `markdown`. Поддерживаются create, read, update, delete и confirm.
- Для update передайте новый `markdown` либо точные `find` и `replace`. При нескольких совпадениях нужен `replace_all=true`.
- Delete возвращает `requires_confirmation` и `confirmation_token`. Для confirm передайте тот же путь и токен. Удаляется также файл исходника.
- `document_formula` принимает LaTeX без знаков доллара и `display`. Возвращает фрагмент Markdown.
- `document_table` принимает `headers`, `rows` и необязательное выравнивание столбцов.
- `schedule_report` принимает `tasks`, `processors`, `path` и параметры расчёта. Вызывает `report_markdown` из корневого `lab1_app5.py` и создаёт PDF или DOCX.

Исходник сохраняется рядом с результатом как `name.pdf.md` или `name.docx.md`. Для внешнего DOCX без актуального исходника доступна конвертация Pandoc. Из PDF извлекается текст через pypdf. OCR не выполняется. Обновление внешнего PDF требует полного Markdown. При пересборке внешнего DOCX сложное оформление может измениться.

Pandoc поставляется с `pypandoc_binary`. PDF по умолчанию собирается Typst с полями из `lab1_app5.py`. Для LaTeX задайте `FLUGEL_TEX_ENGINE=xelatex` и установите совместимый XeLaTeX со шрифтом DejaVu Sans. В этом режиме используется корневой `geometry.sty`. Путь к Pandoc задаётся через `FLUGEL_PANDOC`. Изображения, встроенный HTML и произвольные команды LaTeX ограничены.

## Хранение и ограничения

Файловый sandbox проверяет разрешённый корень. Индекс включает текстовые файлы поддерживаемых расширений, пропускает служебные каталоги и некоторые секретные файлы. Индекс содержит до 10 000 файлов размером до 256 000 байт каждый. Исходники Markdown индексируются как текст. Векторная память и индекс используют ChromaDB. При первом запуске модель эмбеддингов может загружаться из сети.

## Проверки

Для тестов нужны `pytest` и `pytest-asyncio`. Установите их в окружение `flugel`, если они отсутствуют.

```powershell
python -m pip install pytest pytest-asyncio
Set-Location Flugel_files_internet
python -m pytest tests
```

Тесты генерации документов и интеграции Router находятся в [Flugel_router/tests](../Flugel_router/tests). Для них запускайте pytest из корня проекта. Smoke-скрипты веб-поиска и векторной базы могут обращаться к внешним ресурсам.
