# controller.py
from __future__ import annotations

import logging
import os
import tempfile
from typing import Any

from PySide6.QtCore import QObject, Property, Signal, Slot, QThread, QTimer

from core.orchestrator import Orchestrator
from api.recorder import record_to_wav
from api.tts_worker import TTSWorker
from api.wake_word import WakeWordListener

log = logging.getLogger("controller")


_STAGE_LABELS = {
    "idle":  "Готов",
    "stt":   "Распознаю...",
    "route": "Выбираю действие...",
    "tool":  "Выполняю...",
    "llm":   "Думаю...",
    "tts":   "Готовлю ответ...",
    "done":  "Готов",
    "error": "Ошибка",
}


class _RecordThread(QThread):
    finished_ok = Signal(str)
    failed = Signal(str)

    def __init__(self, duration: float = 7.0, parent=None):
        super().__init__(parent)
        self._duration = duration
        self._out = os.path.join(tempfile.gettempdir(), "flugel_rec.wav")

    def run(self):
        try:
            record_to_wav(self._out, duration=self._duration)
            self.finished_ok.emit(self._out)
        except Exception as e:
            self.failed.emit(str(e))


class AssistantController(QObject):
    statusChanged    = Signal()
    busyChanged      = Signal()
    listeningChanged = Signal()
    messagesChanged  = Signal()
    settingsChanged  = Signal()
    wakeActiveChanged = Signal()

    logAdded    = Signal(str)
    audioReady  = Signal(str)
    errorRaised = Signal(str)

    _ttsRequested = Signal(str)
    _wakeStart    = Signal()
    _wakeStop     = Signal()

    def __init__(self, api, parent: QObject | None = None):
        super().__init__(parent)
        self._status = "Готов"
        self._busy = False
        self._listening = False
        self._wake_active = False
        self._messages: list[dict[str, str]] = []
        self._record_thread: _RecordThread | None = None

        self._settings: dict[str, Any] = {
            "stt": "vosk",
            "tts": "silero",
            "llm": "nvidia/nemotron-3-ultra-550b-a55b:free",
        }

        self._tts_thread = QThread(self)
        self._tts_thread.setObjectName("TTSThread")
        self._tts_worker = TTSWorker()
        self._tts_worker.moveToThread(self._tts_thread)
        self._tts_thread.started.connect(self._tts_worker.init_model)
        self._tts_worker.finished.connect(self.audioReady)
        self._tts_worker.failed.connect(self._on_error)
        self._tts_worker.log.connect(self.logAdded)
        self._ttsRequested.connect(self._tts_worker.synthesize)
        self._tts_thread.start()

        self._wake_thread = QThread(self)
        self._wake_thread.setObjectName("WakeThread")
        self._wake_worker = WakeWordListener()
        self._wake_worker.moveToThread(self._wake_thread)
        self._wakeStart.connect(self._wake_worker.start)
        self._wakeStop.connect(self._wake_worker.stop)
        self._wake_worker.detected.connect(self._on_wake_detected)
        self._wake_worker.log.connect(self.logAdded)
        self._wake_worker.failed.connect(self._on_error)
        self._wake_thread.start()

        self._orchestrator = Orchestrator(api, parent=self)
        self._orchestrator.stageChanged.connect(self._on_stage)
        self._orchestrator.messageReady.connect(self._on_message)
        self._orchestrator.logLine.connect(self.logAdded)
        self._orchestrator.errorOccurred.connect(self._on_error)
        self._orchestrator.busyChanged.connect(self._on_busy)
        self._orchestrator.ttsRequested.connect(self._ttsRequested)

        self.logAdded.emit("controller: готов")


    @Property(str, notify=statusChanged)
    def status(self) -> str:
        return self._status

    @Property(bool, notify=busyChanged)
    def busy(self) -> bool:
        return self._busy

    @Property(bool, notify=listeningChanged)
    def listening(self) -> bool:
        return self._listening

    @Property(bool, notify=wakeActiveChanged)
    def wakeActive(self) -> bool:
        return self._wake_active

    @Property("QVariantList", notify=messagesChanged)
    def messages(self) -> list[dict[str, str]]:
        return self._messages

    @Property(str, notify=settingsChanged)
    def sttEngine(self) -> str:
        return self._settings["stt"]

    @Property(str, notify=settingsChanged)
    def ttsEngine(self) -> str:
        return self._settings["tts"]

    @Property(str, notify=settingsChanged)
    def llmModel(self) -> str:
        return self._settings["llm"]

    @Slot(str)
    def sendTextQuery(self, text: str) -> None:
        text = (text or "").strip()
        if not text:
            return
        if self._busy:
            self.logAdded.emit("controller: занят, запрос отклонён")
            return
        self.logAdded.emit(f"controller: запрос «{text}»")
        self._orchestrator.submit_text(text)

    @Slot()
    def cancelCurrent(self) -> None:
        self.logAdded.emit("controller: отмена")
        self._orchestrator.cancel()

    @Slot()
    def toggleWake(self) -> None:
        if self._wake_active:
            self._wakeStop.emit()
            self._wake_active = False
            self.wakeActiveChanged.emit()
            self._set_status("Фоновый режим выключен")
            self.logAdded.emit("controller: фоновый режим выключен")
        else:
            self._wake_active = True
            self.wakeActiveChanged.emit()
            self._wakeStart.emit()
            self._set_status("Жду «Слушай»...")
            self.logAdded.emit("controller: фоновый режим включён")

    def _on_wake_detected(self) -> None:
        if self._busy:
            self.logAdded.emit("controller: wake, но занят — игнорирую")
            return

        # Останавливаем фоновый слушатель, чтобы не ловить эхо от TTS
        self._wakeStop.emit()

        self.logAdded.emit("controller: wake-word сработал → пауза 0.5с → запись 7с")
        self._set_status("Слушаю команду...")
        self._listening = True
        self.listeningChanged.emit()

        # Пауза 0.5 сек, чтобы Vosk не захватил хвост «слушать»
        QTimer.singleShot(500, self._start_command_recording)

    def _start_command_recording(self) -> None:
        self._record_thread = _RecordThread(duration=7.0, parent=self)
        self._record_thread.finished_ok.connect(self._on_recorded)
        self._record_thread.failed.connect(self._on_record_failed)
        self._record_thread.start()

    def _on_recorded(self, path: str) -> None:
        self._listening = False
        self.listeningChanged.emit()
        self.logAdded.emit(f"controller: записано → {path}")
        self._orchestrator.submit_audio(path)

    def _on_record_failed(self, err: str) -> None:
        self._listening = False
        self.listeningChanged.emit()
        self._set_status("Ошибка записи")
        self.logAdded.emit(f"!!! запись: {err}")
        self.errorRaised.emit(f"Запись: {err}")

    @Slot(str, str)
    def setSetting(self, key: str, value: str) -> None:
        if key not in self._settings:
            return
        self._settings[key] = value
        self.settingsChanged.emit()
        self.logAdded.emit(f"controller: настройка {key} = {value}")


    def _on_stage(self, stage: str) -> None:
        self._set_status(_STAGE_LABELS.get(stage, stage))

    def _on_message(self, role: str, text: str) -> None:
        self._messages.append({"role": role, "text": text})
        self.messagesChanged.emit()

    def _on_busy(self, busy: bool) -> None:
        self._busy = busy
        self.busyChanged.emit()

        if busy:
            # Пока идёт обработка ваке выключен, чтобы не ловить эхо
            self._wakeStop.emit()
        else:
            # Пайплайн завершён включаем фоновый слушатель обратно
            if self._wake_active:
                self._wakeStart.emit()
                self._set_status("Жду «Слушай»...")

    def _on_error(self, msg: str) -> None:
        self._set_status(f"Ошибка: {msg}")
        self.errorRaised.emit(msg)
        self.logAdded.emit(f"!!! {msg}")

    def _set_status(self, s: str) -> None:
        if s == self._status:
            return
        self._status = s
        self.statusChanged.emit()

    def shutdown(self) -> None:
        self.logAdded.emit("controller: shutdown")
        self._wakeStop.emit()
        if self._record_thread and self._record_thread.isRunning():
            self._record_thread.quit()
            self._record_thread.wait(1000)
        self._tts_thread.quit()
        self._tts_thread.wait(3000)
        self._wake_thread.quit()
        self._wake_thread.wait(3000)
        self._orchestrator.shutdown()