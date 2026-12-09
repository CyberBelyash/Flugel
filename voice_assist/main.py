# main.py
from __future__ import annotations

import asyncio
import sys
from pathlib import Path
import os
os.environ["QT_QUICK_CONTROLS_STYLE"] = "Basic"
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtCore import QUrl

from core.logger import FlugelLogger, get_logger

from PySide6.QtQml import QQmlEngine

def shutdown(self):
    QQmlEngine.clearComponentCache()  #добавить


def build_api():
    from core.bootstrap import build_flugel_core
    from api.facade import FlugelAPI

    log = get_logger("bootstrap")
    log.info("init: build_jarvis_core()")

    loop = asyncio.new_event_loop()
    try:
        registry, whitelist, router = loop.run_until_complete(
            build_flugel_core()
        )
    finally:
        loop.close()

    api = FlugelAPI(
        registry=registry,
        router=router,
        whitelist=whitelist,
        stt_backend="vosk",
        tts_backend="http",
    )
    log.info("init: FlugelAPI ready")
    return api


class _NullAPI:
    #аварийный апи

    async def transcribe(self, *_a, **_k):
        return {"text": ""}

    def route(self, *_a, **_k):
        from core.schemas import RoutingDecision
        return RoutingDecision(
            action="unknown", params={}, confidence=0.0, source="none"
        )

    async def run_tool(self, *_a, **_k):
        return {"success": False, "error": "no api"}

    async def llm_reply(self, *_a, **_k):
        return {"content": "API не инициализирован — проверьте логи"}

    async def synthesize(self, *_a, **_k):
        return {"audio_path": None}


def main() -> int:
    FlugelLogger.configure()
    log = get_logger("main")
    log.info("=== Flugel starting ===")

    import os
    os.environ["QT_QUICK_CONTROLS_STYLE"] = "Basic"

    app = QGuiApplication(sys.argv)
    import psutil, os
    from PySide6.QtCore import QTimer

    proc = psutil.Process(os.getpid())

    def log_mem():
        mem = proc.memory_info().rss / 1024 / 1024
        log.info(f"[MEM] RSS: {mem:.1f} MB")
        QTimer.singleShot(10000, log_mem)

    QTimer.singleShot(10000, log_mem)
    app.setApplicationName("Flugel")
    app.setOrganizationName("Flugel")

    try:
        api = build_api()
    except Exception:
        log.exception("bootstrap failed")
        api = _NullAPI()

    from controller import AssistantController
    controller = AssistantController(api)

    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("assistant", controller)

    qml_dir = Path(__file__).parent / "qml"
    engine.addImportPath(str(qml_dir.parent))
    engine.warnings.connect(lambda warnings: [print(w.toString()) for w in warnings])
    import os
    os.environ["QT_LOGGING_RULES"] = "qt.qml.console=true"
    engine.load(QUrl.fromLocalFile(str(qml_dir / "Main.qml")))

    if not engine.rootObjects():
        log.error("QML failed to load")
        return -1

    app.aboutToQuit.connect(controller.shutdown)
    app.aboutToQuit.connect(FlugelLogger.close)

    log.info("=== Flugel running ===")
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())