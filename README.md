# Flugel

Flugel — настольный голосовой ассистент для Windows. Qt Quick показывает чат, приложения, файлы, журнал и настройки. Локальные FastAPI-сервисы обрабатывают запросы, вызывают инструменты, распознают и синтезируют речь. Языковая модель работает через OpenRouter или локальный Ollama.

## Возможности

- Чат с историей, вызовом инструментов и архивированием бесед.
- Поиск, чтение и изменение файлов в рабочем пространстве, поиск в интернете и долговременная векторная память.
- Создание и редактирование PDF и DOCX из Markdown с формулами и таблицами.
- Отчёты по алгоритмам балансировки задач из `lab1_app5.py`.
- Запуск разрешённых приложений и управление их окнами в Windows.
- Постоянное прослушивание слова «поехали», распознавание команд и озвучивание ответов. Вложения WAV и MP3 распознаются без ключевого слова.

## Установка

1. Установите Windows и Anaconda или Miniconda. Создайте окружение `flugel` с Python 3.10+.

   ```powershell
   conda create -n flugel python=3.10
   conda run -n flugel python -m pip install -r requirements.txt
   ```

2. Для OpenRouter задайте `OPENROUTER_API_KEY` в окружении или в локальном `.env` в корне проекта. Не публикуйте ключ. Для Ollama установите нужную модель и запустите сервер. Адрес по умолчанию — `http://localhost:11434`.
3. Для MP3 установите `ffmpeg` и добавьте его в `PATH`. Для первого запуска речевых моделей и модели эмбеддингов нужен доступ к сети.
4. Запустите приложение из каталога, который должен стать рабочим пространством.

   ```powershell
   Set-Location C:\путь\к\рабочей_папке
   & "C:\путь\к\Flugel-dev-compiled\start.bat"
   ```

Если рабочим пространством должна быть папка проекта, перейдите в неё и выполните `.\start.bat`. Сервисы слушают только `127.0.0.1`. Первый запуск может занять несколько минут.

`start.bat` передаёт текущий каталог как `FLUGEL_WORKSPACE_ROOT`. `start.ps1` находит Python окружения `flugel`, а `launch.py` запускает сервисы напрямую этим интерпретатором. Другое имя окружения задаётся через `FLUGEL_CONDA_ENV`. Уже занятые порты пропускаются. После изменения кода перезапустите соответствующий сервис и интерфейс, чтобы они загрузили изменения.

## Архитектура

```text
Qt Quick (voice_assist)
    → Desktop API :8100
        → Router :8004
            → Logs/Cache :8002 → LLM :8006 → OpenRouter или Ollama
            → Files/Internet :8003 → файлы, документы, веб, ChromaDB
            → Executor :8005 → приложения и окна Windows
        → STT :8101 / TTS :8102
Микрофон → локальный детектор «поехали» → STT → Desktop API
```

| Компонент | Назначение | Документация |
| --- | --- | --- |
| `voice_assist` | Qt Quick, контроллер, микрофон, STT и TTS | [Интерфейс и речь](voice_assist/README.md) |
| `Flugel_python_webui` | HTTP API для Qt | [Desktop API](Flugel_python_webui/README.md) |
| `Flugel_router` | Маршрутизация и цикл вызовов инструментов | [Router](Flugel_router/README.md) |
| `Flugel_logs_cache` | Кэш ответов, архивы и проверка приложений | [Logs/Cache](Flugel_logs_cache/README.md) |
| `Flugel_llm` | OpenRouter и Ollama | [LLM](Flugel_llm/README.md) |
| `Flugel_files_internet` | Файлы, документы, веб и векторная память | [Files/Internet](Flugel_files_internet/README.md) |
| `Flugel_executor` | Запуск приложений и управление окнами | [Executor](Flugel_executor/README.md) |
| `Flugel_abstract_classes_interfases_handlers` | Общие контракты и обработчики | [Абстракции](Flugel_abstract_classes_interfases_handlers/README.md) |
| `Flugel_parallel` | Самостоятельный пример изолированных процессов | [Parallel](Flugel_parallel/README.md) |

| Адрес | Проверка |
| --- | --- |
| `http://127.0.0.1:8002` – `:8006` | `GET /health` соответствующего сервиса |
| `http://127.0.0.1:8100` | `GET /api/health` |
| `http://127.0.0.1:8101` и `:8102` | `GET /health` |

У каждого FastAPI-сервиса есть страница `/docs`. Адреса и схемы запросов описаны в README сервиса. Журналы находятся в `Flugel_logs_cache/logs/`, включая `desktop.log`.

## Голосовой режим

Кнопка микрофона включает или останавливает прослушивание. Скажите «поехали» и произнесите команду. После паузы запись отправляется на распознавание. При озвучивании ответа микрофон приостанавливается. Устройство ввода и запуск прослушивания настраиваются в разделе «Звук и микрофон». Проверка микрофона показывает уровень сигнала.

Прикреплённые WAV и MP3 до 15 МБ обрабатываются сразу после выбора. Если распознавание занято, файл ставится в очередь. Для синтетической проверки при запущенных сервисах выполните из `voice_assist` команду `python -X utf8 test_speech_integration.py` в окружении `flugel`. WAV сохраняются в `voice_assist/test_recordings/`.

## PDF и DOCX

Попросите «Создай report.pdf с формулой энергии и таблицей измерений» или «Сгенерируй отчёт по балансировке задач для весов 4, 3, 2, 1 на двух процессорах». Router передаёт модели инструменты `document_crud`, `document_formula`, `document_table` и `schedule_report`.

Исходник сохраняется рядом с документом под именем `report.pdf.md` или `report.docx.md`. Формулы записываются как `$E=mc^2$` либо блоком `$$`. Таблицы используют Markdown. Для удаления требуется подтверждение. Пример исходника находится в [examples/document_demo.md](examples/document_demo.md), примеры документов — в `output/pdf` и `output/docx`.

По умолчанию PDF собирается через Pandoc и Typst с полями из констант `lab1_app5.py`. Для LaTeX можно задать `FLUGEL_TEX_ENGINE=xelatex`. Этот режим использует `geometry.sty` и требует совместимого современного XeLaTeX со шрифтом DejaVu Sans. `FLUGEL_PANDOC` позволяет указать путь к Pandoc. Подробности и ограничения преобразования внешних документов приведены в [Files/Internet](Flugel_files_internet/README.md).

## Конфигурация

| Переменная | Назначение |
| --- | --- |
| `OPENROUTER_API_KEY` | Ключ доступа к OpenRouter |
| `FLUGEL_LLM_MODEL` | Модель по умолчанию для LLM и кэша |
| `OLLAMA_BASE_URL` | Адрес Ollama, по умолчанию `http://localhost:11434` |
| `FLUGEL_WORKSPACE_ROOT` | Корень файловых операций, устанавливается при запуске |
| `FLUGEL_CONDA_ENV` | Имя Conda-окружения для `start.ps1` |
| `FLUGEL_DESKTOP_API_URL` | Адрес Desktop API для Qt |
| `FLUGEL_LOGS_CACHE_URL`, `FLUGEL_LLM_URL`, `FLUGEL_ROUTER_URL` | Адреса внутренних сервисов |
| `FLUGEL_FILES_INTERNET_URL`, `FLUGEL_EXECUTOR_URL` | Адреса инструментальных сервисов |
| `FLUGEL_STT_URL`, `FLUGEL_TTS_URL` | Адреса речевых сервисов |

Модели Vosk и Silero можно выбрать в настройках. Их загрузка и хранение описаны в [voice_assist](voice_assist/README.md). Не помещайте ключи и личные данные в публикуемые журналы или исходники.

## Проверки и диагностика

Команды ниже выполняются из корня проекта в окружении `flugel`. Для тестов сервисов из их каталогов добавьте корень проекта в `PYTHONPATH`.

```powershell
conda activate flugel
$env:PYTHONPATH = (Resolve-Path .).Path
python -m pip install pytest pytest-asyncio
python -m pytest Flugel_router/tests
python -m pytest voice_assist/tests/test_desktop_controller.py
```

Тест инструментов документов находится в `Flugel_router/tests/test_document_tools.py`. Для остальных сервисов см. команды в их README. Тест QML запускайте отдельно с `QT_QPA_PLATFORM=offscreen` и `QT_QUICK_BACKEND=software`. Речевой интеграционный тест требует запущенных сервисов.

Если сервис не готов, проверьте его журнал в `Flugel_logs_cache/logs` и страницу `/docs`. Если порт занят старым экземпляром, `start.bat` оставит его работающим. Для применения изменений остановите именно старый экземпляр и запустите приложение снова.

## Расчёты и вспомогательные файлы

| Файл | Назначение |
| --- | --- |
| `launch.py` | Запускает восемь HTTP-сервисов и Qt-клиент, проверяет занятость портов и направляет вывод в журналы. |
| `start.bat`, `start.ps1` | Выбирают рабочий каталог и Python Conda, затем вызывают `launch.py`. |
| `lab1_app5.py` | Содержит `cpm` для LPT, `genetic_schedule` для генетического алгоритма, `solve` и `surrogate_minimax_schedule` для суррогатных методов. `report_markdown` возвращает текст отчёта и данные расчёта, `build_plots` строит графики. |
| `geometry.sty` | Пакет LaTeX для геометрии страницы. При сборке через XeLaTeX используется локальная копия. Поля определены константами `PAGE_*_MARGIN_MM` в `lab1_app5.py`. |
| `png_to_npy.py` | Преобразует изображение в бинарную матрицу NumPy по яркости или альфа-каналу. Пример использует `edges.png`. |
| `sobel_operator.py` | Вычисляет границы оператором Собеля или Превитта и сохраняет PNG и массив NPY. Путь к исходному изображению в демонстрационном запуске нужно настроить. |
| `apps.json` | Статический список приложений для Executor. Исполняемые файлы из `PATH` также обнаруживаются сервисом. |
| `examples/document_demo.md` | Исходный Markdown для примеров PDF и DOCX. |
