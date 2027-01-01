import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Window

ApplicationWindow {
    id: win
    visible: false
    // Desktop edition: the phone composition is scaled up for a desktop window.
    width: 520
    height: 900
    minimumWidth: 520
    maximumWidth: 520
    minimumHeight: 900
    maximumHeight: 900
    property real uiScale: Math.min(width / 440, height / 760)
    flags: Qt.Window | Qt.WindowTitleHint | Qt.WindowSystemMenuHint | Qt.WindowCloseButtonHint | Qt.WindowMinimizeButtonHint
    color: "#070B12"
    title: "JARVIS DESKTOP"

    property color accent: jarvis.muted ? "#FF777F" :
                          jarvis.mood === "listening" ? "#54F1C7" : "#61DDF5"
    property string panelPage: "modules"

    function stateLabel() {
        if (jarvis.muted) return "МИКРОФОН ОТКЛЮЧЁН"
        if (jarvis.mood === "listening") return "СЛУШАЮ"
        if (jarvis.mood === "thinking") return "ОБРАБАТЫВАЮ ЗАПРОС"
        if (jarvis.speaking) return "ГОВОРЮ"
        if (jarvis.mood === "sleepy" || jarvis.mood === "asleep") return "РЕЖИМ ОЖИДАНИЯ"
        return "СИСТЕМА ГОТОВА"
    }

    background: Rectangle {
        color: "#070B12"
        Rectangle {
            width: parent.width * 1.15
            height: width
            radius: width / 2
            anchors.horizontalCenter: parent.horizontalCenter
            y: parent.height * 0.14
            color: "#0A2433"
            opacity: 0.22
        }
        Rectangle {
            width: parent.width * 0.9
            height: width
            radius: width / 2
            anchors.horizontalCenter: parent.horizontalCenter
            y: parent.height * 0.48
            color: "#0D3548"
            opacity: 0.10
        }
    }

    Item {
        id: desktopCanvas
        width: 440
        height: 760
        anchors.centerIn: parent
        scale: win.uiScale

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // Header
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 76
            color: "#0B121D"
            border.color: "#172A38"
            border.width: 1

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 18
                anchors.rightMargin: 14
                spacing: 10

                Rectangle {
                    objectName: "jarvisBrandMark"
                    Layout.preferredWidth: 40
                    Layout.preferredHeight: 40
                    radius: 13
                    color: "#102C3D"
                    border.color: "#28647D"
                    Text {
                        anchors.centerIn: parent
                        text: "≋"
                        color: "#8AF1FF"
                        font.pixelSize: 28
                        font.bold: true
                    }
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 0
                    Text {
                        text: "J.A.R.V.I.S."
                        color: "#E9F8FF"
                        font.pixelSize: 16
                        font.bold: true
                        font.letterSpacing: 2.2
                    }
                    Text {
                        text: "LOCAL INTELLIGENCE"
                        color: "#6E94A8"
                        font.pixelSize: 9
                        font.letterSpacing: 1.5
                    }
                }

                ToolButton {
                    text: "МОДУЛИ"
                    onClicked: { panel.page = "modules"; panel.open() }
                    contentItem: Text {
                        text: parent.text
                        color: "#A8C6D5"
                        font.pixelSize: 10
                        font.bold: true
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                    background: Rectangle {
                        radius: 9
                        color: parent.down ? "#18394B" : "#101F2C"
                        border.color: "#1F3A4B"
                    }
                }

                ToolButton {
                    text: "НАСТРОЙКИ"
                    onClicked: { panel.page = "settings"; panel.open() }
                    contentItem: Text {
                        text: parent.text
                        color: "#A8C6D5"
                        font.pixelSize: 10
                        font.bold: true
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                    background: Rectangle {
                        radius: 9
                        color: parent.down ? "#18394B" : "#101F2C"
                        border.color: "#1F3A4B"
                    }
                }
            }
        }

        // Greeting and system state
        ColumnLayout {
            Layout.fillWidth: true
            Layout.topMargin: 28
            spacing: 7
            Text {
                Layout.alignment: Qt.AlignHCenter
                text: "ДОБРО ПОЖАЛОВАТЬ"
                color: "#6F9AAF"
                font.pixelSize: 10
                font.letterSpacing: 2.6
            }
            Text {
                Layout.alignment: Qt.AlignHCenter
                text: "Я Jarvis."
                color: "#F0FAFF"
                font.pixelSize: 29
                font.weight: Font.DemiBold
            }
            Text {
                Layout.alignment: Qt.AlignHCenter
                Layout.leftMargin: 20
                Layout.rightMargin: 20
                text: "Твой локальный интеллектуальный помощник"
                color: "#8BA8B8"
                font.pixelSize: 12
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.WordWrap
            }
        }

        // Reactor area
        Item {
            id: reactorArea
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 275
            Layout.topMargin: 5
            Layout.bottomMargin: 0

            Item {
                id: reactor
                objectName: "jarvisReactorLogo"
                width: Math.min(parent.width - 26, parent.height - 18, 330)
                height: width
                anchors.centerIn: parent

                // Outer technical ring
                Rectangle {
                    anchors.centerIn: parent
                    width: parent.width * 0.98
                    height: width
                    radius: width / 2
                    color: "transparent"
                    border.width: 1
                    border.color: "#1B5269"
                    opacity: 0.55
                }

                Item {
                    id: orbitalSystem
                    anchors.fill: parent
                    RotationAnimation on rotation {
                        from: 0; to: 360
                        duration: 34000
                        loops: Animation.Infinite
                    }

                    Repeater {
                        model: 3
                        delegate: Rectangle {
                            width: orbitalSystem.width * 0.88
                            height: orbitalSystem.height * 0.27
                            radius: height / 2
                            anchors.centerIn: parent
                            rotation: index * 60
                            color: "transparent"
                            border.width: index === 0 ? 1.8 : 1.1
                            border.color: index === 0 ? "#54CBEA" : "#256B89"
                            opacity: index === 0 ? 0.88 : 0.52
                        }
                    }

                    Rectangle {
                        width: parent.width * 0.80
                        height: width
                        radius: width / 2
                        anchors.centerIn: parent
                        color: "transparent"
                        border.width: 1
                        border.color: "#367E9B"
                        opacity: 0.48
                    }

                    Repeater {
                        model: 8
                        delegate: Rectangle {
                            width: 4
                            height: 4
                            radius: 2
                            color: index % 2 === 0 ? "#A7F5FF" : "#4CAED0"
                            x: orbitalSystem.width / 2 + Math.cos(index * Math.PI / 4) * orbitalSystem.width * 0.46 - width / 2
                            y: orbitalSystem.height / 2 + Math.sin(index * Math.PI / 4) * orbitalSystem.height * 0.46 - height / 2
                            opacity: 0.85
                        }
                    }
                }

                Item {
                    anchors.centerIn: parent
                    width: parent.width * 0.76
                    height: width
                    RotationAnimation on rotation {
                        from: 360; to: 0
                        duration: 26000
                        loops: Animation.Infinite
                    }
                    Rectangle {
                        anchors.centerIn: parent
                        width: parent.width * 0.94
                        height: width
                        radius: width / 2
                        color: "transparent"
                        border.width: 1
                        border.color: "#2A718D"
                        opacity: 0.72
                    }
                    Rectangle {
                        width: 7; height: 7; radius: 3.5
                        color: "#B6F9FF"
                        anchors.horizontalCenter: parent.horizontalCenter
                        y: 1
                    }
                }

                // Reactor glow and core
                Rectangle {
                    id: glow
                    anchors.centerIn: parent
                    width: parent.width * 0.49
                    height: width
                    radius: width / 2
                    color: "#123F58"
                    opacity: 0.36
                    scale: 1 + jarvis.amplitude * 0.20
                    Behavior on scale { NumberAnimation { duration: 120 } }
                }

                Rectangle {
                    id: coreOuter
                    anchors.centerIn: parent
                    width: parent.width * 0.40
                    height: width
                    radius: width / 2
                    color: "#0C2538"
                    border.width: 2
                    border.color: win.accent
                    scale: 1 + jarvis.amplitude * 0.11
                    Behavior on scale { NumberAnimation { duration: 100 } }
                    Behavior on border.color { ColorAnimation { duration: 350 } }

                    Rectangle {
                        anchors.centerIn: parent
                        width: parent.width * 0.78
                        height: width
                        radius: width / 2
                        color: "#13506B"
                        border.width: 1
                        border.color: "#9CF5FF"
                    }
                    Rectangle {
                        anchors.centerIn: parent
                        width: parent.width * 0.48
                        height: width
                        radius: width / 2
                        color: "#7FE9F8"
                        opacity: 0.90
                    }
                    Rectangle {
                        anchors.centerIn: parent
                        width: parent.width * 0.25
                        height: width
                        radius: width / 2
                        color: "#F2FFFF"
                    }
                }

                // Pulse halo
                Rectangle {
                    anchors.centerIn: parent
                    width: parent.width * 0.53
                    height: width
                    radius: width / 2
                    color: "transparent"
                    border.width: 1
                    border.color: win.accent
                    opacity: jarvis.mood === "listening" ? 0.75 : 0.28
                    SequentialAnimation on scale {
                        loops: Animation.Infinite
                        NumberAnimation { from: 0.96; to: 1.13; duration: 1500; easing.type: Easing.InOutSine }
                        NumberAnimation { from: 1.13; to: 0.96; duration: 1500; easing.type: Easing.InOutSine }
                    }
                    Behavior on opacity { NumberAnimation { duration: 300 } }
                }

                MouseArea {
                    anchors.centerIn: parent
                    width: parent.width * 0.55
                    height: width
                    cursorShape: Qt.PointingHandCursor
                    onClicked: jarvis.talk()
                }
            }
        }

        // Live state and caption
        ColumnLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 22
            Layout.rightMargin: 22
            Layout.bottomMargin: 18
            spacing: 10

            RowLayout {
                Layout.alignment: Qt.AlignHCenter
                spacing: 8
                Rectangle {
                    width: 7; height: 7; radius: 4
                    color: win.accent
                    SequentialAnimation on opacity {
                        loops: Animation.Infinite
                        NumberAnimation { to: 0.35; duration: 700 }
                        NumberAnimation { to: 1.0; duration: 700 }
                    }
                }
                Text {
                    text: win.stateLabel()
                    color: win.accent
                    font.pixelSize: 10
                    font.bold: true
                    font.letterSpacing: 1.5
                }
            }

            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 66
                radius: 15
                color: "#0C1722"
                border.color: "#1B3445"
                Text {
                    anchors.fill: parent
                    anchors.margins: 12
                    text: jarvis.caption.length ? jarvis.caption : "Скажи «Hey Jarvis» или нажми на реактор."
                    color: "#C2D8E4"
                    font.pixelSize: 12
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                    wrapMode: Text.WordWrap
                    elide: Text.ElideRight
                }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 10
                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 36
                    radius: 10
                    color: "#0D1D2A"
                    RowLayout {
                        anchors.centerIn: parent
                        spacing: 7
                        Text { text: "◉"; color: win.accent; font.pixelSize: 12 }
                        Text { text: "" + jarvis.modelName; color: "#9DB9C8"; font.pixelSize: 10; elide: Text.ElideRight }
                    }
                }
                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 36
                    radius: 10
                    color: "#0D1D2A"
                    RowLayout {
                        anchors.centerIn: parent
                        spacing: 7
                        Text { text: "⌁"; color: win.accent; font.pixelSize: 15 }
                        Text { text: jarvis.muted ? "МИКРОФОН OFF" : "МИКРОФОН ON"; color: "#9DB9C8"; font.pixelSize: 10 }
                    }
                }
            }

            RowLayout {
                Layout.fillWidth: true
                Button {
                    Layout.fillWidth: true
                    text: "НАЧАТЬ ДИАЛОГ"
                    onClicked: jarvis.talk()
                    background: Rectangle {
                        radius: 12
                        color: parent.down ? "#15516A" : "#10374C"
                        border.color: "#2F849E"
                    }
                    contentItem: Text {
                        text: parent.text
                        color: "#DDF9FF"
                        font.pixelSize: 11
                        font.bold: true
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                }
                Button {
                    Layout.preferredWidth: 58
                    text: jarvis.muted ? "MIC OFF" : "MIC ON"
                    onClicked: jarvis.toggleMuted()
                    background: Rectangle {
                        radius: 12
                        color: jarvis.muted ? "#49242B" : "#12252F"
                        border.color: jarvis.muted ? "#A84B56" : "#285066"
                    }
                    contentItem: Text {
                        text: parent.text
                        color: jarvis.muted ? "#FFB0B5" : "#A9D7E5"
                        font.pixelSize: 9
                        font.bold: true
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                }
            }
            Text {
                Layout.alignment: Qt.AlignHCenter
                text: jarvis.wakeName + "  ·  ГОЛОСОВАЯ АКТИВАЦИЯ"
                color: "#58788B"
                font.pixelSize: 9
                font.letterSpacing: 1.0
            }
        }
    }
    }

    Popup {
        id: panel
        property string page: "modules"
        modal: true
        focus: true
        anchors.centerIn: Overlay.overlay
        width: Math.min(win.width - 32, 488)
        height: Math.min(win.height - 100, 700)
        padding: 20
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        onOpened: {
            if (page === "settings") {
                jarvis.refreshInputDevices()
                jarvis.refreshModels()
                jarvis.refreshMCPServers()
            } else {
                pluginManager.refreshPlugins()
            }
        }
        background: Rectangle {
            radius: 20
            color: "#101C29"
            border.color: "#285168"
        }

        contentItem: ColumnLayout {
            spacing: 14
            RowLayout {
                Layout.fillWidth: true
                Text {
                    Layout.fillWidth: true
                    text: panel.page === "modules" ? "МОДУЛИ JARVIS" : "НАСТРОЙКИ"
                    color: "#E7F7FF"
                    font.pixelSize: 16
                    font.bold: true
                    font.letterSpacing: 1.2
                }
                ToolButton {
                    text: "✕"
                    onClicked: panel.close()
                    contentItem: Text { text: parent.text; color: "#A6C4D3"; font.pixelSize: 18; horizontalAlignment: Text.AlignHCenter }
                }
            }
            Rectangle { Layout.fillWidth: true; height: 1; color: "#263D4D" }

            Loader {
                Layout.fillWidth: true
                Layout.fillHeight: true
                sourceComponent: panel.page === "modules" ? modulesContent : settingsContent
            }
        }
    }


    Window {
        id: todoWindow
        visible: false
        width: 470
        height: 620
        minimumWidth: 400
        minimumHeight: 480
        title: "JARVIS — To-Do List"
        color: "#070B12"
        flags: Qt.Window | Qt.WindowTitleHint | Qt.WindowSystemMenuHint | Qt.WindowCloseButtonHint
        onVisibleChanged: if (visible) jarvis.refreshTodoTasks()

        Rectangle {
            anchors.fill: parent
            color: "#070B12"
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 20
                spacing: 14
                RowLayout {
                    Layout.fillWidth: true
                    Text { text: "МОИ ЗАДАЧИ"; color: "#E7F7FF"; font.pixelSize: 19; font.bold: true; Layout.fillWidth: true }
                    ToolButton { text: "✕"; onClicked: todoWindow.close() }
                }
                Text {
                    text: jarvis.todoTasks.length + " задач · " + jarvis.todoTasks.filter(function(task) { return task.completed }).length + " выполнено"
                    color: "#83A7B9"; font.pixelSize: 11
                }
                ListView {
                    id: todoList
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    spacing: 7
                    model: jarvis.todoTasks
                    delegate: Rectangle {
                        width: todoList.width
                        height: 58
                        radius: 11
                        color: "#0D1B28"
                        border.color: "#1D3A4B"
                        RowLayout {
                            anchors.fill: parent
                            anchors.margins: 9
                            CheckBox {
                                checked: modelData.completed
                                onToggled: jarvis.setTodoTaskCompleted(modelData.id, checked)
                            }
                            Text {
                                Layout.fillWidth: true
                                text: modelData.title
                                color: modelData.completed ? "#7695A5" : "#DCEEF6"
                                font.pixelSize: 12
                                font.strikeout: modelData.completed
                                wrapMode: Text.WordWrap
                            }
                            ToolButton { text: "×"; onClicked: jarvis.removeTodoTask(modelData.id) }
                        }
                    }
                }
                TextField {
                    id: todoNewTask
                    Layout.fillWidth: true
                    placeholderText: "Новая задача…"
                    onAccepted: {
                        if (text.trim().length) jarvis.addTodoTask(text)
                        text = ""
                    }
                }
                Button {
                    Layout.fillWidth: true
                    text: "ДОБАВИТЬ ЗАДАЧУ"
                    onClicked: {
                        if (todoNewTask.text.trim().length) jarvis.addTodoTask(todoNewTask.text)
                        todoNewTask.text = ""
                    }
                }
            }
        }
    }

    Connections {
        target: jarvis
        function onTodoOpenRequested() {
            todoWindow.show()
            todoWindow.raise()
            todoWindow.requestActivate()
        }
    }

    Component {
        id: modulesContent
        ColumnLayout {
            spacing: 12
            Text {
                Layout.fillWidth: true
                text: "Импортируй расширение Jarvis в формате .jarvis. Пакет будет проверен и установлен локально."
                color: "#91ADBC"; font.pixelSize: 11; wrapMode: Text.WordWrap
            }
            Rectangle {
                Layout.fillWidth: true; Layout.preferredHeight: 190
                radius: 16
                color: dropArea.containsDrag ? "#12394A" : "#0C2535"
                border.color: dropArea.containsDrag ? "#70E4F0" : "#34798A"
                border.width: dropArea.containsDrag ? 2 : 1
                ColumnLayout {
                    anchors.centerIn: parent; width: parent.width - 30; spacing: 9
                    Text { Layout.alignment: Qt.AlignHCenter; text: "⇩"; color: "#8AF1FF"; font.pixelSize: 34 }
                    Text {
                        Layout.fillWidth: true
                        text: dropArea.containsDrag ? "ОТПУСТИ ФАЙЛ ДЛЯ ИМПОРТА" : "ПЕРЕТАЩИ ФАЙЛ .JARVIS СЮДА"
                        color: "#E4F6FC"; font.pixelSize: 12; font.bold: true
                        horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
                    }
                    Text { Layout.fillWidth: true; text: "Либо выбери пакет на диске"; color: "#91ADBC"; font.pixelSize: 10; horizontalAlignment: Text.AlignHCenter }
                    Button {
                        Layout.alignment: Qt.AlignHCenter
                        text: "ВЫБРАТЬ ФАЙЛ .JARVIS"
                        onClicked: {
                            var selected = pluginManager.choosePluginFile()
                            if (selected.length)
                                pluginManager.importPluginFile(selected)
                        }
                        background: Rectangle { radius: 9; color: parent.down ? "#15516A" : "#12374A"; border.color: "#2D718B" }
                        contentItem: Text { text: parent.text; color: "#DDF8FF"; font.pixelSize: 10; font.bold: true; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                    }
                }
                DropArea {
                    id: dropArea
                    anchors.fill: parent
                    onEntered: function(drag) { drag.accepted = drag.urls.length > 0 }
                    onDropped: function(drop) {
                        if (drop.urls.length === 0)
                            return
                        pluginManager.importPluginFile(drop.urls[0].toString())
                        drop.acceptProposedAction()
                    }
                }
            }
            Text { Layout.fillWidth: true; text: pluginManager.settingsMessage; color: "#79D8D6"; font.pixelSize: 10; wrapMode: Text.WordWrap }
            RowLayout {
                Layout.fillWidth: true
                Text { Layout.fillWidth: true; text: "УСТАНОВЛЕННЫЕ МОДУЛИ"; color: "#7698AA"; font.pixelSize: 10; font.bold: true; font.letterSpacing: 1.2 }
                ToolButton {
                    text: "↻"
                    onClicked: pluginManager.refreshPlugins()
                    contentItem: Text { text: parent.text; color: "#8ADFF0"; font.pixelSize: 19; horizontalAlignment: Text.AlignHCenter }
                }
            }
            Rectangle {
                Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumHeight: 100
                radius: 12; color: "#0C1722"; border.color: "#1D3545"; clip: true
                ListView {
                    anchors.fill: parent; anchors.margins: 8; spacing: 6
                    model: pluginManager.installedPlugins
                    delegate: Rectangle {
                        width: ListView.view.width; height: 54; radius: 9
                        color: "#102332"; border.color: "#23475A"
                        RowLayout {
                            anchors.fill: parent; anchors.margins: 10
                            ColumnLayout {
                                Layout.fillWidth: true; spacing: 2
                                Text { text: modelData.name; color: "#D7EAF3"; font.pixelSize: 11; font.bold: true; elide: Text.ElideRight }
                                Text { text: modelData.id + " · v" + modelData.version; color: "#7896A8"; font.pixelSize: 9; elide: Text.ElideRight }
                            }
                            Text { text: "ИМПОРТИРОВАН"; color: "#79D8D6"; font.pixelSize: 8; font.bold: true }
                        }
                    }
                    Text {
                        anchors.centerIn: parent
                        visible: pluginManager.installedPlugins.length === 0
                        text: "Пока нет установленных модулей"
                        color: "#718C9D"; font.pixelSize: 10
                    }
                }
            }
            Text {
                Layout.fillWidth: true
                text: "Импорт не запускает Lua-код. Для исполнения модулей требуется совместимый runtime Jarvis."
                color: "#718C9D"; font.pixelSize: 9; wrapMode: Text.WordWrap
            }
        }
    }

    Component {
        id: settingsContent
        ScrollView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            contentWidth: availableWidth
            ColumnLayout {
                width: panel.width - 54
                spacing: 11


                Text { text: "MCP SERVERS"; color: "#76DDEB"; font.pixelSize: 11; font.bold: true; font.letterSpacing: 1.4 }
                Text { text: "Подключай внешние инструменты через MCP. Конфигурация сохраняется отдельно в пользовательский mcp.yaml."; color: "#8EAABB"; font.pixelSize: 10; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                Button {
                    Layout.fillWidth: true
                    text: "ОБНОВИТЬ СПИСОК MCP"
                    onClicked: jarvis.refreshMCPServers()
                }
                Repeater {
                    model: jarvis.mcpServers
                    delegate: Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: mcpCard.implicitHeight + 20
                        radius: 11
                        color: "#0B1722"
                        border.color: modelData.state === "connected" ? "#287D70" : "#285168"
                        ColumnLayout {
                            id: mcpCard
                            anchors.fill: parent
                            anchors.margins: 10
                            spacing: 6
                            RowLayout {
                                Layout.fillWidth: true
                                Text { text: modelData.name || modelData.id; color: "#D7EAF3"; font.pixelSize: 12; font.bold: true; Layout.fillWidth: true }
                                Text { text: modelData.state === "connected" ? "CONNECTED" : modelData.state.toUpperCase(); color: modelData.state === "connected" ? "#79D8B5" : "#D6A36B"; font.pixelSize: 9; font.bold: true }
                            }
                            Text { text: modelData.transport + " · Tools: " + modelData.tools; color: "#7896A8"; font.pixelSize: 10 }
                            Text { visible: !!modelData.error; text: modelData.error; color: "#E49A9A"; font.pixelSize: 9; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                            RowLayout {
                                Layout.fillWidth: true
                                Button { text: modelData.state === "connected" ? "ОТКЛЮЧИТЬ" : "ПОДКЛЮЧИТЬ"; onClicked: modelData.state === "connected" ? jarvis.disconnectMCPServer(modelData.id) : jarvis.connectMCPServer(modelData.id) }
                                Button { text: "УДАЛИТЬ"; onClicked: jarvis.removeMCPServer(modelData.id) }
                            }
                        }
                    }
                }
                Text { text: "ДОБАВИТЬ MCP-СЕРВЕР"; color: "#7698AA"; font.pixelSize: 10; font.bold: true; font.letterSpacing: 1.1 }
                TextField { id: mcpServerId; Layout.fillWidth: true; placeholderText: "ID сервера, например filesystem"; color: "#E2F4FC"; font.pixelSize: 11; background: Rectangle { radius: 9; color: "#0B1722"; border.color: "#285168" } }
                ComboBox {
                    id: mcpTransport
                    Layout.fillWidth: true
                    model: ["stdio", "streamable_http"]
                    background: Rectangle { radius: 9; color: "#0B1722"; border.color: "#285168" }
                    contentItem: Text { leftPadding: 10; text: mcpTransport.displayText; color: "#D7EAF3"; font.pixelSize: 11; verticalAlignment: Text.AlignVCenter }
                }
                TextField { id: mcpCommandOrUrl; Layout.fillWidth: true; placeholderText: mcpTransport.currentIndex === 0 ? "Команда, например npx" : "https://server.example/mcp"; color: "#E2F4FC"; font.pixelSize: 11; selectByMouse: true; background: Rectangle { radius: 9; color: "#0B1722"; border.color: "#285168" } }
                TextField { id: mcpArgs; Layout.fillWidth: true; visible: mcpTransport.currentIndex === 0; placeholderText: 'Аргументы JSON, например ["-y","@modelcontextprotocol/server-filesystem"]'; color: "#E2F4FC"; font.pixelSize: 10; selectByMouse: true; background: Rectangle { radius: 9; color: "#0B1722"; border.color: "#285168" } }
                Text { text: "ТОКЕН / СЕКРЕТ (НЕОБЯЗАТЕЛЬНО)"; visible: mcpTransport.currentIndex === 1; color: "#7698AA"; font.pixelSize: 9; font.bold: true; font.letterSpacing: 0.8 }
                TextField {
                    id: mcpSecret
                    Layout.fillWidth: true
                    visible: mcpTransport.currentIndex === 1
                    placeholderText: "Например, GitHub Personal Access Token"
                    echoMode: mcpSecretVisible.checked ? TextInput.Normal : TextInput.Password
                    color: "#E2F4FC"
                    font.pixelSize: 11
                    selectByMouse: true
                    background: Rectangle { radius: 9; color: "#0B1722"; border.color: "#285168" }
                }
                CheckBox {
                    id: mcpSecretVisible
                    visible: mcpTransport.currentIndex === 1
                    text: "Показать токен"
                    contentItem: Text { text: mcpSecretVisible.text; color: "#8EAABB"; font.pixelSize: 10; leftPadding: 24; verticalAlignment: Text.AlignVCenter }
                }
                Text {
                    visible: mcpTransport.currentIndex === 1
                    text: "Токен необязателен. Если указан, он сохраняется в системном хранилище, а не в mcp.yaml. Для HTTP применяется заголовок Authorization: Bearer."
                    color: "#7896A8"; font.pixelSize: 9; wrapMode: Text.WordWrap; Layout.fillWidth: true
                }
                Button {
                    Layout.fillWidth: true
                    text: "СОХРАНИТЬ MCP-СЕРВЕР"
                    onClicked: {
                        if (jarvis.addMCPServer(mcpServerId.text, mcpTransport.currentText, mcpCommandOrUrl.text, mcpArgs.text, mcpSecret.text)) {
                            mcpServerId.text = ""; mcpCommandOrUrl.text = ""; mcpArgs.text = ""; mcpSecret.text = ""; mcpSecretVisible.checked = false
                        }
                    }
                }
                Rectangle { Layout.fillWidth: true; height: 1; color: "#263D4D"; Layout.topMargin: 3; Layout.bottomMargin: 3 }

                Text { text: "МИКРОФОН"; color: "#7698AA"; font.pixelSize: 10; font.bold: true; font.letterSpacing: 1.1 }
                Text { text: "Выбери устройство захвата звука для голосового Jarvis."; color: "#8EAABB"; font.pixelSize: 10; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                ComboBox {
                    id: inputDeviceCombo
                    Layout.fillWidth: true
                    model: jarvis.inputDevices
                    textRole: "label"
                    valueRole: "value"
                    Component.onCompleted: {
                        var idx = indexOfValue(jarvis.inputDevice)
                        if (idx >= 0) currentIndex = idx
                    }
                    background: Rectangle { radius: 9; color: "#0B1722"; border.color: "#285168" }
                    contentItem: Text { leftPadding: 10; rightPadding: 28; text: inputDeviceCombo.displayText; color: "#D7EAF3"; font.pixelSize: 11; verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight }
                    delegate: ItemDelegate {
                        width: inputDeviceCombo.width
                        contentItem: Text { text: model.label; color: "#D7EAF3"; font.pixelSize: 11; elide: Text.ElideRight; verticalAlignment: Text.AlignVCenter }
                        background: Rectangle { color: highlighted ? "#1A4054" : "#101C29" }
                    }
                }
                Button {
                    Layout.fillWidth: true
                    text: "СОХРАНИТЬ МИКРОФОН"
                    onClicked: jarvis.saveInputDevice(String(inputDeviceCombo.currentValue))
                    background: Rectangle { radius: 10; color: parent.down ? "#15516A" : "#12374A"; border.color: "#2D718B" }
                    contentItem: Text { text: parent.text; color: "#DDF8FF"; font.pixelSize: 10; font.bold: true; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                }

                Rectangle { Layout.fillWidth: true; height: 1; color: "#263D4D"; Layout.topMargin: 3; Layout.bottomMargin: 3 }
                Text { text: "ЛОКАЛЬНАЯ МОДЕЛЬ OLLAMA"; color: "#7698AA"; font.pixelSize: 10; font.bold: true; font.letterSpacing: 1.1 }
                Text { text: "Сейчас: " + jarvis.modelName; color: "#E2F4FC"; font.pixelSize: 12; font.bold: true }
                RowLayout {
                    Layout.fillWidth: true
                    ComboBox {
                        id: installedModels
                        Layout.fillWidth: true
                        model: jarvis.availableModels
                        onActivated: modelNameField.text = currentText
                        background: Rectangle { radius: 9; color: "#0B1722"; border.color: "#285168" }
                        contentItem: Text { leftPadding: 10; rightPadding: 28; text: installedModels.displayText; color: "#D7EAF3"; font.pixelSize: 11; verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight }
                        delegate: ItemDelegate {
                            width: installedModels.width
                            contentItem: Text { text: modelData; color: "#D7EAF3"; font.pixelSize: 11; elide: Text.ElideRight; verticalAlignment: Text.AlignVCenter }
                            background: Rectangle { color: highlighted ? "#1A4054" : "#101C29" }
                        }
                    }
                    ToolButton {
                        text: "↻"
                        onClicked: jarvis.refreshModels()
                        contentItem: Text { text: parent.text; color: "#8ADFF0"; font.pixelSize: 19; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                    }
                }
                TextField {
                    id: modelNameField
                    Layout.fillWidth: true
                    text: jarvis.modelName
                    placeholderText: "Например: qwen3:8b"
                    color: "#E2F4FC"
                    font.pixelSize: 11
                    selectByMouse: true
                    background: Rectangle { radius: 9; color: "#0B1722"; border.color: "#285168" }
                }
                Button {
                    Layout.fillWidth: true
                    text: "ПРИМЕНИТЬ ВЫБРАННУЮ МОДЕЛЬ"
                    onClicked: jarvis.saveModel(modelNameField.text)
                    background: Rectangle { radius: 10; color: parent.down ? "#15516A" : "#12374A"; border.color: "#2D718B" }
                    contentItem: Text { text: parent.text; color: "#DDF8FF"; font.pixelSize: 10; font.bold: true; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                }

                Rectangle { Layout.fillWidth: true; height: 1; color: "#263D4D"; Layout.topMargin: 3; Layout.bottomMargin: 3 }
                Text { text: "ПОГОДА И MORNING SHOW"; color: "#7698AA"; font.pixelSize: 10; font.bold: true; font.letterSpacing: 1.1 }
                Text { text: jarvis.weatherKeyConfigured ? "API-ключ сохранён локально · проверка при запросе" : "API-ключ не сохранён"; color: jarvis.weatherKeyConfigured ? "#79D8D6" : "#D6A36B"; font.pixelSize: 10 }
                TextField {
                    id: weatherApiKeyField
                    Layout.fillWidth: true
                    placeholderText: "OpenWeatherMap API key (оставь пустым, чтобы не менять)"
                    echoMode: TextInput.Password
                    color: "#E2F4FC"
                    font.pixelSize: 11
                    selectByMouse: true
                    background: Rectangle { radius: 9; color: "#0B1722"; border.color: "#285168" }
                }
                TextField {
                    id: weatherCityField
                    Layout.fillWidth: true
                    text: jarvis.weatherCity
                    placeholderText: "Город, например Riga"
                    color: "#E2F4FC"
                    font.pixelSize: 11
                    selectByMouse: true
                    background: Rectangle { radius: 9; color: "#0B1722"; border.color: "#285168" }
                }
                ComboBox {
                    id: weatherUnitsCombo
                    Layout.fillWidth: true
                    model: ["°F — Fahrenheit", "°C — Celsius"]
                    Component.onCompleted: currentIndex = jarvis.weatherUnits === "metric" ? 1 : 0
                    background: Rectangle { radius: 9; color: "#0B1722"; border.color: "#285168" }
                    contentItem: Text { leftPadding: 10; rightPadding: 28; text: weatherUnitsCombo.displayText; color: "#D7EAF3"; font.pixelSize: 11; verticalAlignment: Text.AlignVCenter }
                }
                Button {
                    Layout.fillWidth: true
                    text: "СОХРАНИТЬ НАСТРОЙКИ ПОГОДЫ"
                    onClicked: {
                        if (jarvis.saveWeatherSettings(weatherApiKeyField.text, weatherCityField.text, weatherUnitsCombo.currentIndex === 0 ? "imperial" : "metric"))
                            weatherApiKeyField.text = ""
                    }
                    background: Rectangle { radius: 10; color: parent.down ? "#15516A" : "#12374A"; border.color: "#2D718B" }
                    contentItem: Text { text: parent.text; color: "#DDF8FF"; font.pixelSize: 10; font.bold: true; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                }

                Text { text: "ИМПОРТ СВОЕЙ МОДЕЛИ GGUF"; color: "#7698AA"; font.pixelSize: 10; font.bold: true; font.letterSpacing: 1.1 }
                Text { text: "Укажи путь к локальному .gguf-файлу. Jarvis добавит его в Ollama как отдельную модель."; color: "#8EAABB"; font.pixelSize: 10; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                RowLayout {
                    Layout.fillWidth: true
                    TextField {
                        id: ggufPathField
                        Layout.fillWidth: true
                        placeholderText: "/путь/к/модели.gguf"
                        color: "#E2F4FC"
                        font.pixelSize: 10
                        selectByMouse: true
                        background: Rectangle { radius: 9; color: "#0B1722"; border.color: "#285168" }
                    }
                    ToolButton {
                        text: "…"
                        onClicked: { var chosen = jarvis.chooseGGUFFile(); if (chosen.length) ggufPathField.text = chosen }
                        contentItem: Text { text: parent.text; color: "#8ADFF0"; font.pixelSize: 20; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                    }
                }
                TextField {
                    id: importTagField
                    Layout.fillWidth: true
                    text: "jarvis-local:latest"
                    placeholderText: "Имя модели в Ollama"
                    color: "#E2F4FC"
                    font.pixelSize: 11
                    selectByMouse: true
                    background: Rectangle { radius: 9; color: "#0B1722"; border.color: "#285168" }
                }
                Button {
                    Layout.fillWidth: true
                    enabled: !jarvis.importRunning
                    text: jarvis.importRunning ? "ИМПОРТ ВЫПОЛНЯЕТСЯ…" : "ИМПОРТИРОВАТЬ GGUF В OLLAMA"
                    onClicked: jarvis.importGGUF(ggufPathField.text, importTagField.text)
                    background: Rectangle { radius: 10; color: parent.enabled ? (parent.down ? "#15516A" : "#12374A") : "#182630"; border.color: "#2D718B" }
                    contentItem: Text { text: parent.text; color: "#DDF8FF"; font.pixelSize: 9; font.bold: true; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                }
                Text {
                    Layout.fillWidth: true
                    text: jarvis.settingsMessage
                    color: "#79D8D6"
                    font.pixelSize: 10
                    wrapMode: Text.WordWrap
                }
                Text {
                    Layout.fillWidth: true
                    text: "Важно: выбранный микрофон и модель сохраняются в config.yaml и применяются после перезапуска Jarvis. GGUF импортируется в локальное хранилище Ollama; исходный файл остаётся на месте."
                    color: "#718C9D"
                    font.pixelSize: 9
                    wrapMode: Text.WordWrap
                }
                Item { Layout.preferredHeight: 8 }
            }
        }
    }
}
