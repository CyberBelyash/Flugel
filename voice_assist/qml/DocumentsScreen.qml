import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "."

Item {
    id: screen
    property var controller
    property var selectedPoint: null
    property var selectedFile: null

    function selectFile(file) {
        selectedFile = file
        selectedPoint = null
        if (!file || file.is_directory) return
        for (var i = 0; i < screen.controller.documents.length; i++) {
            var point = screen.controller.documents[i]
            var path = point.metadata.relative_path || ""
            if (path === file.relative_path) {
                selectedPoint = point
                return
            }
        }
    }

    function selectNearest(x, y) {
        if (!screen.controller.documents.length) return
        var inset = 24
        var plotWidth = Math.max(documentCanvas.width - inset * 2, 1)
        var plotHeight = Math.max(documentCanvas.height - inset * 2, 1)
        var nearest = null
        var nearestDistance = 18 * 18
        for (var i = 0; i < screen.controller.documents.length; i++) {
            var point = screen.controller.documents[i]
            var px = inset + Number(point.x || 0) * plotWidth
            var py = inset + (1 - Number(point.y || 0)) * plotHeight
            var distance = (px - x) * (px - x) + (py - y) * (py - y)
            if (distance < nearestDistance) {
                nearest = point
                nearestDistance = distance
            }
        }
        if (nearest) {
            selectedPoint = nearest
            selectedFile = null
            var pointPath = nearest.metadata.relative_path || ""
            for (var j = 0; j < screen.controller.workspaceFiles.length; j++) {
                var file = screen.controller.workspaceFiles[j]
                if (file.relative_path === pointPath) {
                    selectedFile = file
                    break
                }
            }
        }
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 28
        anchors.rightMargin: 28
        anchors.bottomMargin: 24
        spacing: 16

        Rectangle {
            Layout.preferredWidth: 218
            Layout.minimumWidth: 170
            Layout.fillHeight: true
            radius: 16
            color: Theme.bgPanel
            border.color: Theme.border

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 12
                spacing: 10

                Label {
                    Layout.fillWidth: true
                    text: "ПРОВОДНИК"
                    color: Theme.textMuted
                    font.pixelSize: 10
                    font.bold: true
                    elide: Text.ElideRight
                }
                Label {
                    Layout.fillWidth: true
                    text: screen.controller.workspaceFiles.length + " элементов"
                    color: Theme.textMuted
                    font.pixelSize: 10
                }
                ListView {
                    id: workspaceFileList
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    spacing: 2
                    model: screen.controller.workspaceFiles
                    ScrollBar.vertical: ScrollBar {}

                    delegate: Rectangle {
                        required property var modelData
                        width: workspaceFileList.width
                        height: 27
                        radius: 5
                        property color rowColor: Theme.actionColor(modelData.action || "nothing")
                        color: Qt.rgba(rowColor.r, rowColor.g, rowColor.b,
                                       modelData.is_directory ? 0.08 : 0.24)
                        border.color: screen.selectedFile
                                      && screen.selectedFile.relative_path === modelData.relative_path
                                      ? Theme.accentHi : "transparent"
                        border.width: 1

                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 7 + Math.min(modelData.depth || 0, 5) * 9
                            anchors.rightMargin: 5
                            spacing: 4
                            Label {
                                text: modelData.is_directory ? "▸" : "·"
                                color: rowColor
                                font.pixelSize: 13
                            }
                            Label {
                                Layout.fillWidth: true
                                text: modelData.name
                                color: Theme.textMain
                                font.pixelSize: 10
                                elide: Text.ElideMiddle
                            }
                        }
                        MouseArea {
                            anchors.fill: parent
                            onClicked: screen.selectFile(modelData)
                        }
                        ToolTip.visible: hovered.hovered
                        ToolTip.text: modelData.relative_path
                        HoverHandler { id: hovered }
                    }
                    Label {
                        anchors.centerIn: parent
                        visible: screen.controller.workspaceFiles.length === 0
                        text: "Файлов нет"
                        color: Theme.textMuted
                        font.pixelSize: 11
                    }
                }
            }
        }

        Rectangle {
            Layout.minimumWidth: 220
            Layout.fillWidth: true
            Layout.fillHeight: true
            radius: 16
            color: Theme.bgPanel
            border.color: Theme.border
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 18
                spacing: 12
                RowLayout {
                    Layout.fillWidth: true
                    Label {
                        Layout.fillWidth: true
                        text: screen.controller.documents.length + " точек в индексе"
                        color: Theme.textMuted
                        font.pixelSize: 11
                    }
                    Button {
                        text: "↻"
                        onClicked: screen.controller.loadDocuments()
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
                Canvas {
                    id: documentCanvas
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    onPaint: {
                        var context = getContext("2d")
                        context.clearRect(0, 0, width, height)
                        var inset = 24
                        var plotWidth = Math.max(width - inset * 2, 1)
                        var plotHeight = Math.max(height - inset * 2, 1)
                        for (var i = 0; i < screen.controller.documents.length; i++) {
                            var point = screen.controller.documents[i]
                            var x = inset + Number(point.x || 0) * plotWidth
                            var y = inset + (1 - Number(point.y || 0)) * plotHeight
                            context.beginPath()
                            context.arc(x, y, point.action === "nothing" ? 5 : 6, 0, Math.PI * 2)
                            context.fillStyle = Theme.actionColor(point.action || "nothing")
                            context.fill()
                            context.strokeStyle = "#ede7f6"
                            context.lineWidth = 1
                            context.stroke()
                        }
                    }
                    MouseArea {
                        anchors.fill: parent
                        onClicked: function(mouse) { screen.selectNearest(mouse.x, mouse.y) }
                    }
                    Label {
                        anchors.centerIn: parent
                        visible: screen.controller.documents.length === 0
                        text: "В индексе пока нет файлов"
                        color: Theme.textMuted
                        font.pixelSize: 13
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    Repeater {
                        model: [
                            { action: "nothing", label: "Без действия" },
                            { action: "read", label: "Чтение" },
                            { action: "create", label: "Создание" },
                            { action: "update", label: "Обновление" },
                            { action: "delete", label: "Удаление" }
                        ]
                        delegate: Label {
                            required property var modelData
                            text: "● " + modelData.label
                            color: Theme.actionColor(modelData.action)
                            font.pixelSize: 10
                        }
                    }
                }
            }
        }

        Rectangle {
            Layout.preferredWidth: 260
            Layout.minimumWidth: 200
            Layout.fillHeight: true
            radius: 16
            color: Theme.bgPanel
            border.color: Theme.border
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 18
                spacing: 12
                Label {
                    text: "МЕТАДАННЫЕ"
                    color: Theme.textMuted
                    font.pixelSize: 10
                    font.bold: true
                }
                Label {
                    Layout.fillWidth: true
                    text: screen.selectedPoint
                          ? (screen.selectedPoint.metadata.name || "Документ")
                          : (screen.selectedFile ? screen.selectedFile.name : "Выберите файл или точку")
                    color: Theme.textMain
                    font.pixelSize: 16
                    font.bold: true
                    wrapMode: Text.Wrap
                }
                Label {
                    Layout.fillWidth: true
                    text: screen.selectedPoint
                          ? (screen.selectedPoint.metadata.relative_path || screen.selectedPoint.metadata.path || "Путь не указан")
                          : (screen.selectedFile
                             ? screen.selectedFile.relative_path
                             : "Выберите файл в проводнике или точку на графике")
                    color: Theme.textMuted
                    font.pixelSize: 11
                    wrapMode: Text.Wrap
                }
                Rectangle {
                    Layout.fillWidth: true
                    height: 1
                    color: Theme.border
                }
                Label {
                    Layout.fillWidth: true
                    text: {
                        if (!screen.selectedPoint && !screen.selectedFile) return ""
                        var metadata = screen.selectedPoint ? screen.selectedPoint.metadata : screen.selectedFile
                        var size = Number(metadata.size || 0)
                        var sizeText = size < 1024 ? size + " Б"
                                     : size < 1048576 ? (size / 1024).toFixed(1) + " КБ"
                                     : (size / 1048576).toFixed(1) + " МБ"
                        var modified = metadata.mtime_ns
                                       ? new Date(metadata.mtime_ns / 1e6).toLocaleString()
                                       : "—"
                        var action = screen.selectedPoint
                                     ? screen.selectedPoint.action
                                     : screen.selectedFile.action
                        var actionLabel = action === "read" ? "чтение"
                                        : action === "create" ? "создание"
                                        : action === "update" ? "обновление"
                                        : action === "delete" ? "удаление"
                                        : "без действия"
                        return "Размер: " + sizeText + "\nИзменён: " + modified
                               + "\nДействие: " + actionLabel
                               + (screen.selectedPoint
                                  ? "\nИспользование: " + (screen.selectedPoint.used ? "последний запрос" : "не использовался")
                                  : "")
                    }
                    color: Theme.textMuted
                    font.pixelSize: 11
                    lineHeight: 1.5
                    wrapMode: Text.Wrap
                }
                Rectangle {
                    Layout.fillWidth: true
                    height: 1
                    color: Theme.border
                }
                Label {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    text: screen.selectedPoint
                          ? (screen.selectedPoint.preview || "Для этого документа нет текстового превью.")
                          : (screen.selectedFile
                             ? (screen.selectedFile.is_directory
                                ? "Папка рабочего пространства."
                                : screen.selectedFile.indexed
                                  ? "Текстовый документ."
                                  : "Файл не входит в текстовый индекс.")
                             : " ")
                    color: Theme.textMuted
                    font.pixelSize: 11
                    wrapMode: Text.Wrap
                    elide: Text.ElideRight
                }
            }
        }
    }

    Connections {
        target: screen.controller
        function onDocumentsChanged() { documentCanvas.requestPaint() }
    }
}
