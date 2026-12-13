import json
import asyncio
from types import SimpleNamespace
from pathlib import Path

import pytest
import httpx
from fastapi import HTTPException

from Flugel_executor import service
from Flugel_logs_cache.core import whitelist as whitelist_module


class QuietLogger:
    def info(self, *args, **kwargs):
        pass

    def error(self, *args, **kwargs):
        pass


def test_path_executables_are_listed_and_allowlisted_only_from_path(tmp_path, monkeypatch):
    path_directory = tmp_path / "bin"
    path_directory.mkdir()
    executable = path_directory / "sample.exe"
    executable.write_bytes(b"test executable placeholder")
    (path_directory / "script.bat").write_text("echo ignored", encoding="utf-8")
    static_apps = tmp_path / "apps.json"
    static_apps.write_text(json.dumps({"applications": []}), encoding="utf-8")

    monkeypatch.setenv("PATH", str(path_directory))
    monkeypatch.setattr(service, "APPS_FILE", static_apps)
    monkeypatch.setattr(whitelist_module, "get_logger", lambda name: QuietLogger())

    applications = service.list_applications()["apps"]
    assert len(applications) == 1
    assert applications[0]["name"] == "sample"
    assert applications[0]["source"] == "PATH"

    app = service._find_application("sample")
    assert service._resolve_executable(app) == executable.resolve()

    allowlist = whitelist_module.WhitelistStore(static_apps)
    assert allowlist.check(
        name="sample.exe",
        path=str(executable),
        application="sample",
    ) == (True, "sample")
    assert allowlist.check(
        name="sample.exe",
        path=str(tmp_path / "outside.exe"),
        application="sample",
    ) == (False, None)


def test_type_text_sends_unicode_only_to_active_allowed_window(monkeypatch, tmp_path):
    window_id = 1234
    raw_window = {
        "window_id": window_id,
        "title": "Editor",
        "process_id": 55,
        "executable": str(tmp_path / "editor.exe"),
        "window_class": "EditorWindow",
    }
    monkeypatch.setattr(service, "list_windows", lambda: {"windows": [{
        "window_id": window_id,
        "title": "Editor",
        "application": "Editor",
        "executable": raw_window["executable"],
    }]})
    monkeypatch.setattr(service, "_enumerate_windows", lambda: [raw_window])

    class FakeUser32:
        def __init__(self, foreground):
            self.foreground = foreground
            self.sent_input_count = 0

        def GetForegroundWindow(self):
            return self.foreground

        def SendInput(self, input_count, inputs, input_size):
            self.sent_input_count = input_count
            assert input_size == service.ctypes.sizeof(service._INPUT)
            return input_count

    user32 = FakeUser32(window_id)
    monkeypatch.setattr(service.ctypes, "windll", SimpleNamespace(user32=user32), raising=False)
    text = "Привет, Flugel! 🙂"

    result = service.type_text(service.TypeTextRequest(window_id=window_id, text=text))

    expected_utf16_units = len(text.encode("utf-16-le")) // 2
    assert result["typed"] is True
    assert result["characters"] == len(text)
    assert user32.sent_input_count == expected_utf16_units * 2


def test_execute_falls_back_to_local_allowlist(monkeypatch, tmp_path):
    executable = tmp_path / "sample.exe"
    executable.write_bytes(b"test")
    apps_file = tmp_path / "apps.json"
    apps_file.write_text(json.dumps({"applications": [{
        "name": "sample",
        "executables": ["sample.exe"],
        "paths": [str(executable)],
        "enabled": True,
    }]}), encoding="utf-8")
    monkeypatch.setattr(service, "APPS_FILE", apps_file)

    class OfflineClient:
        async def post(self, *args, **kwargs):
            raise httpx.RequestError("offline")

    class FakeProcess:
        pid = 123

    monkeypatch.setattr(service.subprocess, "Popen", lambda *args, **kwargs: FakeProcess())
    request = SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(http_client=OfflineClient()),
        )
    )

    result = asyncio.run(service.execute(
        service.ExecuteRequest(app_name="sample"),
        request,
    ))

    assert result["started"] is True
    assert result["pid"] == 123


def test_type_text_refuses_when_selected_window_is_not_foreground(monkeypatch, tmp_path):
    window_id = 1234
    monkeypatch.setattr(service, "list_windows", lambda: {"windows": [{
        "window_id": window_id,
        "title": "Editor",
        "application": "Editor",
        "executable": str(tmp_path / "editor.exe"),
    }]})
    monkeypatch.setattr(service, "_enumerate_windows", lambda: [{
        "window_id": window_id,
        "title": "Editor",
        "process_id": 55,
        "executable": str(tmp_path / "editor.exe"),
        "window_class": "EditorWindow",
    }])
    monkeypatch.setattr(
        service.ctypes,
        "windll",
        SimpleNamespace(user32=SimpleNamespace(GetForegroundWindow=lambda: 9999)),
        raising=False,
    )

    with pytest.raises(HTTPException) as error:
        service.type_text(service.TypeTextRequest(window_id=window_id, text="test"))

    assert error.value.status_code == 409


def test_activate_window_switches_to_listed_allowed_window(monkeypatch, tmp_path):
    window_id = 1234
    raw_window = {
        "window_id": window_id,
        "title": "Editor",
        "process_id": 55,
        "executable": str(tmp_path / "editor.exe"),
        "window_class": "EditorWindow",
    }
    monkeypatch.setattr(service, "list_windows", lambda: {"windows": [{
        "window_id": window_id,
        "title": "Editor",
        "application": "Editor",
        "executable": raw_window["executable"],
    }]})
    monkeypatch.setattr(service, "_enumerate_windows", lambda: [raw_window])

    class FakeUser32:
        def __init__(self):
            self.foreground = 9999
            self.attached = []

        def GetForegroundWindow(self):
            return self.foreground

        def GetWindowThreadProcessId(self, hwnd, process_id):
            value = hwnd.value if hasattr(hwnd, "value") else hwnd
            return 11 if value == self.foreground else 22

        def AttachThreadInput(self, current_thread, target_thread, attach):
            self.attached.append((current_thread, target_thread, attach))
            return 1

        def ShowWindow(self, hwnd, command):
            return 1

        def BringWindowToTop(self, hwnd):
            return 1

        def SetForegroundWindow(self, hwnd):
            self.foreground = hwnd.value if hasattr(hwnd, "value") else hwnd
            return 1

        def SetActiveWindow(self, hwnd):
            return hwnd

        def SetFocus(self, hwnd):
            return hwnd

    class FakeKernel32:
        def GetCurrentThreadId(self):
            return 10

    user32 = FakeUser32()
    monkeypatch.setattr(
        service.ctypes,
        "windll",
        SimpleNamespace(user32=user32, kernel32=FakeKernel32()),
        raising=False,
    )

    result = service.activate_window(service.WindowRequest(window_id=window_id))

    assert result["activated"] is True
    assert user32.foreground == window_id
    assert any(attach for _, _, attach in user32.attached)
    assert all(not attach for _, _, attach in user32.attached[-2:])
