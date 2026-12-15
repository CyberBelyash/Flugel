import QtQuick
import QtQuick.Controls
import QtQuick.Window
import "."

ComboBox {
    id: control
    readonly property bool popupOpen: popup.visible
    implicitHeight: 40
    implicitWidth: 240
    leftPadding: 12
    rightPadding: 32
    hoverEnabled: true
    contentItem: Text {
        text: control.currentIndex >= 0 && control.model[control.currentIndex]
              ? control.model[control.currentIndex].name : "По умолчанию"
        font.pixelSize: 13
        color: Theme.textMain
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }
    indicator: Text {
        x: control.width - width - 12
        y: (control.height - height) / 2
        text: control.popup.visible ? "▴" : "▾"
        color: Theme.accentHi
        font.pixelSize: 16
    }
    background: Rectangle {
        radius: 8
        color: Theme.bgDark
        border.color: control.activeFocus || control.popup.visible ? Theme.accent : Theme.border
    }
    delegate: ItemDelegate {
        id: option
        required property int index
        required property var modelData
        width: control.width - 8
        height: 36
        contentItem: Text {
            text: option.modelData.name
            color: Theme.textMain
            font.pixelSize: 12
            leftPadding: 8
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
        }
        background: Rectangle {
            radius: 6
            color: option.highlighted || option.hovered ? Theme.bgPanel2 : Theme.bgPanel
        }
        highlighted: control.highlightedIndex === index
    }
    popup: Popup {
        y: control.mapToItem(null, 0, 0).y + control.height + height + 4 > control.Window.height
           && control.mapToItem(null, 0, 0).y > height
           ? -height - 4 : control.height + 4
        width: control.width
        height: Math.min(280, list.contentHeight + 8)
        padding: 4
        background: Rectangle {
            radius: 9
            color: Theme.bgPanel
            border.color: Theme.border
        }
        contentItem: ListView {
            id: list
            clip: true
            model: control.popup.visible ? control.delegateModel : null
            currentIndex: control.highlightedIndex
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
        }
    }
}
