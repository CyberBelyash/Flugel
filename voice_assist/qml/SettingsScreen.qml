import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "."

Item {
    id: screen
    property var controller
    readonly property var serviceNames: [
        { key: "router", label: "Маршрутизатор", url: "127.0.0.1:8004" },
        { key: "executor", label: "Запуск приложений", url: "127.0.0.1:8005" },
        { key: "llm", label: "LLM", url: "127.0.0.1:8006" },
        { key: "logs_cache", label: "LLM + кэш", url: "127.0.0.1:8002" },
        { key: "files_internet", label: "Файлы и интернет", url: "127.0.0.1:8003" },
        { key: "stt", label: "STT · Vosk", url: "127.0.0.1:8101" },
        { key: "tts", label: "TTS · Silero", url: "127.0.0.1:8102" }
    ]
    onControllerChanged: if (controller) controller.refreshMicrophones()

    ScrollView {
        id: scroll
        objectName: "settingsScroll"
        anchors.fill: parent
        anchors.leftMargin: 28
        anchors.rightMargin: 28
        anchors.bottomMargin: 24
        clip: true
        contentWidth: availableWidth
        contentHeight: settingsColumn.implicitHeight
        ScrollBar.horizontal: ScrollBar { policy: ScrollBar.AlwaysOff }

        ColumnLayout {
            id: settingsColumn
            width: scroll.availableWidth
            spacing: 16

            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: modelFields.implicitHeight + 40
                radius: 16
                color: Theme.bgPanel
                border.color: Theme.border
                ColumnLayout {
                    id: modelFields
                    anchors.fill: parent
                    anchors.margins: 20
                    spacing: 10
                    Label {
                        text: "Модели"
                        color: Theme.textMain
                        font.pixelSize: 18
                        font.bold: true
                    }
                    Label {
                        Layout.fillWidth: true
                        text: "Укажите модель OpenRouter или подключите локальную Ollama."
                        color: Theme.textMuted
                        font.pixelSize: 13
                        wrapMode: Text.Wrap
                    }
                    Label { text: "Идентификатор модели"; color: Theme.textMain }
                    TextField {
                        id: llmModelField
                        leftPadding: 12
                        verticalAlignment: TextInput.AlignVCenter
                        Layout.fillWidth: true
                        Layout.preferredHeight: 40
                        text: screen.controller.llmModel
                        selectByMouse: true
                        color: Theme.textMain
                        placeholderTextColor: Theme.textMuted
                        background: Rectangle { radius: 8; color: Theme.bgDark; border.color: llmModelField.activeFocus ? Theme.accent : Theme.border }
                    }
                    CheckBox {
                        id: localModelCheck
                        objectName: "localModelCheck"
                        text: "Локальная модель Ollama"
                        implicitWidth: 210
                        implicitHeight: 32
                        padding: 0
                        checked: screen.controller.isLocalModel
                        indicator: Rectangle {
                            x: 0
                            y: (localModelCheck.height - height) / 2
                            width: 20
                            height: 20
                            radius: 5
                            color: localModelCheck.checked ? Theme.accent : Theme.bgDark
                            border.color: localModelCheck.checked ? Theme.accentHi : Theme.border
                            Label {
                                anchors.centerIn: parent
                                visible: localModelCheck.checked
                                text: "✓"
                                color: "white"
                            }
                        }
                        contentItem: Label {
                            leftPadding: 30
                            text: localModelCheck.text
                            color: Theme.textMain
                            verticalAlignment: Text.AlignVCenter
                        }
                    }
                    Label {
                        visible: localModelCheck.checked
                        text: "URL Ollama-сервера"
                        color: Theme.textMain
                    }
                    TextField {
                        id: ollamaUrlField
                        leftPadding: 12
                        verticalAlignment: TextInput.AlignVCenter
                        visible: localModelCheck.checked
                        Layout.fillWidth: true
                        Layout.preferredHeight: 40
                        text: screen.controller.ollamaBaseUrl
                        selectByMouse: true
                        color: Theme.textMain
                        background: Rectangle { radius: 8; color: Theme.bgDark; border.color: ollamaUrlField.activeFocus ? Theme.accent : Theme.border }
                    }
                    Label { text: "STT · URL архива Vosk"; color: Theme.textMain }
                    TextField {
                        id: sttModelField
                        leftPadding: 12
                        verticalAlignment: TextInput.AlignVCenter
                        Layout.fillWidth: true
                        Layout.preferredHeight: 40
                        text: screen.controller.sttModelUrl
                        selectByMouse: true
                        color: Theme.textMain
                        background: Rectangle { radius: 8; color: Theme.bgDark; border.color: sttModelField.activeFocus ? Theme.accent : Theme.border }
                    }
                    Label { text: "TTS · URL модели Silero"; color: Theme.textMain }
                    TextField {
                        id: ttsModelField
                        leftPadding: 12
                        verticalAlignment: TextInput.AlignVCenter
                        Layout.fillWidth: true
                        Layout.preferredHeight: 40
                        text: screen.controller.ttsModelUrl
                        selectByMouse: true
                        color: Theme.textMain
                        background: Rectangle { radius: 8; color: Theme.bgDark; border.color: ttsModelField.activeFocus ? Theme.accent : Theme.border }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 12
                        ActionButton {
                            objectName: "saveModels"
                            text: screen.controller.settingsBusy ? "Загрузка…" : "Сохранить"
                            primary: true
                            Layout.preferredWidth: 112
                            enabled: !screen.controller.settingsBusy
                            onClicked: screen.controller.applyModelSettings(
                                llmModelField.text, localModelCheck.checked, ollamaUrlField.text,
                                sttModelField.text, ttsModelField.text)
                        }
                        Label {
                            Layout.fillWidth: true
                            text: screen.controller.modelSettingsStatus
                            color: Theme.textMuted
                            wrapMode: Text.Wrap
                        }
                    }
                }
            }

            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: audioFields.implicitHeight + 40
                radius: 16
                color: Theme.bgPanel
                border.color: Theme.border
                ColumnLayout {
                    id: audioFields
                    anchors.fill: parent
                    anchors.margins: 20
                    spacing: 10
                    Label {
                        text: "Звук и микрофон"
                        color: Theme.textMain
                        font.pixelSize: 18
                        font.bold: true
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        Label {
                            Layout.fillWidth: true
                            text: "Устройство ввода"
                            color: Theme.textMain
                        }
                        ActionButton {
                            text: "Обновить"
                            onClicked: screen.controller.refreshMicrophones()
                        }
                    }
                    DarkComboBox {
                        id: microphoneBox
                        objectName: "microphoneBox"
                        Layout.fillWidth: true
                        model: screen.controller.microphoneDevices
                        textRole: "name"
                        valueRole: "index"
                        currentIndex: {
                            var devices = screen.controller.microphoneDevices || []
                            for (var i = 0; i < devices.length; ++i)
                                if (devices[i].index === screen.controller.microphoneIndex) return i
                            return 0
                        }
                        enabled: !screen.controller.recording && !screen.controller.microphoneTesting
                        onActivated: function(index) {
                            screen.controller.setMicrophone(screen.controller.microphoneDevices[index].index)
                        }
                    }
                    Label {
                        Layout.fillWidth: true
                        text: "Выберите микрофон, который передаёт звук. В диалоге включите микрофон и скажите «поехали», затем команду."
                        color: Theme.textMuted
                        wrapMode: Text.Wrap
                        font.pixelSize: 12
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 12
                        ActionButton {
                            objectName: "testMicrophone"
                            text: screen.controller.microphoneTesting ? "Проверяю…" : "Проверить микрофон"
                            enabled: !screen.controller.recording && !screen.controller.microphoneTesting
                            onClicked: screen.controller.testMicrophone()
                        }
                        ActionButton {
                            text: screen.controller.recording ? "Остановить" : "Слушать"
                            enabled: !screen.controller.microphoneTesting
                            onClicked: {
                                if (screen.controller.recording) screen.controller.stopRecording()
                                else screen.controller.startRecording()
                            }
                        }
                        ProgressBar {
                            id: levelMeter
                            Layout.fillWidth: true
                            Layout.preferredHeight: 12
                            from: 0
                            to: 1
                            value: screen.controller.microphoneLevel
                            background: Rectangle { radius: 5; color: Theme.bgDark; border.color: Theme.border }
                            contentItem: Item {
                                Rectangle {
                                    width: parent.width * levelMeter.position
                                    height: parent.height
                                    radius: 5
                                    color: Theme.accent
                                }
                            }
                        }
                    }
                    Label {
                        Layout.fillWidth: true
                        visible: text.length > 0
                        text: screen.controller.microphoneTestStatus
                        color: Theme.textMuted
                        wrapMode: Text.Wrap
                        font.pixelSize: 12
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        Label {
                            Layout.fillWidth: true
                            text: "Ожидать «поехали» при запуске"
                            color: Theme.textMain
                        }
                        ActionButton {
                            text: screen.controller.listenOnStartup ? "Включено" : "Выключено"
                            primary: screen.controller.listenOnStartup
                            onClicked: screen.controller.setListenOnStartup(!screen.controller.listenOnStartup)
                        }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        Label { Layout.fillWidth: true; text: "Озвучивать ответы"; color: Theme.textMain }
                        Switch {
                            id: voiceSwitch
                            objectName: "voiceSwitch"
                            implicitWidth: 48
                            implicitHeight: 28
                            padding: 0
                            checked: screen.controller.voiceEnabled
                            onToggled: screen.controller.setVoiceEnabled(checked)
                            indicator: Rectangle {
                                width: 44
                                height: 24
                                x: 2
                                y: (voiceSwitch.height - height) / 2
                                radius: 12
                                color: voiceSwitch.checked ? Theme.accent : Theme.bgDark
                                border.color: voiceSwitch.checked ? Theme.accentHi : Theme.border
                                Rectangle {
                                    width: 18
                                    height: 18
                                    radius: 9
                                    x: voiceSwitch.checked ? parent.width - width - 3 : 3
                                    anchors.verticalCenter: parent.verticalCenter
                                    color: voiceSwitch.checked ? "white" : Theme.textMuted
                                }
                            }
                            contentItem: Item {}
                        }
                    }
                }
            }

            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: serviceFields.implicitHeight + 40
                radius: 16
                color: Theme.bgPanel
                border.color: Theme.border
                ColumnLayout {
                    id: serviceFields
                    anchors.fill: parent
                    anchors.margins: 20
                    spacing: 8
                    RowLayout {
                        Layout.fillWidth: true
                        Label {
                            Layout.fillWidth: true
                            text: "Состояние сервисов"
                            color: Theme.textMain
                            font.pixelSize: 18
                            font.bold: true
                        }
                        ActionButton { objectName: "servicesRefresh"; text: "Проверить"; onClicked: screen.controller.refreshHealth() }
                    }
                    Repeater {
                        model: screen.serviceNames
                        delegate: RowLayout {
                            required property var modelData
                            Layout.fillWidth: true
                            Layout.preferredHeight: 30
                            spacing: 10
                            Rectangle {
                                Layout.preferredWidth: 8
                                Layout.preferredHeight: 8
                                radius: 4
                                color: screen.controller.services[modelData.key] ? Theme.success : Theme.error
                            }
                            Label {
                                Layout.fillWidth: true
                                text: modelData.label
                                color: Theme.textMain
                            }
                            Label { text: modelData.url; color: Theme.textMuted; font.pixelSize: 11 }
                            Label {
                                text: screen.controller.services[modelData.key] ? "онлайн" : "нет связи"
                                color: screen.controller.services[modelData.key] ? Theme.success : Theme.error
                                font.pixelSize: 11
                            }
                        }
                    }
                }
            }
        }
    }
}
