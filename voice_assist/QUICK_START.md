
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

## 2. Скачать модели

Vosk (STT + wake-word):

    Скачать vosk-model-small-ru-0.22.zip

    Распаковать в voice_assist/models/vosk-model-small-ru-0.22/

Silero (TTS):

    Скачать v5_ru.pt (~140 МБ)

    Положить в voice_assist/models/v5_ru.pt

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

## 4.python main.py