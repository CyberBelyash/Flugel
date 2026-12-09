import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "."

Item {
    id: screen
    signal openSettings()

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 16
        spacing: 12

        RowLayout {
            Layout.fillWidth: true
            Item { Layout.fillWidth: true }
            BusyIndicator {
                running: assistant ? assistant.busy : false
                visible: running
                implicitWidth: 24; implicitHeight: 24
            }
            Item { width: 8 }
            Button {
                text: "⚙"
                font.pixelSize: 18
                onClicked: screen.openSettings()
                background: Rectangle {
                    color: parent.hovered ? Theme.bgPanel2 : "transparent"
                    radius: 8
                }
                contentItem: Label {
                    text: parent.text
                    color: Theme.textMuted
                    font.pixelSize: 18
                }
                width: 36; height: 36
            }
        }

        Rectangle {
            Layout.alignment: Qt.AlignHCenter
            Layout.preferredWidth: 120
            Layout.preferredHeight: 56
            radius: 28
            color: (assistant && assistant.wakeActive) ? Theme.accent : Theme.bgPanel2
            border.color: Theme.accentHi
            border.width: (assistant && assistant.wakeActive) ? 2 : 1

            Label {
                anchors.centerIn: parent
                text: (assistant && assistant.wakeActive) ? "ВКЛ" : "ВЫКЛ"
                color: (assistant && assistant.wakeActive) ? "white" : Theme.textMuted
                font.pixelSize: 16
                font.bold: true
            }

            MouseArea {
                anchors.fill: parent
                onClicked: if (assistant) assistant.toggleWake()
            }
        }

        Label {
            Layout.fillWidth: true
            text: assistant ? assistant.status : "Готов"
            color: Theme.textMuted
            horizontalAlignment: Text.AlignHCenter
            font.pixelSize: 14
        }

        ScrollView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            ScrollBar.vertical.policy: ScrollBar.AlwaysOff

            ListView {
                id: chatList
                model: assistant ? assistant.messages : []
                spacing: 8
                onCountChanged: Qt.callLater(function() { positionViewAtEnd() })

                delegate: Rectangle {
                    height: bubbleLabel.implicitHeight + 20
                    radius: 14
                    color: (modelData && modelData.role === "user") ? Theme.accent : Theme.bgPanel
                    width: Math.min(ListView.view.width * 0.8, bubbleLabel.implicitWidth + 20)
                    anchors.right: (modelData && modelData.role === "user") ? parent.right : undefined
                    anchors.left: (modelData && modelData.role === "user") ? undefined : parent.left

                    Label {
                        id: bubbleLabel
                        anchors.fill: parent
                        anchors.margins: 10
                        text: modelData.text
                        color: Theme.textMain
                        wrapMode: Text.Wrap
                        font.pixelSize: 14
                    }
                }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            height: 52
            radius: 26
            color: Theme.bgPanel2
            border.color: Theme.border
            border.width: 1

            RowLayout {
                anchors.fill: parent
                anchors.margins: 6
                spacing: 4

                TextField {
                    id: input
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    placeholderText: (assistant && assistant.busy) ? "Подождите..." : "Введите запрос..."
                    enabled: assistant ? !assistant.busy : true
                    color: Theme.textMain
                    font.pixelSize: 15
                    background: null
                    onAccepted: {
                        if (assistant) assistant.sendTextQuery(text)
                        text = ""
                    }
                }

                Rectangle {
                    width: 40; height: 40
                    radius: 20
                    color: (assistant && assistant.busy)
                         ? Theme.bgPanel
                         : (input.text.trim().length > 0 ? Theme.accent : Theme.bgPanel)

                    Label {
                        anchors.centerIn: parent
                        text: "→"
                        color: (input.text.trim().length > 0 && !(assistant && assistant.busy))
                             ? "white" : Theme.textMuted
                        font.pixelSize: 18
                    }

                    MouseArea {
                        anchors.fill: parent
                        enabled: assistant
                                 ? (!assistant.busy && input.text.trim().length > 0)
                                 : (input.text.trim().length > 0)
                        onClicked: {
                            if (assistant) assistant.sendTextQuery(input.text)
                            input.text = ""
                        }
                    }
                }
            }
        }
    }
}