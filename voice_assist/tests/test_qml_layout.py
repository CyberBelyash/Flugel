import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")

from PySide6.QtCore import QObject, QPoint, Property, QUrl, Signal, Slot, qInstallMessageHandler, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickItem, QQuickWindow
from PySide6.QtTest import QTest

QML = Path(__file__).resolve().parents[1] / "qml"


def field(kind, name, default):
    return Property(kind, lambda self: self.values.get(name, default), notify=None, constant=True)


class FixtureController(QObject):
    audioReady = Signal(str)
    errorRaised = Signal(str)
    transcriptionReady = Signal(str)
    startupComplete = field(bool, "startupComplete", True)
    startupLines = field("QVariantList", "startupLines", [])
    status = field(str, "status", "Все системы онлайн")
    services = field("QVariantMap", "services", {"router": True, "tts": True, "stt": True})
    messages = field("QVariantList", "messages", [
        {"role": "user", "content": "Проверка"},
        {"role": "assistant", "content": "Ответ", "tool_outputs": []},
    ])
    voiceEnabled = field(bool, "voiceEnabled", False)
    voiceStatus = field(str, "voiceStatus", "Ожидаю «поехали»")
    recording = field(bool, "recording", False)
    busy = field(bool, "busy", False)
    apps = field("QVariantList", "apps", [{"name": "Калькулятор", "source": "PATH"}])
    workspaceFiles = field("QVariantList", "workspaceFiles", [
        {"name": "папка", "relative_path": "папка", "is_directory": True, "depth": 0},
        {"name": "файл.txt", "relative_path": "папка/файл.txt", "is_directory": False, "depth": 1},
    ])
    documents = field("QVariantList", "documents", [
        {"x": .5, "y": .5, "metadata": {"relative_path": "папка/файл.txt", "name": "файл.txt"}},
    ])
    logs = field(str, "logs", "Запись журнала")
    logsMessage = field(str, "logsMessage", "Журнал")
    llmModel = field(str, "llmModel", "test/model")
    isLocalModel = field(bool, "isLocalModel", False)
    ollamaBaseUrl = field(str, "ollamaBaseUrl", "http://localhost:11434")
    sttModelUrl = field(str, "sttModelUrl", "https://example.com/stt.zip")
    ttsModelUrl = field(str, "ttsModelUrl", "https://example.com/tts.pt")
    settingsBusy = field(bool, "settingsBusy", False)
    modelSettingsStatus = field(str, "modelSettingsStatus", "Готово")
    microphoneDevices = field("QVariantList", "microphoneDevices", [
        {"index": -1, "name": "По умолчанию"}, {"index": 2, "name": "Тестовый микрофон"}])
    microphoneIndex = field(int, "microphoneIndex", -1)
    microphoneTesting = field(bool, "microphoneTesting", False)
    microphoneLevel = field(float, "microphoneLevel", 0.0)
    microphoneTestStatus = field(str, "microphoneTestStatus", "")
    listenOnStartup = field(bool, "listenOnStartup", True)

    def __init__(self):
        super().__init__()
        self.values = {}
        self.calls = []

    @Slot()
    def loadDocuments(self): self.calls.append(("documents",))
    @Slot()
    def loadApps(self): self.calls.append(("apps",))
    @Slot()
    def loadLogs(self): self.calls.append(("logs",))
    @Slot()
    def refreshHealth(self): self.calls.append(("health",))
    @Slot()
    def refreshMicrophones(self): pass
    @Slot()
    def testMicrophone(self): self.calls.append(("testMic",))
    @Slot(bool)
    def setListenOnStartup(self, value): self.calls.append(("autoListen", value))
    @Slot()
    def newChat(self): self.calls.append(("newChat",))
    @Slot()
    def startRecording(self): self.calls.append(("start",))
    @Slot()
    def stopRecording(self): self.calls.append(("stop",))
    @Slot(bool)
    def setPlaybackActive(self, value): pass
    @Slot(bool)
    def setVoiceEnabled(self, value): self.calls.append(("voice", value))
    @Slot(int)
    def setMicrophone(self, value): self.calls.append(("mic", value))
    @Slot(str)
    def launchApp(self, value): self.calls.append(("launch", value))
    @Slot(str, bool)
    def sendMessage(self, text, audio): self.calls.append(("send", text, audio))
    @Slot(str)
    def transcribeFile(self, value): pass
    @Slot(str, bool, str, str, str)
    def applyModelSettings(self, *args): self.calls.append(("save",))


def visual_item(item, name):
    if item.objectName() == name:
        return item
    for child in item.childItems():
        found = visual_item(child, name)
        if found is not None:
            return found
    return None


def click_item(window, item):
    point = item.mapToScene(item.boundingRect().center())
    QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, QPoint(round(point.x()), round(point.y())))
    QTest.qWait(120)


def test_pages_and_file_tree_at_two_sizes():
    app = QGuiApplication.instance() or QGuiApplication([])
    messages = []
    previous = qInstallMessageHandler(lambda _type, _context, message: messages.append(message))
    engine = QQmlApplicationEngine()
    controller = FixtureController()
    try:
        engine.setInitialProperties({"controller": controller})
        engine.load(QUrl.fromLocalFile(str(QML / "Main.qml")))
        assert engine.rootObjects()
        window = engine.rootObjects()[0]
        for width, height in ((1440, 920), (980, 640)):
            window.setWidth(width)
            window.setHeight(height)
            for page in range(5):
                window.setProperty("activePage", page)
                QTest.qWait(120)
                assert window.isVisible()
            window.setProperty("activePage", 0)
            QTest.qWait(120)
            for name in ("newChatButton", "healthRefresh", "voiceToggle", "recordToggle"):
                click_item(window, visual_item(window.contentItem(), name))
            visual_item(window.contentItem(), "messageInput").setProperty("text", "Проверка")
            click_item(window, visual_item(window.contentItem(), "sendMessageButton"))
            assert ("send", "Проверка", False) in controller.calls
            assert ("start",) in controller.calls
            window.setProperty("activePage", 2)
            QTest.qWait(120)
            folder = visual_item(window.contentItem(), "treeRow:папка")
            assert folder is not None, repr(messages)
            click_item(window, folder)
            assert visual_item(window.contentItem(), "treeRow:папка/файл.txt") is not None, repr(messages)
            click_item(window, visual_item(window.contentItem(), "treeRow:папка/файл.txt"))
            assert visual_item(window.contentItem(), "metadataTitle").property("text") == "файл.txt"
            click_item(window, visual_item(window.contentItem(), "documentCanvas"))
            click_item(window, visual_item(window.contentItem(), "documentsRefresh"))
            click_item(window, visual_item(window.contentItem(), "nav:1"))
            search = visual_item(window.contentItem(), "appSearch")
            assert search is not None
            search.setProperty("text", "нет такого приложения")
            QTest.qWait(120)
            assert visual_item(window.contentItem(), "appCard:Калькулятор") is None
            search.setProperty("text", "")
            QTest.qWait(120)
            assert visual_item(window.contentItem(), "appCard:Калькулятор") is not None
            click_item(window, visual_item(window.contentItem(), "launchApp:Калькулятор"))
            click_item(window, visual_item(window.contentItem(), "appsRefresh"))
            click_item(window, visual_item(window.contentItem(), "nav:3"))
            click_item(window, visual_item(window.contentItem(), "logsRefresh"))
            click_item(window, visual_item(window.contentItem(), "nav:4"))
            click_item(window, visual_item(window.contentItem(), "localModelCheck"))
            click_item(window, visual_item(window.contentItem(), "localModelCheck"))
            click_item(window, visual_item(window.contentItem(), "saveModels"))
            scroll = visual_item(window.contentItem(), "settingsScroll")
            scroll.property("contentItem").setProperty("contentY", 300)
            QTest.qWait(120)
            combo = visual_item(window.contentItem(), "microphoneBox")
            assert combo is not None
            point = combo.mapToScene(combo.boundingRect().center())
            assert 0 < point.y() < height, (point, scroll.property("contentItem"),
                                            scroll.property("contentHeight"))
            click_item(window, combo)
            assert combo.property("popupOpen"), repr(messages)
            QTest.keyClick(window, Qt.Key_Down)
            QTest.keyClick(window, Qt.Key_Return)
            QTest.qWait(120)
            assert not combo.property("popupOpen")
            assert ("mic", 2) in controller.calls
            click_item(window, visual_item(window.contentItem(), "testMicrophone"))
            click_item(window, visual_item(window.contentItem(), "voiceSwitch"))
            scroll.property("contentItem").setProperty("contentY", 1000)
            QTest.qWait(120)
            click_item(window, visual_item(window.contentItem(), "servicesRefresh"))
            for expected in (("launch", "Калькулятор"), ("logs",), ("save",), ("testMic",)):
                assert expected in controller.calls
        errors = [m for m in messages if any(s in m for s in (
            "ReferenceError", "TypeError", "Cannot set", "is not a type", "Binding loop",
            "Cannot assign", "is not defined", "Failed to load component",
        ))]
        assert not errors, "\n".join(errors)
    finally:
        engine.deleteLater()
        app.processEvents()
        qInstallMessageHandler(previous)
