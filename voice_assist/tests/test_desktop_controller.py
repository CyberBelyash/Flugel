import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QGuiApplication

from voice_assist.desktop_controller import DesktopController
from voice_assist.desktop_controller import _chat_context_messages


def test_document_confirmation_is_preserved_in_model_context():
    messages = [{"role": "assistant", "content": "Подтвердите удаление", "tool_outputs": [{
        "function": "document_crud", "arguments": {"path": "report.pdf"},
        "output": {"requires_confirmation": True, "confirmation_token": "abc"},
    }]}]
    context = _chat_context_messages(messages)
    assert "report.pdf" in context[-1]["content"]
    assert '"confirmation_token": "abc"' in context[-1]["content"]


def test_tool_outputs_stay_on_history_messages_but_out_of_model_context():
    history = [
        {"role": "user", "content": "Find a file"},
        {
            "role": "assistant",
            "content": "I found it",
            "tool_outputs": [{
                "function": "file_search",
                "arguments": {"query": "notes"},
                "output": {"success": True},
            }],
        },
    ]

    context = _chat_context_messages(history)

    assert history[1]["tool_outputs"][0]["function"] == "file_search"
    assert context == [
        {"role": "user", "content": "Find a file"},
        {"role": "assistant", "content": "I found it"},
    ]


def test_voice_queue_waits_for_assistant_and_flushes_in_order(monkeypatch):
    app = QGuiApplication.instance() or QGuiApplication([])
    controller = DesktopController()
    sent = []
    monkeypatch.setattr(
        controller,
        "sendMessage",
        lambda text, audio_response=False: sent.append((text, audio_response)),
    )
    controller._busy = True

    controller._send_voice_message("First phrase")
    controller._send_voice_message("Second phrase")

    assert controller._voice_queue == ["First phrase", "Second phrase"]
    controller._busy = False
    controller._flush_voice_queue()

    assert sent == [("First phrase", True)]
    assert controller._voice_queue == ["Second phrase"]
