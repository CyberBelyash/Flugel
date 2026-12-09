import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "."

Item {
    id: screen
    signal back()

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 16
        spacing: 12

        RowLayout {
            Layout.fillWidth: true
            Button {
                text: "←"
                font.pixelSize: 18
                onClicked: screen.back()
                width: 36; height: 36
                background: Rectangle {
                    color: parent.hovered ? Theme.bgPanel2 : "transparent"
                    radius: 8
                }
                contentItem: Label {
                    text: parent.text
                    color: Theme.textMain
                    font.pixelSize: 18
                }
            }
            Label {
                text: "Настройки"
                color: Theme.textMain
                font.pixelSize: 18
                font.bold: true
                Layout.fillWidth: true
            }
        }

        Label { text: "STT движок"; color: Theme.textMuted }
        ComboBox {
            Layout.fillWidth: true
            model: ["vosk", "whisper"]
            currentIndex: Math.max(0, model.indexOf(assistant ? assistant.sttEngine : "vosk"))
            onActivated: if (assistant) assistant.setSetting("stt", currentText)
            background: Rectangle { color: Theme.bgPanel2; radius: 10; border.color: Theme.border; border.width: 1 }
            contentItem: Label { leftPadding: 12; text: parent.displayText; color: Theme.textMain; font.pixelSize: 14; verticalAlignment: Text.AlignVCenter }
        }

        Label { text: "TTS движок"; color: Theme.textMuted }
        ComboBox {
            Layout.fillWidth: true
            model: ["silero"]
            currentIndex: 0
            onActivated: if (assistant) assistant.setSetting("tts", currentText)
            background: Rectangle { color: Theme.bgPanel2; radius: 10; border.color: Theme.border; border.width: 1 }
            contentItem: Label { leftPadding: 12; text: parent.displayText; color: Theme.textMain; font.pixelSize: 14; verticalAlignment: Text.AlignVCenter }
        }

        Label { text: "LLM модель"; color: Theme.textMuted }
        ComboBox {
            id: llmCombo
            Layout.fillWidth: true
            model: [
                "nvidia/nemotron-3-ultra-550b-a55b:free",
                "google/gemini-2.0-flash-lite-preview-02-05:free",
                "meta-llama/llama-3.1-8b-instruct:free"
            ]
            currentIndex: {
                if (!assistant) return 0
                var idx = model.indexOf(assistant.llmModel)
                return idx >= 0 ? idx : 0
            }
            onActivated: if (assistant) assistant.setSetting("llm", currentText)
            background: Rectangle { color: Theme.bgPanel2; radius: 10; border.color: Theme.border; border.width: 1 }
            contentItem: Label { leftPadding: 12; text: parent.displayText; color: Theme.textMain; font.pixelSize: 13; elide: Text.ElideRight; verticalAlignment: Text.AlignVCenter }
        }

        Item { Layout.fillHeight: true }

        Label {
            Layout.fillWidth: true
            text: "Изменения применяются к следующему запросу"
            color: Theme.textMuted
            font.pixelSize: 12
            horizontalAlignment: Text.AlignHCenter
        }
    }
}