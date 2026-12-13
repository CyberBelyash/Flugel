import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts
import "."

Item {
    id: screen
    property var controller

    FileDialog {
        id: audioPicker
        title: "Выберите аудиофайл"
        nameFilters: ["Аудио WAV/MP3 (*.wav *.mp3)"]
        onAccepted: if (screen.controller) screen.controller.transcribeFile(selectedFile.toLocalFile())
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
                        text: (screen.controller && screen.controller.voiceEnabled) ? "◖))" : "◖)"
                        checkable: true
                        checked: screen.controller ? !!screen.controller.voiceEnabled : false
                        enabled: screen.controller !== null
                        implicitWidth: 40
                        implicitHeight: 40
                        Layout.preferredWidth: 40
                        Layout.preferredHeight: 40
                        onClicked: if (screen.controller) screen.controller.setVoiceEnabled(checked)
                        ToolTip.visible: hovered
                        ToolTip.text: "Озвучивать ответы"
                        background: Rectangle {
                            anchors.fill: parent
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
                    model: screen.controller ? (screen.controller.messages || []) : []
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
                        Button {
                            id: toolToggle
                            objectName: "toolToggle"
                            visible: messageDelegate.modelData.role === "assistant"
                            y: bubble.height + 2
                            anchors.right: messageDelegate.modelData.role === "user" ? parent.right : undefined
                            anchors.left: messageDelegate.modelData.role === "user" ? undefined : parent.left
                            checked: false
                            text: "Функции (" + ((messageDelegate.modelData.tool_outputs || []).length) + ")"
                            spacing: 5
                            padding: 2
                            onClicked: toolToggle.checked = !toolToggle.checked
                            contentItem: RowLayout {
                                spacing: toolToggle.spacing
                                Rectangle {
                                    width: 13
                                    height: 13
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
                                Label {
                                    text: toolToggle.text
                                    color: Theme.textMuted
                                    font.pixelSize: 10
                                    verticalAlignment: Text.AlignVCenter
                                }
                            }
                            background: Rectangle {
                                color: "transparent"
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
                        placeholderText: (screen.controller && screen.controller.busy)
                                         ? "Подождите…" : "Напишите Flugel…"
                        enabled: screen.controller !== null && !(screen.controller && screen.controller.busy)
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
                                if (screen.controller) screen.controller.sendMessage(text, false)
                                text = ""
                                event.accepted = true
                            }
                        }
                    }
                    Button {
                        text: "＋"
                        enabled: screen.controller !== null && !(screen.controller && screen.controller.busy)
                        implicitWidth: 42
                        implicitHeight: 42
                        Layout.preferredWidth: 42
                        Layout.preferredHeight: 42
                        onClicked: audioPicker.open()
                        ToolTip.visible: hovered
                        ToolTip.text: "Распознать WAV/MP3"
                        background: Rectangle {
                            anchors.fill: parent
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
                        readonly property bool recording: screen.controller ? !!screen.controller.recording : false
                        text: recording ? "■" : "♩"
                        enabled: screen.controller !== null
                        implicitWidth: 42
                        implicitHeight: 42
                        Layout.preferredWidth: 42
                        Layout.preferredHeight: 42
                        onClicked: {
                            if (!screen.controller) return
                            if (recording)
                                screen.controller.stopRecording()
                            else
                                screen.controller.startRecording()
                        }
                        ToolTip.visible: hovered
                        ToolTip.text: recording
                                      ? "Остановить непрерывную запись"
                                      : "Начать непрерывную запись"
                        background: Rectangle {
                            anchors.fill: parent
                            radius: 12
                            color: parent.parent.recording ? Theme.accent : Theme.bgDark
                        }
                        contentItem: Label {
                            text: parent.text
                            color: parent.parent.recording ? "white" : Theme.textMuted
                            font.pixelSize: 18
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                        }
                    }
                    Button {
                        text: "↑"
                        enabled: screen.controller !== null
                                 && !(screen.controller && screen.controller.busy)
                                 && messageInput.text.trim().length > 0
                        implicitWidth: 42
                        implicitHeight: 42
                        Layout.preferredWidth: 42
                        Layout.preferredHeight: 42
                        onClicked: {
                            if (!screen.controller) return
                            screen.controller.sendMessage(messageInput.text, false)
                            messageInput.text = ""
                        }
                        background: Rectangle {
                            anchors.fill: parent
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
                        text: screen.controller ? (screen.controller.status || "") : "Ожидание…"
                        color: Theme.textMuted
                        font.pixelSize: 10
                        elide: Text.ElideRight
                    }
                    BusyIndicator {
                        readonly property bool active: screen.controller
                            ? (!!screen.controller.busy || !!screen.controller.recording)
                            : false
                        running: active
                        visible: running
                        implicitWidth: 18
                        implicitHeight: 18
                    }
                }
            }
        }
    }

    Connections {
        target: screen.controller
        ignoreUnknownSignals: true
        function onTranscriptionReady(text) {
            messageInput.text = messageInput.text
                    ? messageInput.text + " " + text
                    : text
        }
    }
}