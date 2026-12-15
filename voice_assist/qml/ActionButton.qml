import QtQuick
import QtQuick.Controls
import "."

Button {
    id: control
    property bool primary: false
    implicitWidth: Math.max(38, control.text.length * 8 + 24)
    implicitHeight: 36
    padding: 0
    hoverEnabled: true
    background: Rectangle {
        radius: 9
        color: !control.enabled ? Theme.bgDark
             : control.primary ? (control.hovered ? Theme.accentHi : Theme.accent)
             : control.hovered ? Theme.bgPanel2 : Theme.bgDark
        border.color: control.activeFocus ? Theme.accentHi : Theme.border
    }
    contentItem: Label {
        id: caption
        text: control.text
        color: control.primary && control.enabled ? "white" : Theme.textMain
        font.pixelSize: 13
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }
}
