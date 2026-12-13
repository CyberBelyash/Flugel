import asyncio
import io
import sys
import wave
from pathlib import Path

import pytest
from fastapi import HTTPException
from starlette.datastructures import UploadFile

VOICE_ASSIST_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(VOICE_ASSIST_DIR))

from api import stt, stt_service, tts_service
from api.stt import STTResponse
from api.tts import TTSResponse


class FakeTaskManager:
    def __init__(self):
        self.forgotten = []

    def get_result(self, task_id, timeout):
        assert task_id == "task-id"
        assert timeout == 60.0
        return STTResponse(text="Распознанная фраза")

    def forget(self, task_id):
        self.forgotten.append(task_id)


def _wav_bytes():
    audio = io.BytesIO()
    with wave.open(audio, "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(16000)
        wav_file.writeframes(b"\x00\x00" * 100)
    return audio.getvalue()


def test_stt_service_uses_voice_assist_vosk(monkeypatch, tmp_path):
    model_dir = tmp_path / "vosk-model"
    model_dir.mkdir()
    manager = FakeTaskManager()
    monkeypatch.setattr(stt_service, "CURRENT_MODEL_PATH", None)
    monkeypatch.setattr(stt_service, "DEFAULT_MODEL_PATH", str(model_dir))
    monkeypatch.setattr(
        stt_service,
        "stt_vosk",
        lambda audio_path, model_path: (manager, "task-id"),
    )
    audio_file = UploadFile(
        filename="question.wav",
        file=io.BytesIO(_wav_bytes()),
    )

    result = asyncio.run(stt_service.transcribe_audio(audio_file))

    assert result["text"] == "Распознанная фраза"
    assert result["language"] == "ru"
    assert manager.forgotten == ["task-id"]


def test_vosk_short_path_keeps_windows_model_usable(monkeypatch):
    if sys.platform != "win32":
        pytest.skip("Windows short paths are required")

    short_path = stt._windows_short_path(
        str(Path(stt.__file__).resolve().parent.parent / "models"
            / "vosk-model-small-ru-0.22")
    )

    assert short_path
    assert "Документы" not in short_path


def test_tts_service_uses_voice_assist_silero(monkeypatch, tmp_path):
    model_path = tmp_path / "v5_ru.pt"
    model_path.write_bytes(b"model")
    audio_path = tmp_path / "answer.wav"
    audio_path.write_bytes(b"wav audio")
    monkeypatch.setattr(tts_service, "MODEL_PATH", model_path)
    monkeypatch.setattr(tts_service, "CURRENT_MODEL_PATH", None)

    def fake_synthesize(text):
        assert text == "Привет"
        return TTSResponse(str(audio_path))

    monkeypatch.setattr(tts_service, "tts_silero", fake_synthesize)

    response = asyncio.run(
        tts_service.synthesize(tts_service.SynthesisRequest(text="Привет"))
    )

    assert Path(response.path) == audio_path
    assert response.media_type == "audio/wav"


def test_speech_services_report_missing_models(monkeypatch, tmp_path):
    missing_model = tmp_path / "missing"
    monkeypatch.setattr(stt_service, "CURRENT_MODEL_PATH", None)
    monkeypatch.setattr(tts_service, "CURRENT_MODEL_PATH", None)
    monkeypatch.setattr(stt_service, "DEFAULT_MODEL_PATH", str(missing_model))
    monkeypatch.setattr(tts_service, "MODEL_PATH", missing_model)

    with pytest.raises(HTTPException) as stt_error:
        stt_service.health()
    with pytest.raises(HTTPException) as tts_error:
        tts_service.health()

    assert stt_error.value.status_code == 503
    assert tts_error.value.status_code == 503


def test_stt_model_can_be_switched_by_url(monkeypatch, tmp_path):
    monkeypatch.setattr(stt_service, "DEFAULT_MODEL_PATH", str(tmp_path / "vosk"))
    monkeypatch.setattr(stt_service, "CURRENT_MODEL_PATH", None)
    installed = []

    def fake_install(path, url):
        path.mkdir(parents=True)
        installed.append((path, url))
        return path

    monkeypatch.setattr(stt_service, "ensure_vosk_model", fake_install)
    request = stt_service.ModelConfigRequest(
        model_url="https://models.example/vosk.zip"
    )

    result = asyncio.run(stt_service.configure_model(request))

    assert result["model_url"] == "https://models.example/vosk.zip"
    assert Path(result["model_path"]) == stt_service.CURRENT_MODEL_PATH
    assert installed[0][1] == "https://models.example/vosk.zip"


def test_tts_model_can_be_switched_by_url(monkeypatch, tmp_path):
    model_path = tmp_path / "v5_ru.pt"
    monkeypatch.setattr(tts_service, "MODEL_PATH", model_path)
    monkeypatch.setattr(tts_service, "CURRENT_MODEL_PATH", None)
    installed = []

    def fake_install(path, url):
        path.write_bytes(b"model")
        installed.append((path, url))
        return path

    monkeypatch.setattr(tts_service, "ensure_silero_model", fake_install)
    request = tts_service.ModelConfigRequest(
        model_url="https://models.example/silero.pt"
    )

    result = asyncio.run(tts_service.configure_model(request))

    assert result["model_url"] == "https://models.example/silero.pt"
    assert Path(result["model_path"]) == tts_service.CURRENT_MODEL_PATH
    assert installed[0][1] == "https://models.example/silero.pt"
