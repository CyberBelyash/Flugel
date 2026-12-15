import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "."

Item {
    id: screen
    property var controller
    property string filterText: ""
    readonly property var filteredApps: {
        var query = filterText.trim().toLocaleLowerCase()
        var apps = controller ? (controller.apps || []) : []
        return apps.filter(function(app) {
            return (app.name || "").toLocaleLowerCase().includes(query)
        })
    }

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
                    id: searchField
                    objectName: "appSearch"
                    Layout.fillWidth: true
                    Layout.preferredHeight: 40
                    placeholderText: ""
                    text: screen.filterText
                    onTextChanged: screen.filterText = text
                    color: Theme.textMain
                    placeholderTextColor: Theme.textMuted
                    font.pixelSize: 13
                    Label {
                        anchors.fill: parent
                        anchors.leftMargin: 12
                        visible: !searchField.text && !searchField.activeFocus
                        text: "Поиск разрешённого приложения…"
                        color: Theme.textMuted
                        verticalAlignment: Text.AlignVCenter
                        font.pixelSize: 13
                    }
                    background: Rectangle {
                        radius: 8
                        color: Theme.bgDark
                        border.color: searchField.activeFocus ? Theme.accent : Theme.border
                    }
                }
                Label {
                    text: screen.filteredApps.length + " / " + screen.controller.apps.length
                    color: Theme.textMuted
                    font.pixelSize: 11
                }
                ActionButton {
                    objectName: "appsRefresh"
                    text: "↻"
                    Layout.preferredWidth: 40
                    Layout.preferredHeight: 38
                    onClicked: screen.controller.loadApps()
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
            model: screen.filteredApps
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
            delegate: Rectangle {
                required property var modelData
                objectName: "appCard:" + modelData.name
                width: ListView.view.width
                height: 68
                radius: 12
                color: Theme.bgPanel
                border.color: Theme.border
                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 16
                    anchors.rightMargin: 16
                    spacing: 12
                    Rectangle {
                        Layout.preferredWidth: 38
                        Layout.preferredHeight: 38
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
                            Layout.fillWidth: true
                            text: modelData.name
                            color: Theme.textMain
                            font.pixelSize: 13
                            font.bold: true
                            elide: Text.ElideRight
                        }
                        Label {
                            text: modelData.source === "PATH" ? "Добавлено из PATH" : "Разрешено в apps.json"
                            color: Theme.textMuted
                            font.pixelSize: 10
                        }
                    }
                    ActionButton {
                        objectName: "launchApp:" + modelData.name
                        text: "Запустить"
                        Layout.preferredWidth: 96
                        Layout.preferredHeight: 36
                        onClicked: screen.controller.launchApp(modelData.name)
                    }
                }
            }
            Label {
                anchors.centerIn: parent
                visible: screen.filteredApps.length === 0
                text: screen.filterText ? "Ничего не найдено" : "Список приложений недоступен или пуст"
                color: Theme.textMuted
                font.pixelSize: 13
            }
        }
    }

}
