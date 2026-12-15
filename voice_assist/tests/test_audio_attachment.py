import os
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QGuiApplication

import voice_assist.desktop_controller as desktop

_app = None


def make_controller():
    global _app
    _app = QGuiApplication.instance() or QGuiApplication([])
    return _app, desktop.DesktopController()


def test_attached_mp3_sends_full_text_without_wake_word(tmp_path, monkeypatch):
    app, controller = make_controller()
    audio = tmp_path / "command.mp3"
    audio.write_bytes(b"mp3 data")
    uploads, sent = [], []

    def request(path, **kwargs):
        uploads.append((path, kwargs["upload"]))
        kwargs["callback"]({"text": "Открой калькулятор"}, None)

    monkeypatch.setattr(controller, "_request", request)
    monkeypatch.setattr(controller, "_send_voice_message", sent.append)
    monkeypatch.setattr(desktop, "QTimer", SimpleNamespace(singleShot=lambda _, fn: fn()))
    controller.transcribeFile(audio.as_uri())

    assert uploads == [("/api/transcribe", ("command.mp3", b"mp3 data"))]
    assert sent == ["Открой калькулятор"]


def test_attachment_waits_for_active_transcription_without_wake_filter(tmp_path, monkeypatch):
    app, controller = make_controller()
    audio = tmp_path / "command.mp3"
    audio.write_bytes(b"mp3 data")
    calls = []
    monkeypatch.setattr(controller, "_transcribe_audio", lambda *args, **kwargs: calls.append((args, kwargs)))
    controller._transcribing = True
    controller.transcribeFile(str(audio))
    assert not calls
    controller._transcribing = False
    controller._drain_voice_audio()

    assert calls == [((b"mp3 data", "command.mp3"), {"auto_send": True, "wake_word": False})]


def test_microphone_still_requires_wake_word(monkeypatch):
    app, controller = make_controller()
    calls = []
    monkeypatch.setattr(controller, "_transcribe_audio", lambda *args, **kwargs: calls.append((args, kwargs)))
    controller._on_voice_command(b"microphone data")
    assert calls == [((b"microphone data", "command.wav"), {"auto_send": True, "wake_word": True})]
