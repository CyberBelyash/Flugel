from __future__ import annotations

import json
import logging
import mimetypes
import os
import re
import uuid
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit

from PySide6.QtCore import QObject, Property, QSettings, QTimer, QUrl, Signal, Slot
from PySide6.QtNetwork import (
    QHttpMultiPart,
    QHttpPart,
    QNetworkAccessManager,
    QNetworkRequest,
)

logger = logging.getLogger("flugel.desktop")
DEFAULT_LLM_MODEL = "nvidia/nemotron-3-ultra-550b-a55b:free"
DEFAULT_OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
DEFAULT_STT_MODEL_URL = "https://alphacephei.com/vosk/models/vosk-model-small-ru-0.22.zip"
DEFAULT_TTS_MODEL_URL = "https://models.silero.ai/models/tts/ru/v5_ru.pt"


def _chat_context_messages(messages: list[dict[str, Any]]) -> list[dict[str, str]]:
    context = [
        {"role": item["role"], "content": item["content"]}
        for item in messages
        if item.get("role") in {"user", "assistant"}
        and isinstance(item.get("content"), str)
    ]
    if messages and messages[-1].get("role") == "assistant" and context:
        for output in messages[-1].get("tool_outputs") or []:
            if not isinstance(output, dict) or output.get("function") != "document_crud":
                continue
            result = output.get("output")
            if isinstance(result, dict) and result.get("requires_confirmation"):
                arguments = output.get("arguments")
                arguments = arguments if isinstance(arguments, dict) else {}
                context[-1]["content"] += "\nОжидается подтверждение удаления документа. " + json.dumps(
                    {"path": arguments.get("path"),
                     "confirmation_token": result.get("confirmation_token")}, ensure_ascii=False
                )
    return context

def _voice_command_text(text: str) -> str:
    match = re.search(r"\bпоехали\b", text, re.IGNORECASE)
    if not match or len(text[:match.start()].split()) > 3:
        return ""
    return text[match.end():].lstrip(" ,.:;!?—-\n\t").strip()


class DesktopController(QObject):
    statusChanged = Signal()
    busyChanged = Signal()
    recordingChanged = Signal()
    messagesChanged = Signal()
    appsChanged = Signal()
    servicesChanged = Signal()
    documentsChanged = Signal()
    workspaceFilesChanged = Signal()
    voiceEnabledChanged = Signal()
    microphoneChanged = Signal()
    voiceStatusChanged = Signal()
    microphoneTestChanged = Signal()
    autoListenChanged = Signal()
    modelSettingsChanged = Signal()
    modelSettingsStatusChanged = Signal()
    settingsBusyChanged = Signal()
    logsChanged = Signal()
    startupCompleteChanged = Signal()
    startupLinesChanged = Signal()
    audioReady = Signal(str)
    transcriptionReady = Signal(str)
    errorRaised = Signal(str)
    appLaunchResult = Signal(str, bool)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._base_url = os.getenv("FLUGEL_DESKTOP_API_URL", "http://127.0.0.1:8100").rstrip("/")
        self._network = QNetworkAccessManager(self)
        self._settings = QSettings("Flugel", "Flugel")
        self._status = "Подключение к сервисам…"
        self._busy = False
        self._recording = False
        self._voice_enabled = self._settings.value("voiceEnabled", False, type=bool)
        self._llm_model = str(self._settings.value("llmModel", DEFAULT_LLM_MODEL))
        self._is_local_model = self._settings.value("isLocalModel", False, type=bool)
        self._ollama_base_url = str(
            self._settings.value("ollamaBaseUrl", DEFAULT_OLLAMA_BASE_URL)
        )
        self._stt_model_url = str(
            self._settings.value("sttModelUrl", DEFAULT_STT_MODEL_URL)
        )
        self._tts_model_url = str(
            self._settings.value("ttsModelUrl", DEFAULT_TTS_MODEL_URL)
        )
        self._model_settings_status = "Модели настроены"
        self._settings_busy = False
        self._logs = ""
        self._logs_message = "Загрузка журнала…"
        self._logs_available = False
        self._startup_complete = False
        self._startup_lines: list[str] = []
        self._startup_logs_loaded = False
        self._messages: list[dict[str, Any]] = []
        self._apps: list[dict[str, Any]] = []
        self._services: dict[str, bool] = {}
        self._documents: list[dict[str, Any]] = []
        self._workspace_files: list[dict[str, Any]] = []
        self._session_id = str(uuid.uuid4())
        self._conversation_title = "Новый чат"
        self._voice_listener = None
        self._microphone_index = int(self._settings.value("microphoneIndex", -1, type=int))
        self._microphones = [{"index": -1, "name": "По умолчанию"}]
        self._playback_active = False
        self._auto_listen = self._settings.value("listenOnStartup", True, type=bool)
        self._voice_status = ""
        self._microphone_test = None
        self._microphone_level = 0.0
        self._microphone_test_status = ""
        self._pending_audio: list[bytes] = []
        self._pending_files: list[tuple[bytes, str, bool]] = []
        self._transcribing = False
        self._voice_queue: list[str] = []
        self._load_conversation()

        self._health_timer = QTimer(self)
        self._health_timer.setInterval(15000)
        self._health_timer.timeout.connect(self.refreshHealth)
        self._health_timer.start()
        self._startup_timer = QTimer(self)
        self._startup_timer.setInterval(1000)
        self._startup_timer.timeout.connect(self._check_startup)
        self._startup_timer.start()
        QTimer.singleShot(0, self.refreshHealth)
        QTimer.singleShot(0, self._check_startup)

    @Property(str, notify=statusChanged)
    def status(self) -> str:
        return self._status

    @Property(bool, notify=busyChanged)
    def busy(self) -> bool:
        return self._busy

    @Property(bool, notify=recordingChanged)
    def recording(self) -> bool:
        return self._recording

    @Property(bool, notify=voiceEnabledChanged)
    def voiceEnabled(self) -> bool:
        return self._voice_enabled

    @Property("QVariantList", notify=microphoneChanged)
    def microphoneDevices(self):
        return self._microphones

    @Property(int, notify=microphoneChanged)
    def microphoneIndex(self):
        return self._microphone_index

    @Property(bool, notify=autoListenChanged)
    def listenOnStartup(self):
        return self._auto_listen

    @Slot(bool)
    def setListenOnStartup(self, enabled):
        self._auto_listen = enabled
        self._settings.setValue("listenOnStartup", enabled)
        self.autoListenChanged.emit()

    @Property(str, notify=voiceStatusChanged)
    def voiceStatus(self):
        return self._voice_status

    @Property(bool, notify=microphoneTestChanged)
    def microphoneTesting(self):
        return self._microphone_test is not None

    @Property(float, notify=microphoneTestChanged)
    def microphoneLevel(self):
        return self._microphone_level

    @Property(str, notify=microphoneTestChanged)
    def microphoneTestStatus(self):
        return self._microphone_test_status

    @Slot()
    def testMicrophone(self):
        if self._recording or self._microphone_test is not None:
            return
        from api.voice_listener import MicrophoneTest

        device = None if self._microphone_index < 0 else self._microphone_index
        worker = MicrophoneTest(device=device, parent=self)
        self._microphone_test = worker
        self._microphone_level = 0.0
        self._microphone_test_status = "Говорите в микрофон в течение 4 секунд…"
        worker.level.connect(self._on_microphone_level)
        worker.result.connect(self._on_microphone_test_result)
        worker.finished.connect(self._on_microphone_test_finished)
        self.microphoneTestChanged.emit()
        worker.start()

    @Slot(float)
    def _on_microphone_level(self, level):
        self._microphone_level = level
        self.microphoneTestChanged.emit()

    @Slot(str)
    def _on_microphone_test_result(self, message):
        self._microphone_test_status = message
        self.microphoneTestChanged.emit()

    @Slot()
    def _on_microphone_test_finished(self):
        worker = self._microphone_test
        self._microphone_test = None
        self._microphone_level = 0.0
        if worker:
            worker.deleteLater()
        self.microphoneTestChanged.emit()

    @Slot()
    def refreshMicrophones(self):
        devices = [{"index": -1, "name": "По умолчанию"}]
        try:
            import sounddevice as sd
            hosts = sd.query_hostapis()
            for index, device in enumerate(sd.query_devices()):
                if device["max_input_channels"] > 0:
                    devices.append({
                        "index": index,
                        "name": f'{device["name"]} · {hosts[device["hostapi"]]["name"]}',
                    })
        except Exception:
            logger.exception("Could not enumerate microphones")
        self._microphones = devices
        if not any(d["index"] == self._microphone_index for d in devices):
            self._microphone_index = -1
        self.microphoneChanged.emit()

    @Slot(int)
    def setMicrophone(self, index):
        if self._recording or self._microphone_test is not None or not any(d["index"] == index for d in self._microphones):
            return
        self._microphone_index = index
        self._settings.setValue("microphoneIndex", index)
        self.microphoneChanged.emit()

    @Slot(bool)
    def setPlaybackActive(self, active):
        self._playback_active = active
        if self._voice_listener:
            self._voice_listener.set_paused(active)

    @Property(str, notify=modelSettingsChanged)
    def llmModel(self) -> str:
        return self._llm_model

    @Property(bool, notify=modelSettingsChanged)
    def isLocalModel(self) -> bool:
        return self._is_local_model

    @Property(str, notify=modelSettingsChanged)
    def ollamaBaseUrl(self) -> str:
        return self._ollama_base_url

    @Property(str, notify=modelSettingsChanged)
    def sttModelUrl(self) -> str:
        return self._stt_model_url

    @Property(str, notify=modelSettingsChanged)
    def ttsModelUrl(self) -> str:
        return self._tts_model_url

    @Property(str, notify=modelSettingsStatusChanged)
    def modelSettingsStatus(self) -> str:
        return self._model_settings_status

    @Property(bool, notify=settingsBusyChanged)
    def settingsBusy(self) -> bool:
        return self._settings_busy

    @Property(str, notify=logsChanged)
    def logs(self) -> str:
        return self._logs

    @Property(str, notify=logsChanged)
    def logsMessage(self) -> str:
        return self._logs_message

    @Property(bool, notify=logsChanged)
    def logsAvailable(self) -> bool:
        return self._logs_available

    @Property(bool, notify=startupCompleteChanged)
    def startupComplete(self) -> bool:
        return self._startup_complete

    @Property("QVariantList", notify=startupLinesChanged)
    def startupLines(self) -> list[str]:
        return self._startup_lines

    @Property("QVariantList", notify=messagesChanged)
    def messages(self) -> list[dict[str, Any]]:
        return self._messages

    @Property("QVariantList", notify=appsChanged)
    def apps(self) -> list[dict[str, Any]]:
        return self._apps

    @Property("QVariantMap", notify=servicesChanged)
    def services(self) -> dict[str, bool]:
        return self._services

    @Property("QVariantList", notify=documentsChanged)
    def documents(self) -> list[dict[str, Any]]:
        return self._documents

    @Property("QVariantList", notify=workspaceFilesChanged)
    def workspaceFiles(self) -> list[dict[str, Any]]:
        return self._workspace_files

    @Property(str, constant=True)
    def apiBaseUrl(self) -> str:
        return self._base_url

    @Slot(str)
    def _set_status(self, message: str) -> None:
        self._status = message
        self.statusChanged.emit()

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.busyChanged.emit()

    def _set_settings_busy(self, busy: bool) -> None:
        self._settings_busy = busy
        self.settingsBusyChanged.emit()

    def _set_model_settings_status(self, message: str) -> None:
        self._model_settings_status = message
        self.modelSettingsStatusChanged.emit()

    def _consider_startup_complete(self) -> None:
        required = {
            "router",
            "executor",
            "llm",
            "logs_cache",
            "files_internet",
            "stt",
            "tts",
        }
        if (
            self._startup_complete
            or not self._startup_logs_loaded
            or not required
            or not all(self._services.get(name) is True for name in required)
        ):
            return
        self._startup_complete = True
        self._startup_timer.stop()
        self.startupCompleteChanged.emit()
        if self._auto_listen:
            QTimer.singleShot(0, self.startRecording)
        QTimer.singleShot(0, self.loadApps)
        if self._settings.contains("sttModelUrl") or self._settings.contains("ttsModelUrl"):
            QTimer.singleShot(500, self._apply_saved_speech_models)

    def _request(
        self,
        path: str,
        *,
        method: str = "GET",
        payload: dict[str, Any] | None = None,
        upload: tuple[str, bytes] | None = None,
        callback: Callable[[dict[str, Any] | None, str | None], None],
    ) -> None:
        request = QNetworkRequest(QUrl(f"{self._base_url}{path}"))
        request.setAttribute(
            QNetworkRequest.Attribute.CacheLoadControlAttribute,
            QNetworkRequest.CacheLoadControl.AlwaysNetwork,
        )
        multipart = None
        if upload:
            filename, content = upload
            multipart = QHttpMultiPart(QHttpMultiPart.ContentType.FormDataType, self)
            part = QHttpPart()
            mime_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
            safe_filename = (
                Path(filename).name
                .replace('"', "_")
                .replace("\r", "_")
                .replace("\n", "_")
            )
            part.setHeader(
                QNetworkRequest.KnownHeaders.ContentDispositionHeader,
                f'form-data; name="file"; filename="{safe_filename}"',
            )
            part.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader, mime_type)
            part.setBody(content)
            multipart.append(part)
            reply = self._network.post(request, multipart)
            multipart.setParent(reply)
        elif method == "POST":
            request.setHeader(
                QNetworkRequest.KnownHeaders.ContentTypeHeader,
                "application/json",
            )
            body = json.dumps(payload or {}, ensure_ascii=False).encode("utf-8")
            reply = self._network.post(request, body)
        else:
            reply = self._network.get(request)

        def finish() -> None:
            status_code = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
            network_error = reply.errorString()
            raw = bytes(reply.readAll())
            reply.deleteLater()
            if status_code is None:
                callback(None, network_error or "Нет связи с API")
                return
            if status_code >= 400:
                try:
                    error_data = json.loads(raw.decode("utf-8")) if raw else {}
                except (UnicodeDecodeError, json.JSONDecodeError):
                    error_data = {}
                callback(None, str(error_data.get("detail") or f"HTTP {status_code or 'error'}"))
                return
            if not raw:
                callback({}, None)
                return
            try:
                data = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                callback(None, "Сервис вернул некорректный ответ")
                return
            if not isinstance(data, dict):
                callback(None, "Сервис вернул неожиданный формат ответа")
                return
            callback(data, None)

        reply.finished.connect(finish)

    @Slot()
    def refreshHealth(self) -> None:
        def completed(data: dict[str, Any] | None, error: str | None) -> None:
            if error or data is None:
                self._services = {}
                self._set_status("Нет связи с API")
            else:
                self._services = {
                    str(name): bool(online)
                    for name, online in data.get("services", {}).items()
                }
                online_count = sum(self._services.values())
                self._set_status(
                    "Все системы онлайн"
                    if online_count == len(self._services) and online_count > 0
                    else f"{online_count} из {len(self._services)} сервисов доступны"
                )
            self.servicesChanged.emit()
            self._consider_startup_complete()

        self._request("/api/health", callback=completed)

    @Slot()
    def _check_startup(self) -> None:
        if self._startup_complete:
            self._startup_timer.stop()
            return
        self.loadStartupLogs()
        self.refreshHealth()

    @Slot()
    def loadStartupLogs(self) -> None:
        def completed(data: dict[str, Any] | None, error: str | None) -> None:
            if error or data is None:
                return
            services = data.get("services", [])
            startup_lines: list[str] = []
            for item in services:
                if not isinstance(item, dict):
                    continue
                name = item.get("name")
                lines = item.get("lines", [])
                startup_lines.append(f"[{name}]")
                startup_lines.extend(
                    line for line in lines if isinstance(line, str)
                )
            self._startup_lines = startup_lines
            self._startup_logs_loaded = True
            self.startupLinesChanged.emit()
            self._consider_startup_complete()

        self._request("/api/startup/logs", callback=completed)

    @Slot()
    def loadLogs(self) -> None:
        def completed(data: dict[str, Any] | None, error: str | None) -> None:
            if error or data is None:
                self._logs_available = False
                self._logs = ""
                self._logs_message = error or "Не удалось загрузить журнал"
            else:
                lines = data.get("lines", [])
                self._logs = "\n".join(
                    line for line in lines if isinstance(line, str)
                ) if isinstance(lines, list) else ""
                self._logs_available = bool(data.get("available"))
                self._logs_message = str(data.get("message") or "")
            self.logsChanged.emit()

        self._request("/api/logs?limit=500", callback=completed)

    @Slot()
    def loadApps(self) -> None:
        def completed(data: dict[str, Any] | None, error: str | None) -> None:
            if error or data is None:
                self._set_status(error or "Не удалось загрузить приложения")
                return
            apps = data.get("apps", [])
            self._apps = [item for item in apps if isinstance(item, dict)]
            self.appsChanged.emit()

        self._request("/api/apps", callback=completed)

    @Slot()
    def loadDocuments(self) -> None:
        def completed(data: dict[str, Any] | None, error: str | None) -> None:
            if error or data is None:
                self._set_status(error or "Не удалось загрузить базу документов")
                self._documents = []
                self._workspace_files = []
            else:
                points = data.get("points", [])
                self._documents = [item for item in points if isinstance(item, dict)]
                files = data.get("files", [])
                self._workspace_files = [
                    item for item in files if isinstance(item, dict)
                ]
            self.documentsChanged.emit()
            self.workspaceFilesChanged.emit()

        self._request("/api/documents/points", callback=completed)

    @Slot(str, bool)
    def sendMessage(self, text: str, audio_response: bool = False) -> None:
        message = (text or "").strip()
        if not message or self._busy:
            return
        pending = _chat_context_messages(self._messages)
        pending.append({"role": "user", "content": message})
        self._messages.append({"role": "user", "content": message})
        self.messagesChanged.emit()
        self._set_busy(True)
        self._set_status("Flugel формирует ответ…")

        def completed(data: dict[str, Any] | None, error: str | None) -> None:
            if error or data is None:
                self._messages.append({"role": "error", "content": error or "Запрос не выполнен"})
                self.messagesChanged.emit()
                self._set_status(error or "Не удалось получить ответ")
                self.errorRaised.emit(error or "Не удалось получить ответ")
            else:
                reply = data.get("reply")
                if not isinstance(reply, str) or not reply:
                    self._messages.append({"role": "error", "content": "Ассистент вернул пустой ответ"})
                    self._set_status("Ассистент вернул пустой ответ")
                else:
                    tool_outputs = data.get("tool_outputs", [])
                    self._messages.append({
                        "role": "assistant",
                        "content": reply,
                        "tool_outputs": (
                            [item for item in tool_outputs if isinstance(item, dict)]
                            if isinstance(tool_outputs, list)
                            else []
                        ),
                    })
                    if len(pending) == 1:
                        self._conversation_title = message[:120]
                    audio_url = data.get("audio_url")
                    if isinstance(audio_url, str):
                        self.audioReady.emit(f"{self._base_url}{audio_url}")
                    if data.get("audio_error"):
                        self._set_status(str(data["audio_error"]))
                    else:
                        self._set_status("Готов принимать запросы")
                self.messagesChanged.emit()
                self._save_conversation()
            self._set_busy(False)
            self._flush_voice_queue()

        self._request(
            "/api/chat",
            method="POST",
            payload={
                "messages": pending[-40:],
                "audio_response": bool(audio_response or self._voice_enabled),
                "model": self._llm_model,
                "is_local_model": self._is_local_model,
                "ollama_base_url": self._ollama_base_url,
            },
            callback=completed,
        )

    @Slot()
    def newChat(self) -> None:
        if self._busy:
            return
        archived_messages = [
            {
                "role": item["role"],
                "content": item["content"],
                **(
                    {"tool_outputs": item["tool_outputs"]}
                    if item.get("role") == "assistant"
                    and isinstance(item.get("tool_outputs"), list)
                    else {}
                ),
            }
            for item in self._messages
            if item.get("role") in {"user", "assistant"}
        ]
        if not archived_messages:
            self._reset_conversation()
            return
        self._set_busy(True)
        self._set_status("Сохраняю предыдущий чат…")

        def completed(data: dict[str, Any] | None, error: str | None) -> None:
            self._set_busy(False)
            if error or data is None:
                self._set_status(error or "Не удалось сохранить чат")
                self.errorRaised.emit(error or "Не удалось сохранить чат")
                return
            self._reset_conversation()
            self._set_status(
                "Чат сохранён в кэш и память"
                if data.get("vector_db_saved")
                else "Чат сохранён в кэш; vector DB недоступна"
            )

        self._request(
            "/api/chats/archive",
            method="POST",
            payload={
                "session_id": self._session_id,
                "title": self._conversation_title,
                "messages": archived_messages,
            },
            callback=completed,
        )

    def _reset_conversation(self) -> None:
        self._session_id = str(uuid.uuid4())
        self._conversation_title = "Новый чат"
        self._messages = []
        self._settings.remove("conversation")
        self.messagesChanged.emit()

    @Slot(bool)
    def setVoiceEnabled(self, enabled: bool) -> None:
        self._voice_enabled = enabled
        self._settings.setValue("voiceEnabled", enabled)
        self.voiceEnabledChanged.emit()

    @Slot(str, bool, str, str, str)
    def applyModelSettings(
        self,
        llm_model: str,
        is_local_model: bool,
        ollama_base_url: str,
        stt_model_url: str,
        tts_model_url: str,
    ) -> None:
        llm_model = llm_model.strip()
        ollama_base_url = ollama_base_url.strip()
        stt_model_url = stt_model_url.strip()
        tts_model_url = tts_model_url.strip()
        if not re.fullmatch(r"[A-Za-z0-9._:/-]{1,128}", llm_model):
            self._set_model_settings_status("Укажите корректный идентификатор LLM-модели")
            return
        if not self._is_http_url(ollama_base_url):
            self._set_model_settings_status("Укажите корректный URL локального Ollama-сервера")
            return
        if (
            len(stt_model_url) > 2048
            or len(tts_model_url) > 2048
            or not self._is_http_url(stt_model_url)
            or not self._is_http_url(tts_model_url)
        ):
            self._set_model_settings_status("Для STT и TTS нужны корректные HTTP(S) URL моделей")
            return

        self._llm_model = llm_model
        self._is_local_model = is_local_model
        self._ollama_base_url = ollama_base_url.rstrip("/")
        self._settings.setValue("llmModel", llm_model)
        self._settings.setValue("isLocalModel", is_local_model)
        self._settings.setValue("ollamaBaseUrl", self._ollama_base_url)
        self._settings.sync()
        self.modelSettingsChanged.emit()
        self._send_speech_model_settings(stt_model_url, tts_model_url)

    @staticmethod
    def _is_http_url(value: str) -> bool:
        parsed = urlsplit(value)
        return parsed.scheme in {"http", "https"} and bool(parsed.netloc)

    def _apply_saved_speech_models(self) -> None:
        self._send_speech_model_settings(self._stt_model_url, self._tts_model_url)

    def _send_speech_model_settings(self, stt_model_url: str, tts_model_url: str) -> None:
        self._set_settings_busy(True)
        self._set_model_settings_status("Загружаю и применяю речевые модели…")

        def completed(data: dict[str, Any] | None, error: str | None) -> None:
            self._set_settings_busy(False)
            if error or data is None:
                message = error or "Не удалось применить речевые модели"
                self._set_model_settings_status(message)
                self._set_status(message)
                self.errorRaised.emit(message)
                return
            self._stt_model_url = stt_model_url
            self._tts_model_url = tts_model_url
            self._settings.setValue("sttModelUrl", stt_model_url)
            self._settings.setValue("ttsModelUrl", tts_model_url)
            self._settings.sync()
            self.modelSettingsChanged.emit()
            self._set_model_settings_status("Модели применены и сохранены")

        self._request(
            "/api/settings/models",
            method="POST",
            payload={
                "stt_model_url": stt_model_url,
                "tts_model_url": tts_model_url,
            },
            callback=completed,
        )

    @Slot(str)
    def launchApp(self, name: str) -> None:
        self._set_status(f"Запускаю {name}…")

        def completed(data: dict[str, Any] | None, error: str | None) -> None:
            if error or data is None:
                message = error or "Не удалось запустить приложение"
                self._set_status(message)
                self.appLaunchResult.emit(message, False)
                self.errorRaised.emit(message)
                return
            message = f'{data.get("application", name)} запущено · PID {data.get("pid", "—")}'
            self._set_status(message)
            self.appLaunchResult.emit(message, True)

        self._request(
            "/api/execute",
            method="POST",
            payload={"app_name": name},
            callback=completed,
        )

    @Slot()
    def startRecording(self) -> None:
        if self._recording or self._voice_listener is not None or self._microphone_test is not None:
            return
        from api.voice_listener import VoiceListener

        device = None if self._microphone_index < 0 else self._microphone_index
        listener = VoiceListener(device=device, parent=self)
        listener.set_paused(self._playback_active)
        listener.status.connect(self._on_voice_status)
        listener.commandReady.connect(self._on_voice_command)
        listener.finished.connect(self._voice_listener_finished)
        self._voice_listener = listener
        self._recording = True
        self.recordingChanged.emit()
        self._on_voice_status("Запускаю микрофон…")
        listener.start()

    @Slot(str)
    def _on_voice_status(self, message):
        if not self._recording:
            return
        self._voice_status = message
        self.voiceStatusChanged.emit()
        self._set_status(message)

    @Slot()
    def stopRecording(self) -> None:
        if not self._recording:
            return
        self._recording = False
        self.recordingChanged.emit()
        self._voice_status = ""
        self.voiceStatusChanged.emit()
        if self._voice_listener:
            self._voice_listener.request_stop()
        self._set_status("Останавливаю микрофон…")

    @Slot()
    def _voice_listener_finished(self):
        listener = self._voice_listener
        self._voice_listener = None
        if listener:
            listener.deleteLater()
        self._recording = False
        self.recordingChanged.emit()
        if self._status == "Останавливаю микрофон…":
            self._set_status("Микрофон остановлен")

    @Slot(object)
    def _on_voice_command(self, content):
        if len(self._pending_audio) >= 8:
            self._set_status("Очередь голосовых команд заполнена")
            return
        self._pending_audio.append(content)
        self._drain_voice_audio()

    def _drain_voice_audio(self):
        if self._transcribing:
            return
        if self._pending_files:
            content, filename, auto_send = self._pending_files.pop(0)
            self._transcribe_audio(content, filename, auto_send=auto_send, wake_word=False)
            return
        if not self._pending_audio:
            return
        self._transcribe_audio(self._pending_audio.pop(0), "command.wav",
                               auto_send=True, wake_word=True)

    @Slot(str)
    def transcribeFile(self, path: str) -> None:
        self._transcribe_file(path, auto_send=True)

    def _transcribe_file(self, path: str, *, auto_send: bool) -> None:
        if len(self._pending_files) >= 8:
            self.errorRaised.emit("Очередь аудиофайлов заполнена")
            return
        audio_path = Path(QUrl(path).toLocalFile() if path.startswith("file:") else path)
        if not audio_path.is_file():
            self.errorRaised.emit("Аудиофайл не найден")
            return
        if audio_path.suffix.casefold() not in {".mp3", ".wav"}:
            self.errorRaised.emit("Поддерживаются только файлы WAV и MP3")
            return
        try:
            if audio_path.stat().st_size > 15 * 1024 * 1024:
                self.errorRaised.emit("Аудиофайл превышает 15 МБ")
                return
            content = audio_path.read_bytes()
        except OSError as exc:
            self.errorRaised.emit(f"Не удалось прочитать аудиофайл: {exc}")
            return
        if not content or len(content) > 15 * 1024 * 1024:
            self.errorRaised.emit("Аудиофайл пуст или превышает 15 МБ")
            return
        # Attached files are transcribed in full without a wake word.
        self._pending_files.append((content, audio_path.name, auto_send))
        if self._transcribing:
            self._set_status("Аудиофайл ожидает распознавания")
        self._drain_voice_audio()

    def _transcribe_audio(self, content: bytes, filename: str, *, auto_send: bool,
                          wake_word: bool) -> None:
        self._transcribing = True
        self._set_status("Распознаю речь…")

        def completed(data: dict[str, Any] | None, error: str | None) -> None:
            self._transcribing = False
            if error or data is None:
                self._set_status(error or "Не удалось распознать речь")
                self.errorRaised.emit(error or "Не удалось распознать речь")
            else:
                text = data.get("text")
                if isinstance(text, str) and wake_word:
                    text = _voice_command_text(text)
                if not isinstance(text, str) or not text.strip():
                    self._set_status("В аудио не распознана речь")
                    if not wake_word:
                        self.errorRaised.emit("В аудио не распознана речь")
                elif auto_send:
                    self._set_status("Речь распознана")
                    self._send_voice_message(text.strip())
                else:
                    self._set_status("Речь распознана")
                    self.transcriptionReady.emit(text.strip())
            QTimer.singleShot(0, self._drain_voice_audio)

        self._request(
            "/api/transcribe",
            method="POST",
            upload=(filename, content),
            callback=completed,
        )

    def _send_voice_message(self, text: str) -> None:
        if self._busy:
            self._voice_queue.append(text)
            self._set_status("Речь распознана; ответ ожидается")
            return
        self.sendMessage(text, True)

    def _flush_voice_queue(self) -> None:
        if self._busy or not self._voice_queue:
            return
        text = self._voice_queue.pop(0)
        self.sendMessage(text, True)

    def _load_conversation(self) -> None:
        raw = self._settings.value("conversation", "")
        if not raw:
            return
        try:
            conversation = json.loads(str(raw))
            messages = conversation.get("messages", [])
            if not isinstance(messages, list):
                raise ValueError("messages must be a list")
            self._messages = [
                {
                    "role": item["role"],
                    "content": item["content"],
                    "tool_outputs": [
                        output
                        for output in item.get("tool_outputs", [])
                        if isinstance(output, dict)
                    ] if isinstance(item.get("tool_outputs", []), list) else [],
                }
                for item in messages
                if isinstance(item, dict)
                and item.get("role") in {"user", "assistant"}
                and isinstance(item.get("content"), str)
            ]
            self._session_id = str(conversation.get("session_id") or self._session_id)
            self._conversation_title = str(conversation.get("title") or self._conversation_title)
        except (json.JSONDecodeError, TypeError, ValueError, KeyError):
            logger.warning("Ignoring invalid saved conversation")
            self._settings.remove("conversation")

    def _save_conversation(self) -> None:
        value = {
            "session_id": self._session_id,
            "title": self._conversation_title,
            "messages": [
                {
                    "role": item["role"],
                    "content": item["content"],
                    **(
                        {"tool_outputs": item["tool_outputs"]}
                        if isinstance(item.get("tool_outputs"), list)
                        else {}
                    ),
                }
                for item in self._messages
                if item.get("role") in {"user", "assistant"}
            ],
        }
        self._settings.setValue("conversation", json.dumps(value, ensure_ascii=False))

    def shutdown(self) -> None:
        if self._microphone_test:
            self._microphone_test.request_stop()
            self._microphone_test.wait()
        if self._voice_listener:
            self._voice_listener.request_stop()
            self._voice_listener.wait()
