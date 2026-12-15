# Интерфейс и голос

Каталог содержит Qt Quick-приложение, контроллер интерфейса и два самостоятельных FastAPI-сервиса речи. В стандартном запуске интерфейс обращается к [Desktop API](../Flugel_python_webui/README.md). STT работает с Vosk, TTS использует Silero.

## Запуск

Рекомендуемый вариант — `start.bat` из корня проекта в выбранном рабочем каталоге. Он запускает Desktop API, STT на порту 8101, TTS на порту 8102 и окно Qt.

Для отдельной диагностики из корня проекта в окружении `flugel`

```powershell
conda activate flugel
$env:PYTHONPATH = (Resolve-Path .).Path
Set-Location voice_assist
python -m uvicorn api.stt_service:app --host 127.0.0.1 --port 8101
```

В другом терминале из того же каталога запустите `python -m uvicorn api.tts_service:app --host 127.0.0.1 --port 8102`. Для отдельного окна при работающем Desktop API выполните `python main.py`.

## Интерфейс

| Файл | Назначение |
| --- | --- |
| `main.py` | Создаёт QGuiApplication, загружает QML и передаёт контроллер. |
| `desktop_controller.py` | Связывает QML с Desktop API, хранит историю, управляет очередями распознавания, настройками и воспроизведением. |
| `qml/Main.qml`, `qml/Theme.qml` | Главное окно, навигация и общие цвета и размеры. |
| `qml/MainScreen.qml` | Чат, отправка текста, выбор аудиофайла, кнопки микрофона и озвучивания. |
| `qml/ApplicationsScreen.qml` | Список разрешённых приложений и запуск. |
| `qml/DocumentsScreen.qml`, `qml/TreeIcon.qml` | Дерево файлов, выбор элементов и визуализация индекса. |
| `qml/LogsScreen.qml`, `qml/LogOverlay.qml` | Журнал и экран записей запуска. |
| `qml/SettingsScreen.qml` | Настройка моделей, устройства ввода и режима прослушивания. |
| `qml/ActionButton.qml`, `qml/DarkComboBox.qml`, `qml/qmldir` | Общие элементы управления и регистрация QML-компонентов. |

## Голосовой режим

`api/voice_listener.py` содержит `VoiceListener`, `CommandSegmenter` и `MicrophoneTest`. Поток читает микрофон, распознаёт слово «поехали», собирает команду до паузы и передаёт WAV контроллеру. Прослушивание приостанавливается во время воспроизведения ответа. При ошибках аудиопотока слушатель пытается открыть устройство заново.

В настройках можно выбрать устройство, проверить уровень сигнала и включить прослушивание при старте. Если микрофон молчит, проверьте разрешения Windows и выбранное устройство. Прикреплённые WAV и MP3 до 15 МБ передаются в STT без требования ключевого слова. Если STT занят, контроллер ставит файл в очередь. Для MP3 нужен `ffmpeg` в `PATH`.

## STT

| Файл | Назначение |
| --- | --- |
| `api/stt_service.py` | FastAPI для распознавания и выбора модели. |
| `api/stt.py` | `stt_vosk` читает моно WAV 16-bit PCM и возвращает текст. Whisper оставлен как заглушка. |
| `api/model_download.py` | Проверяет наличие моделей, скачивает файлы и безопасно распаковывает архив Vosk. |

| Метод | Путь | Назначение |
| --- | --- | --- |
| GET | `/health` | Проверка наличия модели и готовности |
| POST | `/transcribe` | Multipart-поле `file` с WAV или MP3 |
| POST | `/configure` | `model_url` для выбора модели Vosk |

## TTS

| Файл | Назначение |
| --- | --- |
| `api/tts_service.py` | FastAPI для синтеза и выбора модели Silero. |
| `api/tts.py` | Загружает модель PyTorch и создаёт WAV с голосом Silero. |

| Метод | Путь | Назначение |
| --- | --- | --- |
| GET | `/health` | Проверка наличия модели |
| POST | `/synthesize` | JSON с `text`, возвращает WAV |
| POST | `/configure` | `model_url` для выбора модели Silero |

Модели по умолчанию хранятся в `models/`. При первом запуске сервисы загружают их автоматически. URL по умолчанию можно переопределить через `VOSK_MODEL_URL` и `SILERO_TTS_MODEL_URL`, пути — через `VOSK_MODEL_PATH` и `SILERO_TTS_MODEL_PATH`. Адрес Desktop API для Qt задаётся через `FLUGEL_DESKTOP_API_URL`, по умолчанию `http://127.0.0.1:8100`.

## Вспомогательный и прежний код

Основной интерфейс запускается через `main.py` и `desktop_controller.py`. В каталоге сохранены компоненты прежнего локального конвейера для примеров и отдельных вызовов.

- `controller.py` содержит прежний `AssistantController`. `api/wake_word.py` реализует старый слушатель слова «слушай». Текущий режим использует `api/voice_listener.py`.
- `api/recorder.py` записывает WAV фиксированной длительности. `api/tts_worker.py` предоставляет старый Qt-обработчик синтеза.
- `api/facade.py` связывает локальную маршрутизацию, инструменты и речь. `api/llm.py` содержит вспомогательный вызов OpenRouter. `api/types.py` оставлен пустым как часть прежней структуры.
- `api/app_launcher.py` запускает приложение в изолированном процессе. В основном режиме приложения запускает [Executor](../Flugel_executor/README.md).
- `core/bootstrap.py` собирает локальный реестр. `core/tool_registry.py` выполняет инструменты, `core/pattern_router.py` выбирает действия по правилам, `core/orchestrator.py` координирует этапы.
- `core/schemas.py` описывает результаты и решения, `core/cache.py` реализует TTL-кэш, `core/logger.py` настраивает журнал, `core/whitelist.py` проверяет приложения.
- `modules/file_crud/`, `modules/web/`, `modules/vector_db/`, `modules/redis_cache/` и `modules/app_launcher/` содержат локальные реализации файловых, веб-, векторных, кэширующих и оконных операций прежнего конвейера.
- `process_runner.py` предоставляет запуск функций в отдельных процессах.

### Прежнее локальное ядро

| Модуль | Назначение |
| --- | --- |
| `core/bootstrap.py` | Собирает локальный реестр инструментов и адаптеры веб-поиска и запуска приложений. |
| `core/tool_registry.py` | Регистрирует инструменты и предоставляет синхронное и асинхронное выполнение. |
| `core/pattern_router.py` | Сопоставляет текст с правилами и возвращает решение маршрутизации. |
| `core/orchestrator.py` | Координирует этапы распознавания, маршрутизации, выполнения и ответа. |
| `core/schemas.py` | Описывает результаты операций и решения маршрутизатора. |
| `core/cache.py`, `core/logger.py`, `core/whitelist.py` | TTL-кэш, журналирование и проверка разрешённых приложений. |
| `modules/file_crud/module.py` | Файловые операции с проверкой разрешённых корней. |
| `modules/web/module.py`, `modules/web/providers.py` | Поиск и извлечение текста страниц, реализации поисковых провайдеров. |
| `modules/vector_db/module.py` | Хранение и поиск векторных записей через ChromaDB. |
| `modules/redis_cache/module.py` | Адаптер Redis для кэширования. |
| `modules/app_launcher/module.py` | Заглушка локального адаптера. Запуск из прежнего конвейера делегируется фасаду. |

Текущий Qt-клиент передаёт чат в Desktop API и использует HTTP-сервисы для инструментов и речи. Эти локальные модули полезны для отдельных примеров и развития прежнего конвейера.

## Проверки

Из корня проекта в окружении `flugel`

```powershell
$env:PYTHONPATH = (Resolve-Path .).Path + ";" + (Resolve-Path voice_assist).Path
$env:QT_QPA_PLATFORM = "offscreen"
$env:QT_QUICK_BACKEND = "software"
python -m pytest voice_assist/tests --ignore=voice_assist/tests/test_facade.py --ignore=voice_assist/tests/test_qml_layout.py
python -m pytest voice_assist/tests/test_qml_layout.py
```

Тест QML запускается отдельно от тестов контроллера из-за жизненного цикла Qt. `test_facade.py` содержит самостоятельный старый smoke-сценарий, который выполняется при импорте и требует отдельной настройки прежнего ядра.

При запущенных сервисах выполните из `voice_assist` команду `python -X utf8 test_speech_integration.py`. Скрипт синтезирует команды, проверяет распознавание и детектор ключевого слова, сохраняет WAV в `test_recordings/`.
