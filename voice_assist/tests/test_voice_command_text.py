from voice_assist.desktop_controller import _voice_command_text


def test_wake_word_is_removed_before_sending():
    assert _voice_command_text("поехали открой калькулятор") == "открой калькулятор"
    assert _voice_command_text("Поехали, покажи файлы") == "покажи файлы"


def test_unconfirmed_wake_word_is_not_sent():
    assert _voice_command_text("открой калькулятор") == ""
    assert _voice_command_text("поехали") == ""
    assert _voice_command_text("мы вчера на дачу поехали") == ""
