import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "."

Item {
    id: screen
    property var controller
    property string filterText: ""

    ColumnLayout {
        anchors.fill: parent
        anchors.leftMargin: 28
        anchors.rightMargin: 28
        anchors.bottomMargin: 24
        spacing: 16

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 66
            radius: 12
            color: Theme.bgPanel
            border.color: Theme.border
            RowLayout {
                anchors.fill: parent
                anchors.margins: 12
                spacing: 10
                TextField {
                    Layout.fillWidth: true
                    placeholderText: "Поиск разрешённого приложения…"
                    text: screen.filterText
                    onTextChanged: screen.filterText = text
                    color: Theme.textMain
                    placeholderTextColor: Theme.textMuted
                    font.pixelSize: 13
                    background: Rectangle {
                        radius: 8
                        color: Theme.bgDark
                    }
                }
                Label {
                    text: screen.controller.apps.length + " приложений"
                    color: Theme.textMuted
                    font.pixelSize: 11
                }
                Button {
                    text: "↻"
                    onClicked: screen.controller.loadApps()
                    background: Rectangle {
                        radius: 8
                        color: parent.hovered ? Theme.bgPanel2 : Theme.bgDark
                    }
                    contentItem: Label {
                        text: parent.text
                        color: Theme.textMuted
                        font.pixelSize: 18
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                }
            }
        }

        Label {
            Layout.fillWidth: true
            text: screen.controller.status
            color: Theme.textMuted
            font.pixelSize: 11
            elide: Text.ElideRight
        }

        ListView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 10
            model: screen.controller.apps
            delegate: Rectangle {
                required property var modelData
                width: ListView.view.width
                height: modelData.name.toLocaleLowerCase().includes(screen.filterText.trim().toLocaleLowerCase()) ? 68 : 0
                visible: height > 0
                radius: 12
                color: Theme.bgPanel
                border.color: Theme.border
                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 16
                    anchors.rightMargin: 16
                    spacing: 12
                    Rectangle {
                        width: 38
                        height: 38
                        radius: 11
                        color: Theme.bgPanel2
                        Label {
                            anchors.centerIn: parent
                            text: modelData.name ? [...modelData.name][0].toLocaleUpperCase() : "?"
                            color: Theme.accentHi
                            font.pixelSize: 16
                            font.bold: true
                        }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 3
                        Label {
                            text: modelData.name
                            color: Theme.textMain
                            font.pixelSize: 13
                            font.bold: true
                        }
                        Label {
                            text: modelData.source === "PATH" ? "Добавлено из PATH" : "Разрешено в apps.json"
                            color: Theme.textMuted
                            font.pixelSize: 10
                        }
                    }
                    Button {
                        text: "Запустить"
                        onClicked: screen.controller.launchApp(modelData.name)
                        background: Rectangle {
                            radius: 8
                            color: parent.hovered ? Theme.accent : Theme.bgPanel2
                        }
                        contentItem: Label {
                            text: parent.text
                            color: Theme.textMain
                            font.pixelSize: 11
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                        }
                    }
                }
            }
            Label {
                anchors.centerIn: parent
                visible: screen.controller.apps.length === 0
                text: "Список приложений недоступен или пуст"
                color: Theme.textMuted
                font.pixelSize: 13
            }
        }
    }

}
