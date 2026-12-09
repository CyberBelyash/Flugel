import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtMultimedia
import "."

ApplicationWindow {
    id: root
    visible: true
    width: 460
    height: 720
    flags: Qt.FramelessWindowHint | Qt.Window
    color: "transparent"

    // Заголовок
    Rectangle {
        id: titleBar
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        height: 40
        color: Theme.bgPanel2
        radius: 12

        Rectangle {
            anchors.bottom: parent.bottom
            anchors.left: parent.left
            anchors.right: parent.right
            height: 12
            color: Theme.bgPanel2
        }

        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 16
            anchors.rightMargin: 8

            Label {
                text: "🎙 Flugel"
                color: Theme.textMain
                font.pixelSize: 14
                font.bold: true
            }

            // Кнопка логи в шапке
            Rectangle {
                id: logToggle
                width: 70; height: 24
                radius: 12
                color: Theme.bgPanel
                border.color: Theme.accent
                Layout.alignment: Qt.AlignVCenter

                Label {
                    anchors.centerIn: parent
                    text: logOverlay.expanded ? "▾ Логи" : "▸ Логи"
                    color: Theme.accentHi
                    font.pixelSize: 10
                }
                MouseArea {
                    anchors.fill: parent
                    onClicked: logOverlay.expanded = !logOverlay.expanded
                }
            }

            Item { Layout.fillWidth: true }

            Button {
                text: "—"
                onClicked: root.showMinimized()
                background: Rectangle {
                    color: parent.hovered ? Theme.bgPanel : "transparent"
                    radius: 6
                }
                contentItem: Label {
                    text: parent.text
                    color: Theme.textMuted
                    font.pixelSize: 14
                }
                width: 32; height: 32
            }
            Button {
                text: "✕"
                onClicked: root.close()
                background: Rectangle {
                    color: parent.hovered ? Theme.error : "transparent"
                    radius: 6
                }
                contentItem: Label {
                    text: parent.text
                    color: parent.parent.hovered ? "white" : Theme.textMuted
                    font.pixelSize: 14
                }
                width: 32; height: 32
            }
        }

        MouseArea {
            anchors.fill: parent
            property point pressPos
            onPressed: pressPos = Qt.point(mouse.x, mouse.y)
            onPositionChanged: {
                if (pressed) {
                    root.x += mouse.x - pressPos.x
                    root.y += mouse.y - pressPos.y
                }
            }
            z: -1
        }
    }

    // Основная область под шапкой
    Rectangle {
        anchors.top: titleBar.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        color: Theme.bgDark
        radius: 12

        StackView {
            id: stack
            anchors.fill: parent
            anchors.topMargin: 4
            initialItem: mainScreen
        }
    }

    Component { id: mainScreen; MainScreen { onOpenSettings: stack.push(settingsScreen) } }
    Component { id: settingsScreen; SettingsScreen { onBack: stack.pop() } }

    // tts
    MediaPlayer {
        id: ttsPlayer
        audioOutput: AudioOutput { volume: 1.0 }
        onErrorOccurred: function(error, errorString) {
            console.warn("TTS error:", error, errorString)
        }
        onPlaybackStateChanged: console.log("TTS playback:", playbackState)
        onMediaStatusChanged: console.log("TTS media status:", mediaStatus)
        onSourceChanged: console.log("TTS source:", source)
    }

    Connections {
        target: assistant
        function onAudioReady(path) {
            var url = "file:///" + path.replace(/\\/g, "/")
            ttsPlayer.source = url
            ttsPlayer.play()
        }
        function onErrorRaised(msg) { errorToast.show(msg) }
    }

    // Логи
    LogOverlay {
        id: logOverlay
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: titleBar.bottom
        anchors.bottom: parent.bottom
        z: 2000
        Connections {
            target: assistant
            function onLogAdded(line) { logOverlay.appendLine(line) }
        }
    }

    // Тост ошибок
    Rectangle {
        id: errorToast
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 80
        width: Math.min(parent.width - 40, toastLabel.implicitWidth + 40)
        height: toastLabel.implicitHeight + 24
        radius: 10
        color: Theme.error
        opacity: 0
        visible: opacity > 0
        z: 3000

        function show(text) {
            toastLabel.text = text
            opacity = 1
            hideTimer.restart()
        }

        Label {
            id: toastLabel
            anchors.centerIn: parent
            color: "white"
            font.pixelSize: 13
            wrapMode: Text.Wrap
            width: parent.width - 40
        }

        Timer { id: hideTimer; interval: 4000; onTriggered: errorToast.opacity = 0 }
        Behavior on opacity { NumberAnimation { duration: 200 } }
    }
}