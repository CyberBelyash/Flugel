
## 1. Клонировать и уст зависимости

```bash
git clone https://github.com/CyberBelyash/Flugel.git
cd Flugel/voice_assist

python -m venv .venv
# Windows:
.venv\Scripts\activate
# Linux/macOS:
source .venv/bin/activate

pip install -r requirements.txt

## 2. Модели речи

При первом запуске STT и TTS автоматически скачивают отсутствующие модели
из официальных хранилищ в `voice_assist/models/`. Для загрузки нужен доступ
к интернету. Повторные запуски используют уже скачанные файлы.

Чтобы указать собственные адреса моделей, задайте `VOSK_MODEL_URL` или
`SILERO_TTS_MODEL_URL`. Путь к моделям можно переопределить через
`VOSK_MODEL_PATH` и `SILERO_TTS_MODEL_PATH`.

После запуска приложения адреса моделей можно изменить во вкладке
«Настройки». LLM-модель указывается идентификатором OpenRouter; модели Vosk
и Silero — URL архива/файла. При применении отсутствующая модель
автоматически загружается, а выбор сохраняется для следующих запусков.

Для распознавания MP3 дополнительно нужен `ffmpeg`; запись с микрофона
использует WAV.

voice_assist/
└── models/
    ├── vosk-model-small-ru-0.22/
    │   ├── am/
    │   ├── conf/
    │   ├── graph/
    │   └── ivector/
    └── v5_ru.pt

## 3. Настроить .env
bash

cp .env.example .env

Открой .env и вставь ключ OpenRouter 

## 4. Запустить интерфейс

Из корня репозитория запустите `start.bat`. Он запускает все службы и Qt
интерфейс с помощью Python из Conda-окружения `flugel`.