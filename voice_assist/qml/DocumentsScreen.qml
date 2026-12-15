import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "."

Item {
    id: screen
    objectName: "documentsScreen"
    property var controller
    property var selectedPoint: null
    property var selectedFile: null
    property var expandedPaths: ({})
    property var visibleFiles: []
    property string filterText: ""

    // Безопасный доступ: controller может быть undefined на этапе создания.
    readonly property var filesModel: screen.controller
        ? (screen.controller.workspaceFiles || [])
        : []
    readonly property var docsModel: screen.controller
        ? (screen.controller.documents || [])
        : []

    function rebuildTree() {
        var entries = screen.filesModel || []
        var nodes = {}
        var roots = []
        for (var i = 0; i < entries.length; ++i) {
            var entry = entries[i]
            nodes[entry.relative_path] = { file: entry, children: [] }
        }
        for (var key in nodes) {
            var slash = key.lastIndexOf("/")
            var parent = slash < 0 ? null : nodes[key.slice(0, slash)]
            if (parent) parent.children.push(nodes[key])
            else roots.push(nodes[key])
        }
        var query = filterText.trim().toLocaleLowerCase()
        var result = []
        function visit(nodesAtLevel, depth) {
            nodesAtLevel.sort(function(a, b) {
                if (a.file.is_directory !== b.file.is_directory)
                    return a.file.is_directory ? -1 : 1
                return a.file.name.localeCompare(b.file.name, undefined, { sensitivity: "base", numeric: true })
            })
            var rows = []
            for (var j = 0; j < nodesAtLevel.length; ++j) {
                var node = nodesAtLevel[j]
                var file = node.file
                var children = visit(node.children, depth + 1)
                var match = !query || file.relative_path.toLocaleLowerCase().includes(query)
                if (match || children.length) {
                    var row = Object.assign({}, file)
                    row.depth = depth
                    rows.push(row)
                    if (query || screen.expandedPaths[file.relative_path])
                        rows = rows.concat(children)
                }
            }
            return rows
        }
        result = visit(roots, 0)
        screen.visibleFiles = result
    }

    onFilterTextChanged: rebuildTree()
    onSelectedFileChanged: documentCanvas.requestPaint()
    onSelectedPointChanged: documentCanvas.requestPaint()

    function toggleDirectory(file) {
        var updated = {}
        for (var path in screen.expandedPaths) updated[path] = screen.expandedPaths[path]
        updated[file.relative_path] = !screen.expandedPaths[file.relative_path]
        screen.expandedPaths = updated
        rebuildTree()
    }

    function selectFile(file) {
        selectedFile = file
        selectedPoint = null
        if (!file || file.is_directory) return
        var docs = screen.docsModel
        for (var i = 0; i < docs.length; i++) {
            var point = docs[i]
            var path = point.metadata.relative_path || ""
            if (path === file.relative_path) {
                selectedPoint = point
                return
            }
        }
    }

    function selectNearest(x, y) {
        var docs = screen.docsModel
        if (!docs.length) return
        var inset = 24
        var plotWidth = Math.max(documentCanvas.width - inset * 2, 1)
        var plotHeight = Math.max(documentCanvas.height - inset * 2, 1)
        var nearest = null
        var nearestDistance = 18 * 18
        for (var i = 0; i < docs.length; i++) {
            var point = docs[i]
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
            var files = screen.filesModel
            for (var j = 0; j < files.length; j++) {
                var file = files[j]
                if (file.relative_path === pointPath) {
                    selectedFile = file
                    break
                }
            }
        }
    }

    // Пересобираем дерево только когда controller появился.
    onControllerChanged: {
        rebuildTree()
        documentCanvas.requestPaint()
    }

    Component.onCompleted: if (screen.controller) rebuildTree()

    Connections {
        target: screen.controller
        ignoreUnknownSignals: true
        function onWorkspaceFilesChanged() { rebuildTree() }
        function onDocumentsChanged() { documentCanvas.requestPaint() }
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 28
        anchors.rightMargin: 28
        anchors.bottomMargin: 24
        spacing: 16

        Rectangle {
            Layout.preferredWidth: Math.min(300, Math.max(220, screen.width * 0.25))
            Layout.minimumWidth: 190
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
                    text: screen.filesModel.length + " элементов в рабочем пространстве"
                    color: Theme.textMuted
                    font.pixelSize: 11
                    elide: Text.ElideRight
                }
                TextField {
                    id: treeSearch
                    objectName: "treeSearch"
                    Layout.fillWidth: true
                    Layout.preferredHeight: 36
                    placeholderText: ""
                    text: screen.filterText
                    onTextChanged: screen.filterText = text
                    color: Theme.textMain
                    placeholderTextColor: Theme.textMuted
                    font.pixelSize: 12
                    leftPadding: 10
                    Label {
                        anchors.fill: parent
                        anchors.leftMargin: 10
                        visible: !treeSearch.text && !treeSearch.activeFocus
                        text: "Поиск файлов"
                        color: Theme.textMuted
                        verticalAlignment: Text.AlignVCenter
                        font.pixelSize: 12
                    }
                    background: Rectangle {
                        radius: 8
                        color: Theme.bgDark
                        border.color: treeSearch.activeFocus ? Theme.accent : Theme.border
                    }
                }
                ListView {
                    id: workspaceFileList
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    spacing: 3
                    model: screen.visibleFiles
                    boundsBehavior: Flickable.StopAtBounds
                    keyNavigationEnabled: true
                    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                    delegate: Item {
                        id: treeRow
                        required property var modelData
                        required property int index
                        objectName: "treeRow:" + modelData.relative_path
                        width: ListView.view.width
                        height: 34
                        readonly property bool selected: !!screen.selectedFile
                            && screen.selectedFile.relative_path === modelData.relative_path
                        Rectangle {
                            anchors.fill: parent
                            radius: 7
                            color: treeRow.selected ? Theme.bgPanel2
                                : (rowHover.hovered ? "#201a2a" : "transparent")
                            border.color: treeRow.selected ? Theme.accent : "transparent"
                        }

                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 6 + Math.min(modelData.depth || 0, 6) * 12
                            anchors.rightMargin: 8
                            spacing: 5
                            Label {
                                text: modelData.is_directory
                                      ? (screen.expandedPaths[modelData.relative_path] ? "▾" : "▸")
                                      : ""
                                Layout.preferredWidth: 12
                                color: Theme.textMuted
                                font.pixelSize: 14
                                horizontalAlignment: Text.AlignHCenter
                            }
                            TreeIcon {
                                Layout.preferredWidth: 18
                                Layout.preferredHeight: 18
                                directory: modelData.is_directory
                                expanded: !!screen.expandedPaths[modelData.relative_path]
                                tint: modelData.is_directory ? Theme.accentHi : Theme.textMuted
                            }
                            Label {
                                Layout.fillWidth: true
                                text: modelData.name
                                color: Theme.textMain
                                font.pixelSize: 12
                                font.bold: modelData.is_directory
                                elide: Text.ElideRight
                            }
                        }
                        MouseArea {
                            anchors.fill: parent
                            cursorShape: Qt.PointingHandCursor
                            onClicked: {
                                workspaceFileList.currentIndex = index
                                screen.selectFile(modelData)
                                if (modelData.is_directory) screen.toggleDirectory(modelData)
                            }
                        }
                        HoverHandler {
                            id: rowHover
                        }
                        ToolTip {
                            visible: rowHover.hovered
                            delay: 700
                            text: treeRow.modelData.relative_path
                            background: Rectangle {
                                radius: 7
                                color: Theme.bgPanel2
                                border.color: Theme.border
                            }
                            contentItem: Label {
                                text: treeRow.modelData.relative_path
                                color: Theme.textMain
                                font.pixelSize: 12
                            }
                        }
                    }
                    Label {
                        anchors.centerIn: parent
                        visible: screen.visibleFiles.length === 0
                        text: screen.filterText ? "Ничего не найдено" : "Файлов нет"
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
                        text: screen.docsModel.length + " точек в индексе"
                        color: Theme.textMuted
                        font.pixelSize: 11
                    }
                    ActionButton {
                        objectName: "documentsRefresh"
                        text: "↻"
                        Layout.preferredWidth: 40
                        enabled: screen.controller !== null
                        onClicked: if (screen.controller) screen.controller.loadDocuments()
                    }
                }
                Canvas {
                    id: documentCanvas
                    objectName: "documentCanvas"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    onPaint: {
                        var context = getContext("2d")
                        context.clearRect(0, 0, width, height)
                        var inset = 24
                        var plotWidth = Math.max(width - inset * 2, 1)
                        var plotHeight = Math.max(height - inset * 2, 1)
                        var docs = screen.docsModel
                        for (var i = 0; i < docs.length; i++) {
                            var point = docs[i]
                            var x = inset + Number(point.x || 0) * plotWidth
                            var y = inset + (1 - Number(point.y || 0)) * plotHeight
                            context.beginPath()
                            context.arc(x, y, point.action === "nothing" ? 5 : 6, 0, Math.PI * 2)
                            context.fillStyle = Theme.actionColor(point.action || "nothing")
                            context.fill()
                            var selected = screen.selectedFile && point.metadata
                                && point.metadata.relative_path === screen.selectedFile.relative_path
                            context.strokeStyle = selected ? "#ffffff" : "#ede7f6"
                            context.lineWidth = selected ? 3 : 1
                            context.stroke()
                        }
                    }
                    MouseArea {
                        anchors.fill: parent
                        onClicked: function(mouse) { screen.selectNearest(mouse.x, mouse.y) }
                    }
                    Label {
                        anchors.centerIn: parent
                        visible: screen.docsModel.length === 0
                        text: "В индексе пока нет файлов"
                        color: Theme.textMuted
                        font.pixelSize: 13
                    }
                }
                Flow {
                    Layout.fillWidth: true
                    spacing: 10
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
            Layout.preferredWidth: 240
            Layout.minimumWidth: 180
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
                    objectName: "metadataTitle"
                    Layout.fillWidth: true
                    text: screen.selectedPoint
                          ? (screen.selectedPoint.metadata.name || "Документ")
                          : (screen.selectedFile ? screen.selectedFile.name : "Выберите файл или точку")
                    color: Theme.textMain
                    font.pixelSize: 16
                    font.bold: true
                    wrapMode: Text.WrapAnywhere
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
}
