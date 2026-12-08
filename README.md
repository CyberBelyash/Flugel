# Flugel

Flugel — локальный голосовой помощник на основе LLM. Репозиторий разделяет генерацию ответов, кэширование, инструменты, маршрутизацию, запуск разрешённых приложений и веб-интерфейс на независимые сервисы.

## Содержание

- [Архитектура и запуск](#архитектура-и-запуск)
- [Сервисы и порты](#сервисы-и-порты)
- [Конфигурация](#конфигурация)
- [API](#api)
- [Безопасность](#безопасность)
- [Тесты](#тесты)
- [Документация модулей](#документация-модулей)

## Требования

- Windows для запуска всех служб через `start.bat` и выполнения `.exe`.
- Python 3.10 или новее. Текущий `start.bat` ожидает Anaconda-окружение `flugel` по пути `%USERPROFILE%\anaconda3\envs\flugel\python.exe`.
- Доступ к сети для OpenRouter и выбранного поискового провайдера.
- `OPENROUTER_API_KEY` для новых ответов модели. Кэшированные ответы доступны без ключа.

Установите зависимости в окружение `flugel`:

```powershell
conda activate flugel
python -m pip install -r requirements.txt
$env:OPENROUTER_API_KEY = "ваш-ключ"
```

Файл с ключом не добавляйте в Git. Для локальных секретов используйте `.env`.

## Архитектура и запуск

Из корня проекта запустите:

```powershell
.\start.bat
```

Скрипт использует Python из Anaconda-окружения `flugel`, открывает каждую службу в отдельном окне и пропускает порты, которые уже слушаются. Для обновления уже работающей службы закройте её старое окно и повторно запустите скрипт. Если Anaconda установлена не в `%USERPROFILE%\anaconda3`, поправьте `FLUGEL_PYTHON` в `start.bat`.

Папка, из которой вызван `start.bat`, становится корнем файлового sandbox и передаётся службам через `FLUGEL_WORKSPACE_ROOT`. Если каталог скрипта добавлен в `PATH`, но команда `start.bat` не находится, откройте новое окно CMD/Anaconda Prompt: уже запущенные терминалы не получают изменения `PATH` автоматически. Для запуска сразу используйте полный путь к `.bat`.

```mermaid
flowchart LR
	UI[Python WebUI] --> R[Router]
	R --> C[LLM Cache]
	C --> L[LLM / OpenRouter]
	R --> F[Files / Web / Vector DB]
	UI --> E[Executor]
	E --> C
```

Для самостоятельного запуска сервиса перейдите в его папку и используйте `python -m uvicorn service:app --host 127.0.0.1 --port <порт>` из окружения `flugel`. Для Router команда запускается из корня: `python -m uvicorn Flugel_router.service:app --host 127.0.0.1 --port 8004`.

## Сервисы и порты

| Сервис | Порт | Назначение |
| --- | ---: | --- |
| `Flugel_llm` | 8006 | Вызовы OpenRouter и tool-calling completion |
| `Flugel_logs_cache` | 8002 | Cache-aside proxy для LLM, архив чатов и allowlist-проверки |
| `Flugel_files_internet` | 8003 | Workspace CRUD, веб-поиск и векторная память |
| `Flugel_router` | 8004 | Валидация, маршрутизация запросов и исполнение tool calls |
| `Flugel_executor` | 8005 | Запуск разрешённых `.exe` из `apps.json` и каталогов PATH |
| `Flugel_python_webui` | 8100 | Локальный HTML/CSS/JavaScript интерфейс |

Все службы по умолчанию слушают только `127.0.0.1`.

## Конфигурация

Адреса служб можно переопределять переменными окружения:

| Переменная | Значение по умолчанию | Используется в |
| --- | --- | --- |
| `FLUGEL_LLM_URL` | `http://127.0.0.1:8006` | Router, cache service, WebUI |
| `FLUGEL_LOGS_CACHE_URL` | `http://127.0.0.1:8002` | Router, Executor, WebUI |
| `FLUGEL_FILES_INTERNET_URL` | `http://127.0.0.1:8003` | Router, WebUI |
| `FLUGEL_ROUTER_URL` | `http://127.0.0.1:8004` | WebUI |
| `FLUGEL_EXECUTOR_URL` | `http://127.0.0.1:8005` | WebUI |
| `FLUGEL_WEB_SEARCH_PROVIDER` | `ddgs` | Files/Internet (`ddgs`, `jiro`) |

Корневой [`apps.json`](apps.json) — статический allowlist для Executor и Logs Cache. Executor также обнаруживает существующие `.exe` в каталогах `PATH` и показывает их как динамически разрешённые приложения; `apps.json` при этом не переписывается. Любой исполняемый файл из PATH становится доступен для запуска, поэтому не добавляйте в PATH недоверенные каталоги.

Папка, из которой вызван `start.bat`, становится корнем файлового sandbox и передаётся как `FLUGEL_WORKSPACE_ROOT`. Она индексируется в отдельную Chroma-коллекцию `flugel_workspace_files`; вкладка WebUI «База документов» показывает её файлы точками и отмечает использованные в последнем запросе модели. Чтение индекс не меняет; CRUD-запись, подтверждённое перемещение и удаление синхронизируются.

Кэш LLM хранится в `Flugel_logs_cache/data/llm_cache.json`, логи — в `Flugel_logs_cache/logs/`, а ChromaDB — в `Flugel_files_internet/chroma_db/`. Эти runtime-файлы исключены из Git.

## API

У backend-служб есть `GET /health`; WebUI агрегирует их состояние через `GET /api/health`. Интерактивная документация FastAPI доступна по `/docs` на порту каждой службы.

| Endpoint | Назначение |
| --- | --- |
| `POST http://127.0.0.1:8004/route` | Маршрутизировать действие или запустить цикл LLM-инструментов |
| `GET http://127.0.0.1:8003/tools` | Получить схемы `file_crud`, `web_search`, `memory` |
| `GET http://127.0.0.1:8003/workspace/points` | Получить точки workspace-файлов, metadata и отметки last-use |
| `POST http://127.0.0.1:8003/workspace/usage` | Обновить список файлов, использованных последним запросом модели |
| `POST http://127.0.0.1:8003/file` | Выполнить операцию FileCRUD внутри sandbox |
| `POST http://127.0.0.1:8003/web/search` | Поиск и извлечение текста страниц |
| `POST http://127.0.0.1:8003/memory` | Добавление, поиск или удаление векторной памяти |
| `POST http://127.0.0.1:8002/conversations/archive` | Архивировать историю диалога в persistent cache |
| `POST http://127.0.0.1:8005/execute` | Запустить разрешённое приложение |

WebUI открывается по адресу `http://127.0.0.1:8100`, Swagger UI — по `/docs` backend-служб.

## Безопасность

- Файловый инструмент ограничивает чтение и запись каталогом, из которого вызван `start.bat`. Операции перемещения и удаления требуют подтверждения.
- Executor сверяет приложение и существующий абсолютный путь `.exe` с корневым allowlist, затем проверяет разрешение через Logs Cache. Не передавайте недоверенные аргументы запуска.
- Не выставляйте сервисы наружу без отдельной аутентификации, сетевой защиты и пересмотра модели угроз.
- Секреты и runtime-данные не следует коммитить.

## Тесты

Из корня репозитория запустите тесты в окружении `flugel`:

```powershell
python -m pytest Flugel_files_internet/tests
python -m pytest Flugel_logs_cache/tests
python -m pytest Flugel_router/tests
python -m pytest Flugel_python_webui/tests
```

Первый запуск Files/Internet может загрузить модель Sentence Transformers для ChromaDB. Веб-поиск и OpenRouter требуют сети; unit-тесты инструментов используют заглушки и не должны выполнять реальные поисковые запросы.

## Документация модулей

- [Абстракции окружений и обработчики](Flugel_abstract_classes_interfases_handlers/README.md)
- [Файлы, Web и память](Flugel_files_internet/README.md)
- [LLM](Flugel_llm/README.md)
- [Кэш и allowlist](Flugel_logs_cache/README.md)
- [Параллельные процессы](Flugel_parallel/README.md)
- [Router](Flugel_router/README.md)
- [Executor](Flugel_executor/README.md)
- [Python WebUI](Flugel_python_webui/README.md)
