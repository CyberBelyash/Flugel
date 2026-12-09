import QtQuick
import QtQuick.Controls
import "."

Item {
    id: overlay
    property bool expanded: false

    Rectangle {
        id: panel
        anchors.fill: parent
        visible: overlay.expanded
        color: Theme.bgDark
        opacity: 0.97
        radius: 12
        border.color: Theme.border
        border.width: 1

        Behavior on opacity { NumberAnimation { duration: 200 } }

        Flickable {
            id: logFlick
            anchors.fill: parent
            anchors.margins: 8
            clip: true
            contentHeight: logArea.implicitHeight
            flickableDirection: Flickable.VerticalFlick
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

            TextArea {
                id: logArea
                width: logFlick.width
                readOnly: true
                wrapMode: TextArea.Wrap
                color: Theme.logText
                font.family: "Consolas"
                font.pixelSize: 11
                background: null
            }
        }
    }

    function appendLine(line) {
        logArea.text += line + "\n"
        logFlick.contentY = Math.max(0, logFlick.contentHeight - logFlick.height)
    }
}