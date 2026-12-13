import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtMultimedia
import "."

ApplicationWindow {
    id: root
    required property var controller
    visible: true
    width: Math.min(1440, Screen.width * 0.96)
    height: Math.min(920, Screen.height * 0.92)
    minimumWidth: 980
    minimumHeight: 640
    title: "Flugel"
    color: Theme.bgDark

    // controller может прийти с задержкой — все обращения к нему защищены.
    readonly property bool controllerReady: root.controller !== null
                                             && root.controller !== undefined
    readonly property bool startupComplete: root.controllerReady
                                            ? !!root.controller.startupComplete
                                            : false

    Rectangle {
        anchors.fill: parent
        visible: !root.startupComplete
        z: 100
        color: Theme.startupLogBackground

        ListView {
            anchors.fill: parent
            anchors.margins: 18
            clip: true
            spacing: 2
            verticalLayoutDirection: ListView.BottomToTop
            boundsBehavior: Flickable.StopAtBounds
            model: root.controllerReady ? (root.controller.startupLines || []) : []
            delegate: Text {
                required property string modelData
                width: ListView.view.width
                text: modelData
                color: Theme.startupLogText
                font.family: "Consolas"
                font.pixelSize: 11
                wrapMode: Text.Wrap
            }
        }
    }

    property int activePage: 0
    readonly property var pageTitles: [
        "Диалог", "Приложения", "База документов", "Логи", "Настройки"
    ]

    RowLayout {
        anchors.fill: parent
        spacing: 0
        visible: root.startupComplete

        Rectangle {
            Layout.preferredWidth: Math.max(216, Math.min(256, root.width * 0.19))
            Layout.fillHeight: true
            color: Theme.bgPanel

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 20
                spacing: 22

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 10
                    Rectangle {
                        width: 34
                        height: 34
                        radius: 11
                        color: Theme.accent
                        Label {
                            anchors.centerIn: parent
                            text: "F"
                            color: "white"
                            font.pixelSize: 20
                            font.bold: true
                        }
                    }
                    Label {
                        text: "flugel"
                        color: Theme.textMain
                        font.pixelSize: 22
                        font.bold: true
                    }
                }

                Label {
                    Layout.fillWidth: true
                    text: "РАБОЧЕЕ ПРОСТРАНСТВО"
                    color: Theme.textMuted
                    font.pixelSize: 10
                    font.bold: true
                }

                Repeater {
                    model: [
                        { title: "Диалог", icon: "◌" },
                        { title: "Приложения", icon: "▦" },
                        { title: "База документов", icon: "▤" },
                        { title: "Логи", icon: "≡" },
                        { title: "Настройки", icon: "⚙" }
                    ]
                    delegate: Button {
                        required property int index
                        required property var modelData
                        Layout.fillWidth: true
                        Layout.preferredHeight: 46
                        text: modelData.title
                        highlighted: root.activePage === index
                        onClicked: {
                            root.activePage = index
                            if (!root.controllerReady) return
                            if (index === 2) root.controller.loadDocuments()
                            if (index === 1) root.controller.loadApps()
                            if (index === 3) root.controller.loadLogs()
                            if (index === 4) root.controller.refreshHealth()
                        }
                        background: Rectangle {
                            radius: 10
                            color: parent.highlighted ? Theme.bgPanel2 : (parent.hovered ? "#1c1725" : "transparent")
                            border.color: parent.highlighted ? Theme.border : "transparent"
                        }
                        contentItem: RowLayout {
                            spacing: 12
                            Label {
                                text: modelData.icon
                                color: parent.parent.highlighted ? Theme.accentHi : Theme.textMuted
                                font.pixelSize: 18
                                Layout.preferredWidth: 24
                                horizontalAlignment: Text.AlignHCenter
                            }
                            Label {
                                text: modelData.title
                                color: parent.parent.highlighted ? Theme.textMain : Theme.textMuted
                                font.pixelSize: 14
                                Layout.fillWidth: true
                                verticalAlignment: Text.AlignVCenter
                            }
                        }
                    }
                }

                Item { Layout.fillHeight: true }

                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 74
                    radius: 12
                    color: Theme.bgDark

                    // Безопасный статус: controller может быть ещё null.
                    readonly property bool anyServiceUp: root.controllerReady
                        ? Object.values(root.controller.services || {}).some(function(s) { return s })
                        : false

                    RowLayout {
                        anchors.fill: parent
                        anchors.margins: 12
                        spacing: 10
                        Rectangle {
                            width: 9
                            height: 9
                            radius: 5
                            color: parent.parent.anyServiceUp ? Theme.success : Theme.error
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 3
                            Label {
                                text: "Статус системы"
                                color: Theme.textMain
                                font.pixelSize: 12
                                font.bold: true
                            }
                            Label {
                                text: root.controllerReady ? (root.controller.status || "") : "Ожидание…"
                                color: Theme.textMuted
                                font.pixelSize: 10
                                elide: Text.ElideRight
                                Layout.fillWidth: true
                            }
                        }
                    }
                }
            }
        }

        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 82
                color: Theme.bgDark
                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 28
                    anchors.rightMargin: 28
                    Label {
                        text: root.pageTitles[root.activePage]
                        color: Theme.textMain
                        font.pixelSize: 24
                        font.bold: true
                        Layout.fillWidth: true
                    }
                    Button {
                        visible: root.activePage === 0
                        text: "＋  Новый чат"
                        enabled: root.controllerReady
                        onClicked: if (root.controllerReady) root.controller.newChat()
                        background: Rectangle {
                            radius: 9
                            color: parent.hovered ? Theme.bgPanel2 : Theme.bgPanel
                            border.color: Theme.border
                        }
                        contentItem: Label {
                            text: parent.text
                            color: Theme.textMain
                            font.pixelSize: 12
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                        }
                    }
                    Rectangle {
                        Layout.preferredWidth: 230
                        Layout.preferredHeight: 38
                        radius: 19
                        color: Theme.bgPanel
                        readonly property bool anyServiceUp: root.controllerReady
                            ? Object.values(root.controller.services || {}).some(function(s) { return s })
                            : false
                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 12
                            spacing: 8
                            Rectangle {
                                width: 8
                                height: 8
                                radius: 4
                                color: parent.parent.anyServiceUp ? Theme.success : Theme.error
                            }
                            Label {
                                Layout.fillWidth: true
                                text: root.controllerReady ? (root.controller.status || "") : "Ожидание…"
                                color: Theme.textMuted
                                font.pixelSize: 11
                                elide: Text.ElideRight
                            }
                        }
                    }
                    Button {
                        text: "↻"
                        enabled: root.controllerReady
                        onClicked: if (root.controllerReady) root.controller.refreshHealth()
                        background: Rectangle {
                            radius: 9
                            color: parent.hovered ? Theme.bgPanel2 : "transparent"
                        }
                        contentItem: Label {
                            text: parent.text
                            color: Theme.textMuted
                            font.pixelSize: 20
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                        }
                    }
                }
            }

            // Loader создаёт страницу только когда controller готов,
            // и присваивает ему controller в onLoaded.
            // Это полностью убирает TypeError "Cannot read property ... of null"
            // в SettingsScreen и других экранах.
            Loader {
                id: pageLoader
                Layout.fillWidth: true
                Layout.fillHeight: true
                active: root.controllerReady
                source: {
                    if (!root.controllerReady) return ""
                    switch (root.activePage) {
                    case 0: return "MainScreen.qml"
                    case 1: return "ApplicationsScreen.qml"
                    case 2: return "DocumentsScreen.qml"
                    case 3: return "LogsScreen.qml"
                    case 4: return "SettingsScreen.qml"
                    default: return ""
                    }
                }
                onLoaded: {
                    if (item) item.controller = root.controller
                }
                Connections {
                    target: root
                    function onControllerChanged() {
                        if (pageLoader.item) pageLoader.item.controller = root.controller
                    }
                }
            }
        }
    }

    MediaPlayer {
        id: ttsPlayer
        audioOutput: AudioOutput { volume: 1.0 }
        onErrorOccurred: function(error, errorString) {
            if (root.controllerReady) root.controller.errorRaised("Не удалось воспроизвести ответ: " + errorString)
        }
    }

    Connections {
        target: root.controller
        function onAudioReady(url) {
            ttsPlayer.stop()
            ttsPlayer.source = url
            ttsPlayer.play()
        }
        function onErrorRaised(message) {
            errorPopup.message = message
            errorPopup.open()
        }
    }

    Popup {
        id: errorPopup
        property string message: ""
        anchors.centerIn: Overlay.overlay
        width: Math.min(root.width - 80, 460)
        padding: 16
        modal: false
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        background: Rectangle {
            radius: 12
            color: Theme.error
        }
        contentItem: Label {
            text: errorPopup.message
            color: "white"
            wrapMode: Text.Wrap
            font.pixelSize: 13
        }
        Timer {
            running: errorPopup.opened
            interval: 4500
            onTriggered: errorPopup.close()
        }
    }
}