# core/orchestrator.py
from __future__ import annotations

import asyncio
import logging
import time
import traceback
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from PySide6.QtCore import QObject, QThread, Signal, Slot

from core.schemas import OperationResult, RoutingDecision

log = logging.getLogger("orchestrator")

SYSTEM_PROMPT = (
    #todo
)

DANGEROUS_ACTIONS = {
    "file_crud_delete",
    "file_crud_move",
    "app_launch",
}

CONFIDENCE_THRESHOLD = 0.6

TIMEOUT_STT = 30.0
TIMEOUT_TOOL = 20.0
TIMEOUT_LLM = 90.0


class Stage(str, Enum):
    IDLE = "idle"
    STT = "stt"
    ROUTE = "route"
    TOOL = "tool"
    LLM = "llm"
    TTS = "tts"
    DONE = "done"
    ERROR = "error"


@dataclass
class PipelineResult:
    user_text: str = ""
    assistant_text: str = ""
    audio_path: str | None = None
    decision: RoutingDecision | None = None
    tool_result: dict[str, Any] | None = None
    error: str | None = None
    timings: dict[str, float] = field(default_factory=dict)


class OrchestratorWorker(QObject):
    stageChanged = Signal(str)
    messageReady = Signal(str, str)
    logLine      = Signal(str)
    errorOccurred = Signal(str)
    taskDone     = Signal()
    taskStarted  = Signal()

    # Сигналы для постановки задач в очередь потока
    requestText  = Signal(str)
    requestAudio = Signal(str)

    # Сигнал для TTS (уходит в контроллер, где живёт TTSWorker)
    ttsRequested = Signal(str)

    def __init__(self, api, parent: QObject | None = None):
        super().__init__(parent)
        self._api = api
        self._cancel_requested = False

        self.requestText.connect(self.handle_text)
        self.requestAudio.connect(self.handle_audio)

    @Slot(str)
    def handle_text(self, text: str) -> None:
        self._run_pipeline(text=text, audio_path=None)

    @Slot(str)
    def handle_audio(self, audio_path: str) -> None:
        self._run_pipeline(text=None, audio_path=audio_path)

    @Slot()
    def cancel(self) -> None:
        self._cancel_requested = True
        self.logLine.emit("отмена запрошена")

    def _run_pipeline(self, text: str | None, audio_path: str | None) -> None:
        self._cancel_requested = False
        self.taskStarted.emit()
        started = time.time()
        result = PipelineResult()

        loop = asyncio.new_event_loop()
        try:
            asyncio.set_event_loop(loop)
            loop.run_until_complete(
                self._pipeline_async(text, audio_path, result)
            )
        except asyncio.CancelledError:
            result.error = "cancelled"
            self.logLine.emit("пайплайн отменён")
        except Exception as e:
            result.error = f"{type(e).__name__}: {e}"
            tb = traceback.format_exc()
            log.exception("pipeline failed")
            self.logLine.emit(f"!!! {result.error}")
            self.logLine.emit(tb)
            self.errorOccurred.emit(str(e))
        finally:
            try:
                pending = asyncio.all_tasks(loop)
                for t in pending:
                    t.cancel()
                if pending:
                    loop.run_until_complete(
                        asyncio.gather(*pending, return_exceptions=True)
                    )
            except Exception:
                pass
            loop.close()
            asyncio.set_event_loop(None)

        total = time.time() - started
        self.logLine.emit(
            f"пайплайн завершён за {total:.2f}с "
            f"({', '.join(f'{k}={v:.2f}s' for k, v in result.timings.items())})"
        )
        self.stageChanged.emit(Stage.DONE.value)
        self.taskDone.emit()

    async def _pipeline_async(
        self,
        text: str | None,
        audio_path: str | None,
        result: PipelineResult,
    ) -> None:
        if audio_path is not None:
            self._check_cancel()
            self._set_stage(Stage.STT)
            t0 = time.time()
            self.logLine.emit(f"STT: {audio_path}")

            stt = await asyncio.wait_for(
                self._api.transcribe(audio_path),
                timeout=TIMEOUT_STT,
            )
            result.timings["stt"] = time.time() - t0

            text = (stt.get("text") or "").strip()
            if not text:
                self.logLine.emit("STT: пустой результат")
                self.errorOccurred.emit("Не расслышал")
                return

            self.logLine.emit(f"STT: «{text}»")
            result.user_text = text
            self.messageReady.emit("user", text)

        elif text is not None:
            result.user_text = text
            self.messageReady.emit("user", text)
        else:
            raise ValueError("pipeline: нужен text или audio_path")

        self._check_cancel()
        self._set_stage(Stage.ROUTE)
        t0 = time.time()

        decision: RoutingDecision = self._api.route(result.user_text)
        result.decision = decision
        result.timings["route"] = time.time() - t0

        self.logLine.emit(
            f"route: {decision.action} "
            f"conf={decision.confidence:.2f} "
            f"src={decision.source} "
            f"params={decision.params}"
        )

        if (
            decision.action in DANGEROUS_ACTIONS
            and decision.confidence < CONFIDENCE_THRESHOLD
        ):
            self.logLine.emit(
                f"route: {decision.action} отклонён — "
                f"низкая уверенность ({decision.confidence:.2f})"
            )
            self.errorOccurred.emit(
                "Не уверен, что понял. Уточните запрос."
            )
            return

        if decision.action not in ("unknown", "llm", "chat"):
            self._check_cancel()
            self._set_stage(Stage.TOOL)
            t0 = time.time()

            try:
                tool_result = await asyncio.wait_for(
                    self._api.run_tool(decision.action, decision.params),
                    timeout=TIMEOUT_TOOL,
                )
            except asyncio.TimeoutError:
                result.error = f"tool {decision.action} timeout"
                self.logLine.emit(result.error)
                tool_result = OperationResult(
                    success=False,
                    operation=decision.action,
                    error="timeout",
                ).model_dump()

            result.tool_result = tool_result
            result.timings["tool"] = time.time() - t0

            self.logLine.emit(
                f"tool {decision.action}: "
                f"ok={tool_result.get('success')} "
                f"err={tool_result.get('error')}"
            )

            if tool_result.get("requires_confirmation"):
                token = tool_result.get("confirmation_token")
                self.logLine.emit(
                    f"требуется подтверждение (token={token})"
                )
                self.messageReady.emit(
                    "assistant",
                    tool_result.get("data", {}).get(
                        "message", "Требуется подтверждение"
                    ),
                )
                return

        self._check_cancel()
        self._set_stage(Stage.LLM)
        t0 = time.time()

        llm_user_prompt = result.user_text
        if result.tool_result is not None:
            llm_user_prompt = (
                f"Пользователь: {result.user_text}\n"
                f"Результат действия ({decision.action}): "
                f"{result.tool_result}"
            )


        llm = {"content": f"Я услышал: «{result.user_text}». Голос работает."}

        # llm = await asyncio.wait_for(
        #     self._api.llm_reply(SYSTEM_PROMPT, llm_user_prompt),
        #     timeout=TIMEOUT_LLM,
        # )

        result.timings["llm"] = time.time() - t0

        reply = (llm.get("content") or "").strip()
        if not reply:
            reply = "Не смог сформулировать ответ."
        result.assistant_text = reply

        self.logLine.emit(f"LLM: «{reply[:80]}»")
        self.messageReady.emit("assistant", reply)

        self._check_cancel()
        self._set_stage(Stage.TTS)
        t0 = time.time()

        # Отправляем текст в контроллер TTSWorker
        self.ttsRequested.emit(reply)
        result.timings["tts_dispatch"] = time.time() - t0

    def _set_stage(self, stage: Stage) -> None:
        self.stageChanged.emit(stage.value)

    def _check_cancel(self) -> None:
        if self._cancel_requested:
            raise asyncio.CancelledError()


class Orchestrator(QObject):
    stageChanged  = Signal(str)
    messageReady  = Signal(str, str)
    logLine       = Signal(str)
    errorOccurred = Signal(str)
    busyChanged   = Signal(bool)
    ttsRequested  = Signal(str)

    def __init__(self, api, parent: QObject | None = None):
        super().__init__(parent)
        self._api = api

        self._thread = QThread(self)
        self._thread.setObjectName("OrchestratorThread")

        self._worker = OrchestratorWorker(api)
        self._worker.moveToThread(self._thread)

        self._worker.stageChanged.connect(self.stageChanged)
        self._worker.messageReady.connect(self.messageReady)
        self._worker.logLine.connect(self.logLine)
        self._worker.errorOccurred.connect(self.errorOccurred)
        self._worker.taskStarted.connect(lambda: self.busyChanged.emit(True))
        self._worker.taskDone.connect(lambda: self.busyChanged.emit(False))
        self._worker.ttsRequested.connect(self.ttsRequested)

        self._thread.start()

    @Slot(str)
    def submit_text(self, text: str) -> None:
        if not text or not text.strip():
            return
        self._worker.requestText.emit(text)

    @Slot(str)
    def submit_audio(self, audio_path: str) -> None:
        if not audio_path:
            return
        self._worker.requestAudio.emit(audio_path)

    @Slot()
    def cancel(self) -> None:
        self._worker.cancel()

    def shutdown(self, timeout_ms: int = 5000) -> None:
        log.info("orchestrator shutdown...")
        self._thread.quit()
        if not self._thread.wait(timeout_ms):
            log.warning("orchestrator thread did not stop in %d ms", timeout_ms)
            self._thread.terminate()
            self._thread.wait(1000)
        log.info("orchestrator stopped")