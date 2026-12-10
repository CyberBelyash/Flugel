import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "."

Item {
    id: screen
    property var controller

    Rectangle {
        anchors.fill: parent
        anchors.leftMargin: 28
        anchors.rightMargin: 28
        anchors.bottomMargin: 24
        radius: 16
        color: Theme.bgPanel
        border.color: Theme.border

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 20
            spacing: 12

            RowLayout {
                Layout.fillWidth: true
                Label {
                    Layout.fillWidth: true
                    text: "Журнал работы"
                    color: Theme.textMain
                    font.pixelSize: 16
                    font.bold: true
                }
                Button {
                    text: "Обновить"
                    onClicked: screen.controller.loadLogs()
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

            Label {
                Layout.fillWidth: true
                text: screen.controller.logsMessage || "Последние записи журнала Flugel"
                color: Theme.textMuted
                font.pixelSize: 11
                elide: Text.ElideRight
            }

            ScrollView {
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true

                TextArea {
                    text: screen.controller.logs
                    readOnly: true
                    selectByMouse: true
                    wrapMode: TextEdit.NoWrap
                    color: Theme.logText
                    font.family: "Consolas"
                    font.pixelSize: 11
                    background: Rectangle {
                        radius: 8
                        color: Theme.bgDark
                    }
                    placeholderText: "Записей пока нет"
                    placeholderTextColor: Theme.textMuted
                }
            }
        }
    }
}
