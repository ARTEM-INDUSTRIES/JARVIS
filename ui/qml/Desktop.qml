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
        objectName: "panel"
        property string page: "modules"
        modal: true
        focus: true
        anchors.centerIn: Overlay.overlay
        width: Math.min(win.width - 32, 488)
        height: Math.min(win.height - 100, 700)
        padding: 20
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        onOpened: {
            if (page === "modules") {
                jarvis.refreshPlugins()
                jarvis.refreshRuntimes()
                jarvis.refreshPluginLogs("")
            }
            if (page === "settings") {
                jarvis.refreshInputDevices()
                jarvis.refreshModels()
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

    component ModuleButton: Button {
        id: mbtn
        property color bgColor: "#10202D"
        property color borderColor: "#285168"
        property color textColor: "#A8C6D5"
        implicitHeight: 30
        Layout.fillWidth: true
        background: Rectangle {
            radius: 7
            color: mbtn.down ? "#1A4054" : (mbtn.enabled ? mbtn.bgColor : "#0C141D")
            border.color: mbtn.enabled ? mbtn.borderColor : "#1B2B37"
        }
        contentItem: Text {
            text: mbtn.text
            color: mbtn.enabled ? mbtn.textColor : "#536D7B"
            font.pixelSize: 9
            font.bold: true
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
        }
    }

    Component {
        id: modulesContent
        Item {
            id: modulesRoot
            objectName: "modulesRoot"
            property int tab: 0
            property string expandedPluginId: ""

            function selectedSummary() {
                const sel = String(jarvis.selectedPluginId || "")
                const count = (jarvis.pluginLogs || []).length
                if (!sel) return "Все модули · строк в журнале: " + count
                const list = jarvis.plugins || []
                for (let i = 0; i < list.length; i++) {
                    if (String(list[i].id) === sel) {
                        let s = list[i].name + " · " + list[i].status_label + " · прав " + list[i].granted_count + "/" + list[i].requested_count
                        if (list[i].last_error) s += "\nПоследняя ошибка: " + list[i].last_error
                        return s
                    }
                }
                return sel + " · модуль не найден (удалён?)"
            }

            ColumnLayout {
                anchors.fill: parent
                spacing: 10

                ModuleButton {
                    text: "ОТКРЫТЬ TO-DO LIST"
                    bgColor: "#0C2535"
                    borderColor: "#24556B"
                    onClicked: {
                        todoWindow.show()
                        todoWindow.raise()
                        todoWindow.requestActivate()
                    }
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 6
                    Repeater {
                        model: ["МОДУЛИ", "ИНТЕРПРЕТАТОРЫ", "ЖУРНАЛ"]
                        ModuleButton {
                            bgColor: modulesRoot.tab === index ? "#15516A" : "#10202D"
                            borderColor: modulesRoot.tab === index ? "#2D718B" : "#1F3A4B"
                            textColor: modulesRoot.tab === index ? "#DDF8FF" : "#8EAABB"
                            text: modelData
                            onClicked: {
                                modulesRoot.tab = index
                                if (index === 1 && (jarvis.runtimes || []).length === 0) jarvis.refreshRuntimes()
                            }
                        }
                    }
                }

                StackLayout {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    currentIndex: modulesRoot.tab

                    // ---------------- Modules ----------------
                    ScrollView {
                        id: modulesScroll
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        contentWidth: availableWidth

                        ColumnLayout {
                            width: modulesScroll.availableWidth
                            spacing: 9

                            Rectangle {
                                Layout.fillWidth: true
                                Layout.preferredHeight: androidBannerCol.implicitHeight + 18
                                visible: !jarvis.pluginSubprocessesSupported
                                radius: 10
                                color: "#231B14"
                                border.color: "#6B4A2D"
                                ColumnLayout {
                                    id: androidBannerCol
                                    anchors.left: parent.left
                                    anchors.right: parent.right
                                    anchors.top: parent.top
                                    anchors.margins: 9
                                    spacing: 3
                                    Text {
                                        Layout.fillWidth: true
                                        text: "Режим платформы: " + jarvis.pluginPlatform
                                        color: "#F3C969"
                                        font.pixelSize: 10
                                        font.bold: true
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        text: "Внешние интерпретаторы и процессы (shell, git, пакетные менеджеры) на Android отключены. Доступны просмотр пакетов, настройка прав, логи и удаление."
                                        color: "#D8C39A"
                                        font.pixelSize: 9
                                        wrapMode: Text.WordWrap
                                    }
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 8
                                ModuleButton {
                                    text: jarvis.pluginBusy ? "ВЫПОЛНЯЕТСЯ…" : "ИМПОРТ .JARVIS"
                                    bgColor: "#12374A"
                                    borderColor: "#2D718B"
                                    textColor: "#DDF8FF"
                                    enabled: !jarvis.pluginBusy
                                    onClicked: jarvis.chooseAndPreviewPluginPackage()
                                }
                                ModuleButton {
                                    text: "ОБНОВИТЬ"
                                    Layout.preferredWidth: 96
                                    Layout.fillWidth: false
                                    onClicked: {
                                        jarvis.refreshPlugins()
                                        jarvis.refreshRuntimes()
                                        jarvis.refreshPluginLogs(logFilterField.text.trim())
                                    }
                                }
                            }

                            Rectangle {
                                Layout.fillWidth: true
                                Layout.preferredHeight: dropHint.implicitHeight + 18
                                radius: 10
                                color: dropArea.containsDrag ? "#16455B" : "#0B1722"
                                border.color: dropArea.containsDrag ? "#61DDF5" : "#2D718B"
                                DropArea {
                                    id: dropArea
                                    anchors.fill: parent
                                    onDropped: function(drop) {
                                        if (drop.urls && drop.urls.length > 0) {
                                            jarvis.previewPluginPackage(drop.urls[0].toString())
                                            drop.accept()
                                        } else if (drop.text) {
                                            jarvis.previewPluginPackage(String(drop.text))
                                            drop.accept()
                                        }
                                    }
                                }
                                Text {
                                    id: dropHint
                                    anchors.left: parent.left
                                    anchors.right: parent.right
                                    anchors.verticalCenter: parent.verticalCenter
                                    anchors.margins: 8
                                    horizontalAlignment: Text.AlignHCenter
                                    text: jarvis.pluginBusy ? "Идёт операция с модулями — подождите…" : "Перетащи .jarvis сюда (сначала предпросмотр и права)"
                                    color: "#8EAABB"
                                    font.pixelSize: 10
                                    wrapMode: Text.WordWrap
                                }
                            }

                            Text {
                                Layout.fillWidth: true
                                visible: (jarvis.pluginMessage || "").length > 0
                                text: jarvis.pluginMessage
                                color: jarvis.pluginMessage.indexOf("Ошибка") >= 0 || jarvis.pluginMessage.indexOf("Не удалось") >= 0 || jarvis.pluginMessage.indexOf("Внимание") >= 0 ? "#FF9B85" : "#8AF1FF"
                                font.pixelSize: 10
                                wrapMode: Text.WordWrap
                            }

                            Text {
                                Layout.fillWidth: true
                                visible: (jarvis.plugins || []).length === 0
                                text: "Пока нет установленных модулей. Импортируй готовый .jarvis или создай проект через «jarvis plugin init» и собери пакет."
                                color: "#7896A8"
                                font.pixelSize: 11
                                wrapMode: Text.WordWrap
                            }

                            Repeater {
                                model: jarvis.plugins
                                delegate: Rectangle {
                                    id: pluginCard
                                    required property var modelData
                                    readonly property bool cardBusy: jarvis.pluginBusyIds.indexOf(modelData.id) >= 0
                                    readonly property bool permNeeded: Boolean(modelData.needs_permission_confirm)
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: cardCol.implicitHeight + 20
                                    radius: 12
                                    color: "#0C1722"
                                    border.color: cardBusy ? "#3C6E82" : (modelData.last_error ? "#7A3640" : (modelData.enabled ? "#2D718B" : "#1D3545"))

                                    ColumnLayout {
                                        id: cardCol
                                        anchors.left: parent.left
                                        anchors.right: parent.right
                                        anchors.top: parent.top
                                        anchors.margins: 10
                                        spacing: 6

                                        RowLayout {
                                            Layout.fillWidth: true
                                            spacing: 6
                                            Text {
                                                Layout.fillWidth: true
                                                text: modelData.name + "  v" + modelData.version
                                                color: "#E4F6FC"
                                                font.pixelSize: 12
                                                font.bold: true
                                                elide: Text.ElideRight
                                            }
                                            Text {
                                                text: modelData.status_label + (modelData.enabled ? " · ВКЛ" : " · ВЫКЛ")
                                                color: modelData.status === "error" ? "#FF8A93" : (modelData.is_running ? "#78E5E3" : "#8EAABB")
                                                font.pixelSize: 9
                                                font.bold: true
                                            }
                                            ToolButton {
                                                id: removeCardBtn
                                                implicitWidth: 26
                                                implicitHeight: 26
                                                text: "✕"
                                                enabled: !pluginCard.cardBusy
                                                onClicked: {
                                                    uninstallConfirmPopup.pluginId = String(modelData.id)
                                                    uninstallConfirmPopup.pluginName = String(modelData.name)
                                                    uninstallConfirmPopup.open()
                                                }
                                                contentItem: Text {
                                                    text: removeCardBtn.text
                                                    color: removeCardBtn.enabled ? "#FF8A93" : "#536D7B"
                                                    font.pixelSize: 13
                                                    font.bold: true
                                                    horizontalAlignment: Text.AlignHCenter
                                                    verticalAlignment: Text.AlignVCenter
                                                }
                                            }
                                        }

                                        Text {
                                            Layout.fillWidth: true
                                            text: modelData.type + " · " + modelData.runtime + (modelData.runtime_version ? " " + modelData.runtime_version : "") + " · прав " + modelData.granted_count + "/" + modelData.requested_count + (pluginCard.cardBusy ? " · операция…" : "")
                                            color: "#7FA9BC"
                                            font.pixelSize: 10
                                            wrapMode: Text.WordWrap
                                        }

                                        Text {
                                            Layout.fillWidth: true
                                            visible: pluginCard.permNeeded && modelData.requested_count > 0
                                            text: "Требуется подтверждение разрешений перед запуском (молча не выдаются)."
                                            color: "#F3C969"
                                            font.pixelSize: 9
                                            wrapMode: Text.WordWrap
                                        }

                                        Text {
                                            Layout.fillWidth: true
                                            visible: (modelData.last_error || "").length > 0
                                            text: "Ошибка: " + modelData.last_error
                                            color: "#FF9B85"
                                            font.pixelSize: 10
                                            wrapMode: Text.WrapAnywhere
                                        }

                                        GridLayout {
                                            Layout.fillWidth: true
                                            columns: 3
                                            columnSpacing: 6
                                            rowSpacing: 6

                                            ModuleButton {
                                                text: modelData.is_running ? "СТОП" : "ЗАПУСТ"
                                                bgColor: modelData.is_running ? "#241D2B" : "#12374A"
                                                borderColor: modelData.is_running ? "#7A5468" : "#2D718B"
                                                textColor: modelData.is_running ? "#FFC0CA" : "#DDF8FF"
                                                enabled: !pluginCard.cardBusy && (jarvis.pluginSubprocessesSupported || modelData.is_running)
                                                onClicked: {
                                                    if (modelData.is_running) jarvis.stopPlugin(modelData.id)
                                                    else jarvis.startPlugin(modelData.id)
                                                }
                                            }
                                            ModuleButton {
                                                text: "РЕСТАРТ"
                                                enabled: !pluginCard.cardBusy && jarvis.pluginSubprocessesSupported
                                                onClicked: jarvis.restartPlugin(modelData.id)
                                            }
                                            ModuleButton {
                                                text: modelData.enabled ? "ВЫКЛ" : "ВКЛ"
                                                enabled: !pluginCard.cardBusy
                                                onClicked: jarvis.setPluginEnabled(modelData.id, !modelData.enabled)
                                            }
                                            ModuleButton {
                                                text: "ПРАВА"
                                                onClicked: jarvis.requestPermissionEditor(modelData.id)
                                            }
                                            ModuleButton {
                                                text: modulesRoot.expandedPluginId === modelData.id ? "СКРЫТЬ" : "ДЕТАЛИ"
                                                onClicked: modulesRoot.expandedPluginId = (modulesRoot.expandedPluginId === modelData.id ? "" : String(modelData.id))
                                            }
                                            ModuleButton {
                                                text: "ЛОГИ"
                                                onClicked: {
                                                    modulesRoot.tab = 2
                                                    logFilterField.text = String(modelData.id)
                                                    jarvis.refreshPluginLogs(String(modelData.id))
                                                }
                                            }
                                        }

                                        Text {
                                            Layout.fillWidth: true
                                            visible: modulesRoot.expandedPluginId === modelData.id
                                            text: modelData.details_text || ""
                                            color: "#A8C6D5"
                                            font.pixelSize: 10
                                            wrapMode: Text.WrapAnywhere
                                        }
                                    }
                                }
                            }

                            Item { Layout.preferredHeight: 2; Layout.fillWidth: true }
                        }
                    }

                    // ---------------- Runtimes ----------------
                    ScrollView {
                        id: runtimesScroll
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        contentWidth: availableWidth

                        ColumnLayout {
                            width: runtimesScroll.availableWidth
                            spacing: 10

                            Text {
                                Layout.fillWidth: true
                                text: "Среды выполнения определяются в системе автоматически. Автоустановка пакетов из GUI отключена — используй системный пакетный менеджер по подсказке."
                                color: "#8EAABB"
                                font.pixelSize: 10
                                wrapMode: Text.WordWrap
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 8
                                Text {
                                    Layout.fillWidth: true
                                    text: "Платформа: " + jarvis.pluginPlatform + (jarvis.pluginSubprocessesSupported ? "" : " (процессы отключены)")
                                    color: "#7FA9BC"
                                    font.pixelSize: 10
                                }
                                ModuleButton {
                                    text: "ПРОВЕРИТЬ"
                                    Layout.preferredWidth: 108
                                    Layout.fillWidth: false
                                    bgColor: "#12374A"
                                    borderColor: "#2D718B"
                                    textColor: "#DDF8FF"
                                    onClicked: jarvis.refreshRuntimes()
                                }
                            }

                            Text {
                                Layout.fillWidth: true
                                visible: (jarvis.runtimes || []).length === 0
                                text: "Проверка интерпретаторов ещё не выполнялась — нажми «ПРОВЕРИТЬ»."
                                color: "#7896A8"
                                font.pixelSize: 10
                                wrapMode: Text.WordWrap
                            }

                            Repeater {
                                model: jarvis.runtimes
                                delegate: Rectangle {
                                    required property var modelData
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: rtCol.implicitHeight + 20
                                    radius: 12
                                    color: "#0C1722"
                                    border.color: modelData.available ? "#2D718B" : "#3A2730"
                                    ColumnLayout {
                                        id: rtCol
                                        anchors.left: parent.left
                                        anchors.right: parent.right
                                        anchors.top: parent.top
                                        anchors.margins: 10
                                        spacing: 4
                                        RowLayout {
                                            Layout.fillWidth: true
                                            Text {
                                                Layout.fillWidth: true
                                                text: modelData.title
                                                color: "#E4F6FC"
                                                font.pixelSize: 12
                                                font.bold: true
                                            }
                                            Text {
                                                text: modelData.status_label || (modelData.available ? "ДОСТУПЕН" : "НЕ НАЙДЕН")
                                                color: modelData.available ? "#78E5E3" : "#FF9B85"
                                                font.pixelSize: 9
                                                font.bold: true
                                            }
                                        }
                                        Text {
                                            Layout.fillWidth: true
                                            text: (modelData.detail || "") + (modelData.supports_host_api ? " · syscall bridge" : "")
                                            color: "#91ADBC"
                                            font.pixelSize: 10
                                            wrapMode: Text.WrapAnywhere
                                        }
                                        Text {
                                            Layout.fillWidth: true
                                            visible: !modelData.available && (modelData.install_hint || "").length > 0
                                            text: modelData.install_hint
                                            color: "#8EAABB"
                                            font.pixelSize: 10
                                            wrapMode: Text.WordWrap
                                        }
                                    }
                                }
                            }
                        }
                    }

                    // ---------------- Logs ----------------
                    ColumnLayout {
                        spacing: 8
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 6
                            TextField {
                                id: logFilterField
                                Layout.fillWidth: true
                                placeholderText: "ID модуля для фильтра (пусто — все)"
                                color: "#D7EAF3"
                                font.pixelSize: 11
                                background: Rectangle { radius: 8; color: "#0B1722"; border.color: "#285168" }
                                onAccepted: jarvis.refreshPluginLogs(text.trim())
                            }
                            ModuleButton {
                                text: "ВСЕ"
                                Layout.preferredWidth: 52
                                Layout.fillWidth: false
                                onClicked: {
                                    logFilterField.text = ""
                                    jarvis.refreshPluginLogs("")
                                }
                            }
                            ModuleButton {
                                text: "ОБНОВИТЬ"
                                Layout.preferredWidth: 98
                                Layout.fillWidth: false
                                bgColor: "#12374A"
                                borderColor: "#2D718B"
                                textColor: "#DDF8FF"
                                onClicked: jarvis.refreshPluginLogs(logFilterField.text.trim())
                            }
                        }

                        Text {
                            Layout.fillWidth: true
                            text: modulesRoot.selectedSummary()
                            color: "#8EAABB"
                            font.pixelSize: 10
                            wrapMode: Text.WrapAnywhere
                        }

                        ScrollView {
                            id: logsScroll
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            clip: true
                            contentWidth: availableWidth
                            Text {
                                width: logsScroll.availableWidth
                                text: (jarvis.pluginLogs || []).join("\n") || "Логов пока нет."
                                color: "#B7D4E2"
                                font.pixelSize: 10
                                font.family: "monospace"
                                wrapMode: Text.WrapAnywhere
                            }
                        }
                    }
                }
            }

            Timer {
                interval: 2500
                repeat: true
                running: panel.visible && panel.page === "modules"
                onTriggered: {
                    jarvis.refreshPlugins()
                    if (modulesRoot.tab === 2) jarvis.refreshPluginLogs(logFilterField.text.trim())
                }
            }
        }
    }

    Popup {
        id: pluginPermissionPopup
        objectName: "pluginPermissionPopup"
        property var promptData: ({})
        parent: Overlay.overlay
        anchors.centerIn: parent
        modal: true
        focus: true
        width: Math.min(win.width - 24, 470)
        height: Math.min(win.height - 56, 560)
        padding: 16
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

        function actionButtonText() {
            const act = String(promptData.action || "save")
            if (act === "start") return "РАЗРЕШИТЬ И ЗАПУСТИТЬ"
            if (act === "restart") return "РАЗРЕШИТЬ И ПЕРЕЗАПУСТИТЬ"
            if (act === "enable") return "РАЗРЕШИТЬ И ВКЛЮЧИТЬ"
            return "СОХРАНИТЬ ПРАВА"
        }

        function selectedPermissions() {
            const out = []
            for (let i = 0; i < permRepeater.count; i++) {
                const item = permRepeater.itemAt(i)
                if (item && item.checked) out.push(item.permId)
            }
            return out
        }

        background: Rectangle { radius: 18; color: "#101C29"; border.color: "#2D718B" }

        contentItem: ColumnLayout {
            spacing: 10

            RowLayout {
                Layout.fillWidth: true
                Text {
                    Layout.fillWidth: true
                    text: String(pluginPermissionPopup.promptData.action || "") === "save" ? "РАЗРЕШЕНИЯ МОДУЛЯ" : "ПОДТВЕРЖДЕНИЕ РАЗРЕШЕНИЙ"
                    color: "#E7F7FF"
                    font.pixelSize: 14
                    font.bold: true
                }
                ToolButton {
                    id: closePermBtn
                    text: "✕"
                    onClicked: pluginPermissionPopup.close()
                    contentItem: Text { text: closePermBtn.text; color: "#A6C4D3"; font.pixelSize: 16; horizontalAlignment: Text.AlignHCenter }
                }
            }

            Text {
                Layout.fillWidth: true
                text: String(pluginPermissionPopup.promptData.name || pluginPermissionPopup.promptData.pluginId || "") + " v" + String(pluginPermissionPopup.promptData.version || "") + "\nДействие: " + String(pluginPermissionPopup.promptData.actionTitle || pluginPermissionPopup.promptData.action || "")
                color: "#8AF1FF"
                font.pixelSize: 11
                font.bold: true
                wrapMode: Text.WrapAnywhere
            }

            Text {
                Layout.fillWidth: true
                text: "Модуль получит только отмеченные права (максимум — заявленные в manifest). Неотмеченные права заблокированы sandbox."
                color: "#A8C6D5"
                font.pixelSize: 10
                wrapMode: Text.WordWrap
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                ModuleButton {
                    text: "ВЫБРАТЬ ВСЕ"
                    Layout.preferredWidth: 132
                    onClicked: {
                        for (let i = 0; i < permRepeater.count; i++) {
                            const item = permRepeater.itemAt(i)
                            if (item) item.checked = true
                        }
                    }
                }
                ModuleButton {
                    text: "СНЯТЬ ВСЕ"
                    Layout.preferredWidth: 132
                    onClicked: {
                        for (let i = 0; i < permRepeater.count; i++) {
                            const item = permRepeater.itemAt(i)
                            if (item) item.checked = false
                        }
                    }
                }
            }

            ScrollView {
                id: permScroll
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                contentWidth: availableWidth
                ColumnLayout {
                    width: permScroll.availableWidth
                    spacing: 6
                    Repeater {
                        id: permRepeater
                        model: pluginPermissionPopup.promptData.permission_details || []
                        delegate: CheckBox {
                            id: permCheck
                            required property var modelData
                            property string permId: String(modelData.id || "")
                            Layout.fillWidth: true
                            checked: Boolean(modelData.checked)
                            padding: 8
                                                        indicator: Rectangle {
                                    x: permCheck.leftPadding
                                    y: permCheck.topPadding + 2
                                    width: 18
                                    height: 18
                                    radius: 4
                                    color: permCheck.checked ? "#2D9CDB" : "#0B1722"
                                    border.color: permCheck.checked ? "#61DDF5" : "#3E647A"
                                    border.width: 1
                                    Text {
                                        anchors.centerIn: parent
                                        visible: permCheck.checked
                                        text: "✓"
                                        color: "#06121B"
                                        font.pixelSize: 12
                                        font.bold: true
                                    }
                                }
                            contentItem: RowLayout {
                                spacing: 8
                                Item { Layout.preferredWidth: 18; Layout.preferredHeight: 1 }
                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: 2
                                    RowLayout {
                                        Layout.fillWidth: true
                                        Text {
                                            Layout.fillWidth: true
                                            text: String(permCheck.modelData.title || permCheck.permId) + " (" + permCheck.permId + ")"
                                            color: "#E4F6FC"
                                            font.pixelSize: 10
                                            font.bold: true
                                            wrapMode: Text.WordWrap
                                        }
                                        Text {
                                            text: permCheck.modelData.risk === "high" ? "ВЫСОКИЙ РИСК" : (permCheck.modelData.risk === "medium" ? "СРЕДНИЙ" : "НИЗКИЙ")
                                            color: permCheck.modelData.risk === "high" ? "#FF8F96" : (permCheck.modelData.risk === "medium" ? "#F3C969" : "#78E5E3")
                                            font.pixelSize: 8
                                            font.bold: true
                                        }
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        text: String(permCheck.modelData.description || "")
                                        color: "#8EAABB"
                                        font.pixelSize: 9
                                        wrapMode: Text.WordWrap
                                    }
                                }
                            }
                        }
                    }
                    Text {
                        Layout.fillWidth: true
                        visible: (pluginPermissionPopup.promptData.permission_details || []).length === 0
                        text: "Модуль не запрашивает разрешений."
                        color: "#8EAABB"
                        font.pixelSize: 10
                        wrapMode: Text.WordWrap
                    }
                }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                ModuleButton {
                    text: "ОТМЕНА"
                    onClicked: pluginPermissionPopup.close()
                }
                ModuleButton {
                    text: pluginPermissionPopup.actionButtonText()
                    bgColor: "#12374A"
                    borderColor: "#2D718B"
                    textColor: "#DDF8FF"
                    onClicked: {
                        const sel = pluginPermissionPopup.selectedPermissions()
                        const pid = String(pluginPermissionPopup.promptData.pluginId || "")
                        const act = String(pluginPermissionPopup.promptData.action || "save")
                        pluginPermissionPopup.close()
                        jarvis.confirmPluginPermissions(pid, sel, act)
                    }
                }
            }
        }
    }

    Popup {
        id: pluginPackagePreviewPopup
        objectName: "pluginPackagePreviewPopup"
        property var previewData: ({})
        parent: Overlay.overlay
        anchors.centerIn: parent
        modal: true
        focus: true
        width: Math.min(win.width - 24, 470)
        height: Math.min(win.height - 56, 580)
        padding: 16
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

        function allowDepsRequested() {
            return (pluginPackagePreviewPopup.previewData.dependencies || []).length > 0 && allowDepsCheck.checked
        }
        function selectedPermissions() {
            const out = []
            for (let i = 0; i < prevPermRepeater.count; i++) {
                const item = prevPermRepeater.itemAt(i)
                if (item && item.checked) out.push(item.permId)
            }
            return out
        }

        background: Rectangle { radius: 18; color: "#101C29"; border.color: "#2D718B" }

        contentItem: ColumnLayout {
            spacing: 10

            Text {
                Layout.fillWidth: true
                text: Boolean(pluginPackagePreviewPopup.previewData.already_installed) ? "ОБНОВЛЕНИЕ ПАКЕТА .JARVIS" : "ПРЕДПРОСМОТР ПАКЕТА .JARVIS"
                color: "#E7F7FF"
                font.pixelSize: 14
                font.bold: true
            }

            ScrollView {
                id: previewScroll
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                contentWidth: availableWidth

                ColumnLayout {
                    width: previewScroll.availableWidth
                    spacing: 8

                    Text {
                        Layout.fillWidth: true
                        text: String(pluginPackagePreviewPopup.previewData.name || "") + " v" + String(pluginPackagePreviewPopup.previewData.version || "") + " (" + String(pluginPackagePreviewPopup.previewData.id || "") + ")"
                        color: "#8AF1FF"
                        font.pixelSize: 12
                        font.bold: true
                        wrapMode: Text.WrapAnywhere
                    }
                    Text {
                        Layout.fillWidth: true
                        text: "Тип: " + String(pluginPackagePreviewPopup.previewData.type || "") + " · Runtime: " + String(pluginPackagePreviewPopup.previewData.runtime || "") + " " + String(pluginPackagePreviewPopup.previewData.runtime_version || "") + "\nАвтор: " + String(pluginPackagePreviewPopup.previewData.author || "—")
                        color: "#A8C6D5"
                        font.pixelSize: 10
                        wrapMode: Text.WrapAnywhere
                    }
                    Text {
                        Layout.fillWidth: true
                        visible: String(pluginPackagePreviewPopup.previewData.description || "").length > 0
                        text: String(pluginPackagePreviewPopup.previewData.description || "")
                        color: "#C4DCE8"
                        font.pixelSize: 10
                        wrapMode: Text.WordWrap
                    }
                    Text {
                        Layout.fillWidth: true
                        visible: Boolean(pluginPackagePreviewPopup.previewData.already_installed)
                        text: "Модуль уже установлен (версия " + String(pluginPackagePreviewPopup.previewData.installed_version || "") + "). Будет обновлён; права — только выбранные ниже."
                        color: "#F3C969"
                        font.pixelSize: 10
                        wrapMode: Text.WordWrap
                    }
                    Rectangle {
                        Layout.fillWidth: true
                        Layout.preferredHeight: rtWarnCol.implicitHeight + 16
                        visible: !Boolean(pluginPackagePreviewPopup.previewData.runtime_available)
                        radius: 8
                        color: "#2A1B18"
                        border.color: "#7A4A32"
                        ColumnLayout {
                            id: rtWarnCol
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.top: parent.top
                            anchors.margins: 8
                            spacing: 3
                            Text {
                                Layout.fillWidth: true
                                text: "Runtime сейчас недоступен: " + String(pluginPackagePreviewPopup.previewData.runtime_detail || "не найден")
                                color: "#FF9B85"
                                font.pixelSize: 10
                                font.bold: true
                                wrapMode: Text.WrapAnywhere
                            }
                            Text {
                                Layout.fillWidth: true
                                text: "Установить пакет можно, но для запуска потребуется установить интерпретатор в системе (на Android процессы отключены)."
                                color: "#D8C39A"
                                font.pixelSize: 9
                                wrapMode: Text.WordWrap
                            }
                        }
                    }

                    Text {
                        Layout.fillWidth: true
                        text: "РАЗРЕШЕНИЯ ПАКЕТА (" + String((pluginPackagePreviewPopup.previewData.permissions || []).length) + ") — выбери, какие выдать:"
                        color: "#D7EAF3"
                        font.pixelSize: 10
                        font.bold: true
                        wrapMode: Text.WordWrap
                    }

                    Repeater {
                        id: prevPermRepeater
                        model: pluginPackagePreviewPopup.previewData.permission_details || []
                        delegate: CheckBox {
                            id: prevPermCheck
                            required property var modelData
                            property string permId: String(modelData.id || "")
                            Layout.fillWidth: true
                            checked: Boolean(modelData.checked)
                            padding: 7
                                                        indicator: Rectangle {
                                    x: prevPermCheck.leftPadding
                                    y: prevPermCheck.topPadding + 2
                                    width: 18
                                    height: 18
                                    radius: 4
                                    color: prevPermCheck.checked ? "#2D9CDB" : "#0B1722"
                                    border.color: prevPermCheck.checked ? "#61DDF5" : "#3E647A"
                                    border.width: 1
                                    Text {
                                        anchors.centerIn: parent
                                        visible: prevPermCheck.checked
                                        text: "✓"
                                        color: "#06121B"
                                        font.pixelSize: 12
                                        font.bold: true
                                    }
                                }
                            background: Rectangle {
                                radius: 8
                                color: prevPermCheck.checked ? "#102936" : "#0B1722"
                                border.color: prevPermCheck.checked ? "#2D718B" : "#1E3442"
                            }
                            contentItem: RowLayout {
                                spacing: 8
                                Item { Layout.preferredWidth: 18; Layout.preferredHeight: 1 }
                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: 1
                                    Text {
                                        Layout.fillWidth: true
                                        text: String(prevPermCheck.modelData.title || prevPermCheck.permId) + " (" + prevPermCheck.permId + ")"
                                        color: "#E4F6FC"
                                        font.pixelSize: 10
                                        font.bold: true
                                        wrapMode: Text.WordWrap
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        text: String(prevPermCheck.modelData.description || "")
                                        color: "#8EAABB"
                                        font.pixelSize: 9
                                        wrapMode: Text.WordWrap
                                    }
                                }
                            }
                        }
                    }

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 4
                        visible: (pluginPackagePreviewPopup.previewData.dependencies || []).length > 0

                        Text {
                            Layout.fillWidth: true
                            text: "ЗАВИСИМОСТИ (" + String((pluginPackagePreviewPopup.previewData.dependencies || []).length) + "):"
                            color: "#F3C969"
                            font.pixelSize: 10
                            font.bold: true
                        }
                        Repeater {
                            model: pluginPackagePreviewPopup.previewData.dependencies || []
                            delegate: Text {
                                required property var modelData
                                Layout.fillWidth: true
                                text: "• " + String(modelData.label || "")
                                color: "#C4DCE8"
                                font.pixelSize: 10
                                wrapMode: Text.WrapAnywhere
                            }
                        }
                        CheckBox {
                            id: allowDepsCheck
                            objectName: "allowDepsCheck"
                            Layout.fillWidth: true
                            checked: false
                            enabled: jarvis.pluginSubprocessesSupported
                            padding: 4
                                                        indicator: Rectangle {
                                    x: allowDepsCheck.leftPadding
                                    y: allowDepsCheck.topPadding + 2
                                    width: 18
                                    height: 18
                                    radius: 4
                                    color: allowDepsCheck.checked ? "#2D9CDB" : "#0B1722"
                                    border.color: allowDepsCheck.checked ? "#61DDF5" : "#3E647A"
                                    border.width: 1
                                    Text {
                                        anchors.centerIn: parent
                                        visible: allowDepsCheck.checked
                                        text: "✓"
                                        color: "#06121B"
                                        font.pixelSize: 12
                                        font.bold: true
                                    }
                                }
                            contentItem: RowLayout {
                                spacing: 8
                                Item { Layout.preferredWidth: 18; Layout.preferredHeight: 1 }
                                Text {
                                    Layout.fillWidth: true
                                    text: "Разрешить установку зависимостей" + (jarvis.pluginSubprocessesSupported ? " (права им не выдаются)" : " (недоступно на Android)")
                                    color: jarvis.pluginSubprocessesSupported ? "#E4F6FC" : "#7B8B95"
                                    font.pixelSize: 10
                                    wrapMode: Text.WordWrap
                                }
                            }
                        }
                    }
                }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                ModuleButton {
                    text: "ОТМЕНА"
                    onClicked: pluginPackagePreviewPopup.close()
                }
                ModuleButton {
                    text: Boolean(pluginPackagePreviewPopup.previewData.already_installed) ? "ОБНОВИТЬ" : "УСТАНОВИТЬ"
                    bgColor: "#12374A"
                    borderColor: "#2D718B"
                    textColor: "#DDF8FF"
                    enabled: !jarvis.pluginBusy
                    onClicked: {
                        const sel = pluginPackagePreviewPopup.selectedPermissions()
                        const p = String(pluginPackagePreviewPopup.previewData.path || "")
                        pluginPackagePreviewPopup.close()
                        jarvis.installPluginPackage(p, sel, pluginPackagePreviewPopup.allowDepsRequested())
                    }
                }
            }
        }
    }

    Popup {
        id: uninstallConfirmPopup
        objectName: "uninstallConfirmPopup"
        property string pluginId: ""
        property string pluginName: ""
        parent: Overlay.overlay
        anchors.centerIn: parent
        modal: true
        focus: true
        width: Math.min(win.width - 24, 420)
        height: Math.min(win.height - 64, 220)
        padding: 18
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

        background: Rectangle { radius: 16; color: "#141A26"; border.color: "#5A2D3B" }

        contentItem: ColumnLayout {
            spacing: 12
            Text {
                Layout.fillWidth: true
                text: "УДАЛИТЬ МОДУЛЬ?"
                color: "#FF9B85"
                font.pixelSize: 13
                font.bold: true
            }
            Text {
                Layout.fillWidth: true
                text: "Модуль «" + uninstallConfirmPopup.pluginName + "» (" + uninstallConfirmPopup.pluginId + ") будет остановлен и удалён из системы."
                color: "#D7EAF3"
                font.pixelSize: 11
                wrapMode: Text.WordWrap
            }
            Item { Layout.fillHeight: true }
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                ModuleButton {
                    text: "ОТМЕНА"
                    onClicked: uninstallConfirmPopup.close()
                }
                ModuleButton {
                    text: "УДАЛИТЬ"
                    bgColor: "#2A1620"
                    borderColor: "#A84B56"
                    textColor: "#FFB0B5"
                    enabled: !jarvis.pluginBusy
                    onClicked: {
                        const pid = uninstallConfirmPopup.pluginId
                        uninstallConfirmPopup.close()
                        jarvis.uninstallPlugin(pid)
                    }
                }
            }
        }
    }

    Connections {
        target: jarvis
        function onPluginPermissionPrompt(payload) {
            if (!payload) return
            pluginPermissionPopup.promptData = payload
            pluginPermissionPopup.open()
        }
        function onPluginPreviewReady(preview) {
            if (!preview) return
            if (preview.ok) {
                pluginPackagePreviewPopup.previewData = preview
                pluginPackagePreviewPopup.open()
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
