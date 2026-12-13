pragma Singleton
import QtQuick

QtObject {
    readonly property color bgDark:    "#0B0910"
    readonly property color bgPanel:   "#16121F"
    readonly property color bgPanel2:  "#211A2E"
    readonly property color accent:    "#9C27B0"
    readonly property color accentHi:  "#CE93D8"
    readonly property color textMain:  "#EDE7F6"
    readonly property color textMuted: "#8E7AA8"
    readonly property color logText:   "#B39DDB"
    readonly property color startupLogText: "#FFB3D9"
    readonly property color startupLogBackground: "#3A1557"
    readonly property color border:    "#2A1F3D"
    readonly property color success:   "#4CAF50"
    readonly property color error:     "#B71C1C"

    function actionColor(action) {
        switch (action) {
        case "read": return "#F8BBD0"
        case "create": return "#FF9800"
        case "update": return "#F44336"
        case "delete": return "#B3E5FC"
        default: return "#9C27B0"
        }
    }
}