import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "."

Item {
    id: screen
    property var controller
    readonly property var serviceNames: [
        { key: "router", label: "Маршрутизатор", url: "127.0.0.1:8004" },
        { key: "executor", label: "Запуск приложений", url: "127.0.0.1:8005" },
        { key: "llm", label: "LLM", url: "127.0.0.1:8006" },
        { key: "logs_cache", label: "LLM + кэш", url: "127.0.0.1:8002" },
        { key: "files_internet", label: "Файлы и интернет", url: "127.0.0.1:8003" },
        { key: "stt", label: "STT · Vosk", url: "127.0.0.1:8101" },
        { key: "tts", label: "TTS · Silero", url: "127.0.0.1:8102" }
    ]

    ScrollView {
        anchors.fill: parent
        anchors.leftMargin: 28
        anchors.rightMargin: 28
        anchors.bottomMargin: 24
        clip: true

        ColumnLayout {
            width: parent.width
            spacing: 18

            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 555
                radius: 16
                color: Theme.bgPanel
                border.color: Theme.border
                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 22
                    spacing: 12
                    Label {
                        text: "Модели"
                        color: Theme.textMain
                        font.pixelSize: 17
                        font.bold: true
                    }
                    Label {
                        Layout.fillWidth: true
                        text: "Укажите модель OpenRouter или локальную Ollama. При включённой локальной модели запросы идут через ChatOllama. Новые речевые модели загрузятся при сохранении."
                        color: Theme.textMuted
                        font.pixelSize: 12
                        wrapMode: Text.Wrap
                    }
                    Label {
                        text: "Модель / идентификатор · например llama3.1:8b"
                        color: Theme.textMain
                        font.pixelSize: 12
                    }
                    TextField {
                        id: llmModelField
                        Layout.fillWidth: true
                        text: screen.controller.llmModel
                        placeholderText: "например, provider/model:free"
                        color: Theme.textMain
                        selectByMouse: true
                        font.pixelSize: 12
                        background: Rectangle {
                            radius: 8
                            color: Theme.bgDark
                            border.color: Theme.border
                        }
                    }
                    CheckBox {
                        id: localModelCheck
                        text: "Это локальная модель?"
                        checked: screen.controller.isLocalModel
                    }
                    Label {
                        visible: localModelCheck.checked
                        text: "URL Ollama-сервера"
                        color: Theme.textMain
                        font.pixelSize: 12
                    }
                    TextField {
                        id: ollamaUrlField
                        visible: localModelCheck.checked
                        Layout.fillWidth: true
                        text: screen.controller.ollamaBaseUrl
                        placeholderText: "http://localhost:11434"
                        color: Theme.textMain
                        selectByMouse: true
                        font.pixelSize: 12
                        background: Rectangle {
                            radius: 8
                            color: Theme.bgDark
                            border.color: Theme.border
                        }
                    }
                    Label {
                        text: "STT-модель Vosk · URL ZIP-архива"
                        color: Theme.textMain
                        font.pixelSize: 12
                    }
                    TextField {
                        id: sttModelField
                        Layout.fillWidth: true
                        text: screen.controller.sttModelUrl
                        placeholderText: "https://…/vosk-model.zip"
                        color: Theme.textMain
                        selectByMouse: true
                        font.pixelSize: 12
                        background: Rectangle {
                            radius: 8
                            color: Theme.bgDark
                            border.color: Theme.border
                        }
                    }
                    Label {
                        text: "TTS-модель Silero · URL файла .pt"
                        color: Theme.textMain
                        font.pixelSize: 12
                    }
                    TextField {
                        id: ttsModelField
                        Layout.fillWidth: true
                        text: screen.controller.ttsModelUrl
                        placeholderText: "https://…/model.pt"
                        color: Theme.textMain
                        selectByMouse: true
                        font.pixelSize: 12
                        background: Rectangle {
                            radius: 8
                            color: Theme.bgDark
                            border.color: Theme.border
                        }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 12
                        Button {
                            text: screen.controller.settingsBusy
                                  ? "Загрузка моделей…"
                                  : "Сохранить и применить"
                            enabled: !screen.controller.settingsBusy
                            onClicked: screen.controller.applyModelSettings(
                                llmModelField.text,
                                localModelCheck.checked,
                                ollamaUrlField.text,
                                sttModelField.text,
                                ttsModelField.text
                            )
                            background: Rectangle {
                                radius: 8
                                color: parent.enabled ? Theme.accent : Theme.bgDark
                            }
                            contentItem: Label {
                                text: parent.text
                                color: Theme.textMain
                                font.pixelSize: 11
                                horizontalAlignment: Text.AlignHCenter
                                verticalAlignment: Text.AlignVCenter
                            }
                        }
                        Label {
                            Layout.fillWidth: true
                            text: screen.controller.modelSettingsStatus
                            color: screen.controller.settingsBusy ? Theme.accentHi : Theme.textMuted
                            font.pixelSize: 11
                            wrapMode: Text.Wrap
                        }
                    }
                    Rectangle {
                        Layout.fillWidth: true
                        height: 1
                        color: Theme.border
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        Label {
                            Layout.fillWidth: true
                            text: "Озвучивать ответы"
                            color: Theme.textMain
                            font.pixelSize: 12
                        }
                        Switch {
                            checked: screen.controller.voiceEnabled
                            onToggled: screen.controller.setVoiceEnabled(checked)
                        }
                    }
                }
            }

            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 420
                radius: 16
                color: Theme.bgPanel
                border.color: Theme.border
                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 22
                    spacing: 12
                    RowLayout {
                        Layout.fillWidth: true
                        Label {
                            Layout.fillWidth: true
                            text: "Состояние сервисов"
                            color: Theme.textMain
                            font.pixelSize: 17
                            font.bold: true
                        }
                        Button {
                            text: "Проверить"
                            onClicked: screen.controller.refreshHealth()
                            background: Rectangle {
                                radius: 8
                                color: parent.hovered ? Theme.bgPanel2 : Theme.bgDark
                            }
                            contentItem: Label {
                                text: parent.text
                                color: Theme.textMuted
                                font.pixelSize: 11
                                horizontalAlignment: Text.AlignHCenter
                                verticalAlignment: Text.AlignVCenter
                            }
                        }
                    }
                    Repeater {
                        model: screen.serviceNames
                        delegate: RowLayout {
                            required property var modelData
                            Layout.fillWidth: true
                            Layout.preferredHeight: 38
                            Rectangle {
                                width: 8
                                height: 8
                                radius: 4
                                color: screen.controller.services[modelData.key] ? Theme.success : Theme.error
                            }
                            Label {
                                Layout.fillWidth: true
                                text: modelData.label
                                color: Theme.textMain
                                font.pixelSize: 12
                            }
                            Label {
                                text: modelData.url
                                color: Theme.textMuted
                                font.pixelSize: 11
                            }
                            Label {
                                text: screen.controller.services[modelData.key] ? "онлайн" : "нет связи"
                                color: screen.controller.services[modelData.key] ? Theme.success : Theme.error
                                font.pixelSize: 10
                            }
                        }
                    }
                }
            }
        }
    }
}
