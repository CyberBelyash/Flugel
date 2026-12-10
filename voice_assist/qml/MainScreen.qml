import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts
import "."

Item {
    id: screen
    property var controller

    readonly property var serviceNames: [
        { key: "router", label: "Маршрутизатор" },
        { key: "executor", label: "Запуск приложений" },
        { key: "llm", label: "LLM" },
        { key: "logs_cache", label: "LLM + кэш" },
        { key: "files_internet", label: "Файлы и интернет" },
        { key: "stt", label: "Распознавание речи" },
        { key: "tts", label: "Синтез речи" }
    ]

    FileDialog {
        id: audioPicker
        title: "Выберите аудиофайл"
        nameFilters: ["Аудио WAV/MP3 (*.wav *.mp3)"]
        onAccepted: screen.controller.transcribeFile(selectedFile.toLocalFile())
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 26
        anchors.rightMargin: 26
        anchors.bottomMargin: 22
        spacing: 18

        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumWidth: 440
            radius: 16
            color: Theme.bgPanel
            border.color: Theme.border

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 20
                spacing: 14

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 10
                    Rectangle {
                        width: 38
                        height: 38
                        radius: 13
                        color: Theme.bgPanel2
                        Label {
                            anchors.centerIn: parent
                            text: "✦"
                            color: Theme.accentHi
                            font.pixelSize: 20
                        }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 2
                        Label {
                            text: "Flugel"
                            color: Theme.textMain
                            font.pixelSize: 15
                            font.bold: true
                        }
                        Label {
                            text: "голосовой помощник"
                            color: Theme.textMuted
                            font.pixelSize: 11
                        }
                    }
                    Button {
                        text: screen.controller.voiceEnabled ? "◖))" : "◖)"
                        checkable: true
                        checked: screen.controller.voiceEnabled
                        onClicked: screen.controller.setVoiceEnabled(checked)
                        ToolTip.visible: hovered
                        ToolTip.text: "Озвучивать ответы"
                        background: Rectangle {
                            width: 40
                            height: 40
                            radius: 12
                            color: parent.checked ? Theme.bgPanel2 : "transparent"
                        }
                        contentItem: Label {
                            text: parent.text
                            color: parent.checked ? Theme.accentHi : Theme.textMuted
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                        }
                    }
                }

                ListView {
                    id: chatList
                    objectName: "chatList"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    interactive: true
                    boundsBehavior: Flickable.StopAtBounds
                    spacing: 12
                    model: screen.controller.messages
                    onCountChanged: Qt.callLater(function() { positionViewAtEnd() })

                    delegate: Item {
                        id: messageDelegate
                        required property var modelData
                        width: ListView.view.width
                        height: bubble.height
                                + (messageDelegate.modelData.role === "assistant"
                                   ? toolToggle.height
                                     + (toolToggle.checked ? toolOutputs.implicitHeight : 0)
                                   : 0) + 10
                        Rectangle {
                            id: bubble
                            y: 0
                            anchors.right: messageDelegate.modelData.role === "user" ? parent.right : undefined
                            anchors.left: messageDelegate.modelData.role === "user" ? undefined : parent.left
                            width: Math.min(
                                parent.width * 0.84,
                                Math.max(140, bubbleText.implicitWidth + 22)
                            )
                            height: bubbleText.implicitHeight + 22
                            radius: 14
                            color: messageDelegate.modelData.role === "user" ? Theme.accent
                                   : messageDelegate.modelData.role === "error" ? "#3a171d" : Theme.bgPanel2
                            Label {
                                id: bubbleText
                                anchors.fill: parent
                                anchors.margins: 11
                                text: messageDelegate.modelData.content || ""
                                color: Theme.textMain
                                wrapMode: Text.Wrap
                                font.pixelSize: 13
                                lineHeight: 1.15
                            }
                        }
                        CheckBox {
                            id: toolToggle
                            visible: messageDelegate.modelData.role === "assistant"
                            y: bubble.height + 2
                            anchors.right: messageDelegate.modelData.role === "user" ? parent.right : undefined
                            anchors.left: messageDelegate.modelData.role === "user" ? undefined : parent.left
                            checked: false
                            text: "Функции (" + ((messageDelegate.modelData.tool_outputs || []).length) + ")"
                            spacing: 5
                            padding: 2
                            contentItem: Label {
                                text: toolToggle.text
                                color: Theme.textMuted
                                font.pixelSize: 10
                                verticalAlignment: Text.AlignVCenter
                                leftPadding: toolToggle.indicator.width + toolToggle.spacing
                            }
                            indicator: Rectangle {
                                implicitWidth: 13
                                implicitHeight: 13
                                radius: 3
                                color: toolToggle.checked ? Theme.accent : Theme.bgDark
                                border.color: toolToggle.checked ? Theme.accentHi : Theme.border
                                Label {
                                    anchors.centerIn: parent
                                    visible: toolToggle.checked
                                    text: "✓"
                                    color: Theme.textMain
                                    font.pixelSize: 10
                                }
                            }
                        }
                        Column {
                            id: toolOutputs
                            y: bubble.height + toolToggle.height + 4
                            anchors.right: messageDelegate.modelData.role === "user" ? parent.right : undefined
                            anchors.left: messageDelegate.modelData.role === "user" ? undefined : parent.left
                            width: bubble.width
                            spacing: 6
                            visible: messageDelegate.modelData.role === "assistant"
                                     && toolToggle.checked

                            Repeater {
                                model: messageDelegate.modelData.tool_outputs || []
                                delegate: Rectangle {
                                    id: outputDelegate
                                    required property var modelData
                                    width: outputDelegate.parent.width
                                    height: outputContent.implicitHeight + 16
                                    radius: 8
                                    color: Theme.bgDark
                                    border.color: Theme.border

                                    Column {
                                        id: outputContent
                                        anchors.fill: parent
                                        anchors.margins: 8
                                        spacing: 4

                                        Label {
                                            width: parent.width
                                            text: outputDelegate.modelData.function || "Функция"
                                            color: Theme.accentHi
                                            font.pixelSize: 10
                                            font.bold: true
                                            wrapMode: Text.Wrap
                                        }
                                        Label {
                                            width: parent.width
                                            text: "Вход: " + JSON.stringify(outputDelegate.modelData.arguments || {})
                                            color: Theme.textMuted
                                            font.pixelSize: 9
                                            wrapMode: Text.WrapAnywhere
                                        }
                                        Label {
                                            width: parent.width
                                            text: "Выход:\n" + JSON.stringify(outputDelegate.modelData.output, null, 2)
                                            color: Theme.textMain
                                            font.pixelSize: 9
                                            wrapMode: Text.WrapAnywhere
                                        }
                                    }
                                }
                            }
                            Label {
                                visible: (messageDelegate.modelData.tool_outputs || []).length === 0
                                text: "Функции не вызывались"
                                color: Theme.textMuted
                                font.pixelSize: 10
                            }
                        }
                    }

                    ScrollBar.vertical: ScrollBar {
                        policy: ScrollBar.AsNeeded
                    }

                    Label {
                        anchors.centerIn: parent
                        width: parent.width - 40
                        visible: chatList.count === 0
                        horizontalAlignment: Text.AlignHCenter
                        text: "Добрый день.\n\nЧем займёмся?"
                        color: Theme.textMuted
                        font.pixelSize: 20
                        wrapMode: Text.Wrap
                    }
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    TextArea {
                        id: messageInput
                        Layout.fillWidth: true
                        Layout.minimumHeight: 48
                        Layout.maximumHeight: 120
                        placeholderText: screen.controller.busy ? "Подождите…" : "Напишите Flugel…"
                        enabled: !screen.controller.busy
                        color: Theme.textMain
                        placeholderTextColor: Theme.textMuted
                        wrapMode: TextEdit.Wrap
                        font.pixelSize: 13
                        background: Rectangle {
                            radius: 12
                            color: Theme.bgDark
                            border.color: Theme.border
                        }
                        Keys.onReturnPressed: function(event) {
                            if (!(event.modifiers & Qt.ShiftModifier)) {
                                screen.controller.sendMessage(text, false)
                                text = ""
                                event.accepted = true
                            }
                        }
                    }
                    Button {
                        text: "＋"
                        enabled: !screen.controller.busy
                        onClicked: audioPicker.open()
                        ToolTip.visible: hovered
                        ToolTip.text: "Распознать WAV/MP3"
                        background: Rectangle {
                            width: 42
                            height: 42
                            radius: 12
                            color: parent.hovered ? Theme.bgPanel2 : Theme.bgDark
                        }
                        contentItem: Label {
                            text: parent.text
                            color: Theme.textMuted
                            font.pixelSize: 20
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                        }
                    }
                    Button {
                        text: screen.controller.recording ? "…" : "♩"
                        enabled: !screen.controller.busy && !screen.controller.recording
                        onClicked: screen.controller.startRecording()
                        ToolTip.visible: hovered
                        ToolTip.text: "Записать голосовую команду"
                        background: Rectangle {
                            width: 42
                            height: 42
                            radius: 12
                            color: screen.controller.recording ? Theme.accent : Theme.bgDark
                        }
                        contentItem: Label {
                            text: parent.text
                            color: screen.controller.recording ? "white" : Theme.textMuted
                            font.pixelSize: 18
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                        }
                    }
                    Button {
                        text: "↑"
                        enabled: !screen.controller.busy && messageInput.text.trim().length > 0
                        onClicked: {
                            screen.controller.sendMessage(messageInput.text, false)
                            messageInput.text = ""
                        }
                        background: Rectangle {
                            width: 42
                            height: 42
                            radius: 12
                            color: parent.enabled ? Theme.accent : Theme.bgDark
                        }
                        contentItem: Label {
                            text: parent.text
                            color: parent.enabled ? "white" : Theme.textMuted
                            font.pixelSize: 20
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                        }
                    }
                }

                RowLayout {
                    Layout.fillWidth: true
                    Label {
                        Layout.fillWidth: true
                        text: screen.controller.status
                        color: Theme.textMuted
                        font.pixelSize: 10
                        elide: Text.ElideRight
                    }
                    BusyIndicator {
                        running: screen.controller.busy || screen.controller.recording
                        visible: running
                        implicitWidth: 18
                        implicitHeight: 18
                    }
                }
            }
        }

        ColumnLayout {
            Layout.preferredWidth: 270
            Layout.maximumWidth: 320
            Layout.fillHeight: true
            spacing: 16

            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 310
                radius: 16
                color: Theme.bgPanel
                border.color: Theme.border
                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 16
                    spacing: 10
                    RowLayout {
                        Layout.fillWidth: true
                        Label {
                            Layout.fillWidth: true
                            text: "Сервисы"
                            color: Theme.textMain
                            font.pixelSize: 15
                            font.bold: true
                        }
                        Label {
                            text: Object.values(screen.controller.services).filter(function(s) { return s }).length
                                  + " / " + screen.serviceNames.length
                            color: Theme.textMuted
                            font.pixelSize: 10
                        }
                    }
                    Repeater {
                        model: screen.serviceNames
                        delegate: RowLayout {
                            required property var modelData
                            Layout.fillWidth: true
                            spacing: 8
                            Rectangle {
                                width: 7
                                height: 7
                                radius: 4
                                color: screen.controller.services[modelData.key] ? Theme.success : Theme.error
                            }
                            Label {
                                Layout.fillWidth: true
                                text: modelData.label
                                color: Theme.textMuted
                                font.pixelSize: 11
                                elide: Text.ElideRight
                            }
                            Label {
                                text: screen.controller.services[modelData.key] ? "онлайн" : "нет связи"
                                color: screen.controller.services[modelData.key] ? Theme.success : Theme.error
                                font.pixelSize: 9
                            }
                        }
                    }
                    Item { Layout.fillHeight: true }
                    Button {
                        Layout.fillWidth: true
                        text: "Обновить статус"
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
            }

            Rectangle {
                Layout.fillWidth: true
                Layout.fillHeight: true
                radius: 16
                color: Theme.bgPanel
                border.color: Theme.border
                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 16
                    spacing: 10
                    RowLayout {
                        Layout.fillWidth: true
                        Label {
                            Layout.fillWidth: true
                            text: "Разрешённые приложения"
                            color: Theme.textMain
                            font.pixelSize: 14
                            font.bold: true
                            wrapMode: Text.Wrap
                        }
                        Button {
                            text: "Все →"
                            onClicked: {
                                var window = screen.Window.window
                                if (window) window.activePage = 1
                            }
                            background: Rectangle { color: "transparent" }
                            contentItem: Label {
                                text: parent.text
                                color: Theme.accentHi
                                font.pixelSize: 10
                            }
                        }
                    }
                    ListView {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        spacing: 8
                        model: screen.controller.apps.slice(0, 5)
                        delegate: RowLayout {
                            required property var modelData
                            Layout.fillWidth: true
                            Label {
                                Layout.fillWidth: true
                                text: modelData.name
                                color: Theme.textMuted
                                font.pixelSize: 11
                                elide: Text.ElideRight
                            }
                            Button {
                                text: "Запуск"
                                onClicked: screen.controller.launchApp(modelData.name)
                                background: Rectangle {
                                    radius: 7
                                    color: parent.hovered ? Theme.accent : Theme.bgDark
                                }
                                contentItem: Label {
                                    text: parent.text
                                    color: Theme.textMain
                                    font.pixelSize: 9
                                    horizontalAlignment: Text.AlignHCenter
                                    verticalAlignment: Text.AlignVCenter
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    Connections {
        target: screen.controller
        function onTranscriptionReady(text) {
            messageInput.text = messageInput.text
                    ? messageInput.text + " " + text
                    : text
        }
    }
}
