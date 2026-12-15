import QtQuick

Item {
    id: icon
    property bool directory: false
    property bool expanded: false
    property color tint: "#CE93D8"
    implicitWidth: 18
    implicitHeight: 18

    onDirectoryChanged: drawing.requestPaint()
    onExpandedChanged: drawing.requestPaint()
    onTintChanged: drawing.requestPaint()
    Canvas {
        id: drawing
        anchors.fill: parent
        onPaint: {
            var c = getContext("2d")
            c.clearRect(0, 0, width, height)
            c.strokeStyle = icon.tint
            c.fillStyle = icon.tint
            c.lineWidth = 1.4
            c.lineJoin = "round"
            c.beginPath()
            if (icon.directory) {
                c.moveTo(2, 5)
                c.lineTo(2, 3.5)
                c.lineTo(7, 3.5)
                c.lineTo(9, 5.5)
                c.lineTo(15.5, 5.5)
                c.lineTo(15.5, 14)
                c.lineTo(2, 14)
                c.closePath()
                c.globalAlpha = 0.18
                c.fill()
                c.globalAlpha = 1
                c.stroke()
                if (icon.expanded) {
                    c.beginPath()
                    c.moveTo(2, 8)
                    c.lineTo(15.5, 8)
                    c.stroke()
                }
            } else {
                c.moveTo(4, 2)
                c.lineTo(10, 2)
                c.lineTo(14, 6)
                c.lineTo(14, 16)
                c.lineTo(4, 16)
                c.closePath()
                c.stroke()
                c.beginPath()
                c.moveTo(10, 2)
                c.lineTo(10, 6)
                c.lineTo(14, 6)
                c.stroke()
            }
        }
    }
}
