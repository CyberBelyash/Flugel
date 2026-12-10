from voice_assist.desktop_controller import _chat_context_messages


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
