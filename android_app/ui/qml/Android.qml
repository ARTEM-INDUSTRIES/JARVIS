import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ApplicationWindow {
    id: win
    visible: true
    width: 420
    height: 860
    minimumWidth: 340
    minimumHeight: 620
    color: "#070B12"
    title: "JARVIS"

    property string panelPage: "settings"
    property color cyan: "#61DDF5"

    background: Rectangle {
        color: "#070B12"
        Rectangle {
            width: parent.width * 1.1
            height: width
            radius: width / 2
            anchors.horizontalCenter: parent.horizontalCenter
            y: parent.height * 0.18
            color: "#0A2433"
            opacity: 0.22
        }
        Rectangle {
            width: parent.width * 0.85
            height: width
            radius: width / 2
            anchors.horizontalCenter: parent.horizontalCenter
            y: parent.height * 0.52
            color: "#0D3548"
            opacity: 0.10
        }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 68
            color: "#0B121D"
            border.color: "#172A38"
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 16
                anchors.rightMargin: 12
                spacing: 9
                Rectangle {
                    Layout.preferredWidth: 38
                    Layout.preferredHeight: 38
                    radius: 12
                    color: "#102C3D"
                    border.color: "#28647D"
                    Text { anchors.centerIn: parent; text: "≋"; color: "#8AF1FF"; font.pixelSize: 27; font.bold: true }
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 1
                    Text { text: "J.A.R.V.I.S."; color: "#E9F8FF"; font.pixelSize: 15; font.bold: true; font.letterSpacing: 2 }
                    Text { text: "MOBILE INTELLIGENCE"; color: "#6E94A8"; font.pixelSize: 8; font.letterSpacing: 1.4 }
                }
                ToolButton {
                    text: "МОДУЛИ"
                    onClicked: modulesPopup.open()
                    contentItem: Text { text: parent.text; color: "#A8C6D5"; font.pixelSize: 9; font.bold: true; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                    background: Rectangle { radius: 8; color: parent.down ? "#18394B" : "#101F2C"; border.color: "#1F3A4B" }
                }
                ToolButton {
                    text: "ЗАДАЧИ"
                    onClicked: todoPopup.open()
                    contentItem: Text { text: parent.text; color: "#A8C6D5"; font.pixelSize: 9; font.bold: true; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                    background: Rectangle { radius: 8; color: parent.down ? "#18394B" : "#101F2C"; border.color: "#1F3A4B" }
                }
                ToolButton {
                    text: "⚙"
                    onClicked: settingsPopup.open()
                    contentItem: Text { text: parent.text; color: "#A8C6D5"; font.pixelSize: 19; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                    background: Rectangle { radius: 8; color: parent.down ? "#18394B" : "#101F2C"; border.color: "#1F3A4B" }
                }
            }
        }

        ColumnLayout {
            Layout.fillWidth: true
            Layout.topMargin: 15
            spacing: 4
            Text { Layout.alignment: Qt.AlignHCenter; text: "JARVIS REMOTE"; color: "#6F9AAF"; font.pixelSize: 9; font.letterSpacing: 2.4 }
            Text { Layout.alignment: Qt.AlignHCenter; text: "Я на связи."; color: "#F0FAFF"; font.pixelSize: 27; font.weight: Font.DemiBold }
            Text {
                Layout.alignment: Qt.AlignHCenter
                Layout.leftMargin: 18
                Layout.rightMargin: 18
                text: jarvis.connected ? "Подключено к твоему компьютеру" : "Подключи Jarvis Core в настройках"
                color: "#8BA8B8"
                font.pixelSize: 11
                horizontalAlignment: Text.AlignHCenter
            }
        }

        Item {
            id: reactorArea
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(290, win.height * 0.34)
            Layout.topMargin: 0
            Item {
                id: reactor
                objectName: "jarvisReactorLogo"
                width: Math.min(parent.width - 30, parent.height - 12, 280)
                height: width
                anchors.centerIn: parent
                Rectangle {
                    anchors.centerIn: parent
                    width: parent.width * 0.98; height: width; radius: width / 2
                    color: "transparent"; border.width: 1; border.color: "#1B5269"; opacity: 0.55
                }
                Item {
                    id: orbitalSystem
                    anchors.fill: parent
                    RotationAnimation on rotation { from: 0; to: 360; duration: 34000; loops: Animation.Infinite }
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
                    Rectangle { width: parent.width * 0.8; height: width; radius: width / 2; anchors.centerIn: parent; color: "transparent"; border.width: 1; border.color: "#367E9B"; opacity: 0.48 }
                    Repeater {
                        model: 8
                        delegate: Rectangle {
                            width: 4; height: 4; radius: 2
                            color: index % 2 === 0 ? "#A7F5FF" : "#4CAED0"
                            x: orbitalSystem.width / 2 + Math.cos(index * Math.PI / 4) * orbitalSystem.width * 0.46 - width / 2
                            y: orbitalSystem.height / 2 + Math.sin(index * Math.PI / 4) * orbitalSystem.height * 0.46 - height / 2
                        }
                    }
                }
                Item {
                    anchors.centerIn: parent
                    width: parent.width * 0.73; height: width
                    RotationAnimation on rotation { from: 360; to: 0; duration: 26000; loops: Animation.Infinite }
                    Rectangle { anchors.centerIn: parent; width: parent.width * 0.94; height: width; radius: width / 2; color: "transparent"; border.width: 1.2; border.color: "#2A718D"; opacity: 0.72 }
                    Rectangle { width: 6; height: 6; radius: 3; color: "#B6F9FF"; anchors.horizontalCenter: parent.horizontalCenter; y: 1 }
                }
                Rectangle {
                    id: reactorGlow
                    anchors.centerIn: parent
                    width: parent.width * 0.53; height: width; radius: width / 2
                    color: "#0A4058"; opacity: jarvis.busy ? 0.62 : 0.38
                    scale: jarvis.busy ? 1.08 : 1.0
                    Behavior on scale { NumberAnimation { duration: 450 } }
                    Behavior on opacity { NumberAnimation { duration: 450 } }
                }
                Rectangle {
                    anchors.centerIn: parent
                    width: parent.width * 0.39; height: width; radius: width / 2
                    color: "#0B2637"; border.width: 2; border.color: jarvis.connected ? "#6DEBFF" : "#477184"
                    Rectangle { anchors.centerIn: parent; width: parent.width * 0.72; height: width; radius: width / 2; color: "#1B7897"; opacity: 0.5 }
                    Rectangle { anchors.centerIn: parent; width: parent.width * 0.40; height: width; radius: width / 2; color: "#DDFDFF"; opacity: 0.92 }
                }
                MouseArea { anchors.fill: parent; onClicked: messageField.forceActiveFocus() }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 110
            Layout.leftMargin: 14
            Layout.rightMargin: 14
            Layout.bottomMargin: 8
            radius: 14
            color: "#09131E"
            border.color: "#18374A"
            clip: true
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 9
                spacing: 5
                RowLayout {
                    Layout.fillWidth: true
                    Text { text: "ДИАЛОГ"; color: "#6F91A4"; font.pixelSize: 9; font.bold: true; font.letterSpacing: 1.6 }
                    Item { Layout.fillWidth: true }
                    ToolButton { text: "Очистить"; onClicked: jarvis.clearChat(); contentItem: Text { text: parent.text; color: "#74CDE0"; font.pixelSize: 9 } }
                }
                ListView {
                    id: conversation
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    spacing: 5
                    model: jarvis.messages
                    boundsBehavior: Flickable.StopAtBounds
                    delegate: Rectangle {
                        width: conversation.width
                        height: messageText.implicitHeight + 14
                        radius: 9
                        color: modelData.role === "user" ? "#12374A" : "#101F2C"
                        border.color: modelData.role === "user" ? "#245A73" : "#1A3546"
                        Text {
                            id: messageText
                            anchors.fill: parent
                            anchors.margins: 7
                            text: modelData.content
                            color: "#DDEEF5"
                            font.pixelSize: 10
                            wrapMode: Text.WordWrap
                        }
                    }
                    onCountChanged: positionViewAtEnd()
                    Text {
                        anchors.centerIn: parent
                        visible: conversation.count === 0
                        text: "Скажи Jarvis, что нужно сделать."
                        color: "#68879A"
                        font.pixelSize: 10
                    }
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 14
            Layout.rightMargin: 14
            Layout.bottomMargin: 7
            spacing: 7
            TextField {
                id: messageField
                Layout.fillWidth: true
                placeholderText: "Напиши сообщение Jarvis…"
                color: "#E7F5FA"
                placeholderTextColor: "#648294"
                font.pixelSize: 12
                selectByMouse: false
                background: Rectangle { radius: 12; color: "#0D1A27"; border.color: "#27536A" }
                onAccepted: sendButton.clicked()
            }
            Button {
                id: sendButton
                enabled: !jarvis.busy && jarvis.connected && messageField.text.trim().length > 0
                text: jarvis.busy ? "…" : "➤"
                onClicked: {
                    if (jarvis.sendMessage(messageField.text)) {
                        messageField.text = ""
                        messageField.focus = false
                    }
                }
                background: Rectangle { radius: 12; color: sendButton.enabled ? "#12465A" : "#172531"; border.color: "#2C718B" }
                contentItem: Text { text: sendButton.text; color: "#D8F7FF"; font.pixelSize: 18; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 17
            Layout.rightMargin: 17
            Layout.bottomMargin: 10
            Text {
                Layout.fillWidth: true
                text: jarvis.statusText
                color: jarvis.connected ? "#69D8C0" : "#D5A76B"
                font.pixelSize: 9
                elide: Text.ElideRight
            }
            Text { text: jarvis.modelName; color: "#6E91A3"; font.pixelSize: 8; elide: Text.ElideRight }
        }
    }

    Popup {
        id: settingsPopup
        modal: true
        focus: true
        anchors.centerIn: Overlay.overlay
        width: Math.min(win.width - 30, 390)
        height: Math.min(win.height - 60, 410)
        padding: 18
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        background: Rectangle { radius: 18; color: "#0C1722"; border.color: "#28566D" }
        onOpened: { hostField.text = jarvis.serverUrl; tokenField.text = jarvis.apiToken }
        contentItem: ColumnLayout {
            spacing: 10
            Text { text: "ПОДКЛЮЧЕНИЕ К JARVIS CORE"; color: "#DFF7FF"; font.pixelSize: 13; font.bold: true; font.letterSpacing: 0.7 }
            Text { Layout.fillWidth: true; text: "Укажи IP-адрес компьютера и API-токен из файла ~/.config/jarvis/remote-api.token. Телефон и компьютер должны быть в одной сети или подключены через VPN."; color: "#8BA7B8"; font.pixelSize: 10; wrapMode: Text.WordWrap }
            Text { text: "АДРЕС СЕРВЕРА"; color: "#6F91A4"; font.pixelSize: 9; font.bold: true }
            TextField { id: hostField; Layout.fillWidth: true; placeholderText: "http://192.168.1.100:8765"; color: "#E7F5FA"; font.pixelSize: 11; background: Rectangle { radius: 9; color: "#07101A"; border.color: "#284F64" } }
            Text { text: "API TOKEN"; color: "#6F91A4"; font.pixelSize: 9; font.bold: true }
            TextField { id: tokenField; Layout.fillWidth: true; placeholderText: "Вставь токен с компьютера"; echoMode: TextInput.Password; color: "#E7F5FA"; font.pixelSize: 10; background: Rectangle { radius: 9; color: "#07101A"; border.color: "#284F64" } }
            Text { Layout.fillWidth: true; text: jarvis.statusText; color: jarvis.connected ? "#68D7BA" : "#D7A66B"; font.pixelSize: 9; wrapMode: Text.WordWrap }
            Item { Layout.fillHeight: true }
            RowLayout {
                Layout.fillWidth: true
                Button { text: "ПРОВЕРИТЬ"; onClicked: jarvis.saveConnection(hostField.text, tokenField.text); Layout.fillWidth: true; background: Rectangle { radius: 10; color: "#12374A"; border.color: "#2D718B" }; contentItem: Text { text: parent.text; color: "#DDF8FF"; font.pixelSize: 10; font.bold: true; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter } }
                Button { text: "ГОТОВО"; onClicked: settingsPopup.close(); background: Rectangle { radius: 10; color: "#182735"; border.color: "#2A4557" }; contentItem: Text { text: parent.text; color: "#BCD6E3"; font.pixelSize: 10; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter } }
            }
            Text { Layout.fillWidth: true; text: "Безопасность: не открывай порт 8765 наружу через роутер. Для подключения вне дома используй VPN."; color: "#7F98A8"; font.pixelSize: 9; wrapMode: Text.WordWrap }
        }
    }

    Popup {
        id: modulesPopup
        modal: true
        anchors.centerIn: Overlay.overlay
        width: Math.min(win.width - 30, 370)
        height: 280
        padding: 18
        background: Rectangle { radius: 18; color: "#0C1722"; border.color: "#28566D" }
        contentItem: ColumnLayout {
            spacing: 12
            Text { text: "МОДУЛИ JARVIS"; color: "#E1F7FF"; font.pixelSize: 14; font.bold: true }
            Rectangle { Layout.fillWidth: true; height: 1; color: "#263D4D" }
            Text { text: "КАТАЛОГ РАСШИРЕНИЙ"; color: "#75D9E8"; font.pixelSize: 10; font.bold: true }
            Text { Layout.fillWidth: true; text: "Модули сообщества, пользовательские расширения и SDK появятся в следующих версиях."; color: "#91AABB"; font.pixelSize: 11; wrapMode: Text.WordWrap }
            Rectangle { Layout.fillWidth: true; radius: 10; color: "#102535"; border.color: "#23516A"; height: 46; Text { anchors.centerIn: parent; text: "COMING SOON"; color: "#76DDF1"; font.bold: true; font.pixelSize: 11; font.letterSpacing: 2 } }
            Item { Layout.fillHeight: true }
            Button { Layout.fillWidth: true; text: "ЗАКРЫТЬ"; onClicked: modulesPopup.close(); background: Rectangle { radius: 10; color: "#12374A"; border.color: "#2D718B" }; contentItem: Text { text: parent.text; color: "#DDF8FF"; font.pixelSize: 10; font.bold: true; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter } }
        }
    }


    Popup {
        id: todoPopup
        modal: true
        focus: true
        anchors.centerIn: Overlay.overlay
        width: Math.min(win.width - 24, 410)
        height: Math.min(win.height - 70, 620)
        padding: 18
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        onOpened: jarvis.loadTodoTasks()
        background: Rectangle { radius: 20; color: "#0C1722"; border.color: "#28566D" }
        contentItem: ColumnLayout {
            spacing: 11
            RowLayout {
                Layout.fillWidth: true
                Text { text: "МОИ ЗАДАЧИ"; color: "#E7F7FF"; font.pixelSize: 16; font.bold: true; Layout.fillWidth: true }
                ToolButton { text: "✕"; onClicked: todoPopup.close() }
            }
            Text {
                text: jarvis.todoTasks.length + " задач · " + jarvis.todoTasks.filter(function(task) { return task.completed }).length + " выполнено"
                color: "#83A7B9"; font.pixelSize: 10
            }
            ListView {
                id: androidTodoList
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                spacing: 7
                model: jarvis.todoTasks
                delegate: Rectangle {
                    width: androidTodoList.width
                    height: 58
                    radius: 11
                    color: "#0D1B28"
                    border.color: "#1D3A4B"
                    RowLayout {
                        anchors.fill: parent
                        anchors.margins: 8
                        CheckBox {
                            checked: modelData.completed
                            onToggled: jarvis.setTodoTaskCompleted(modelData.id, checked)
                        }
                        Text {
                            Layout.fillWidth: true
                            text: modelData.title
                            color: modelData.completed ? "#7695A5" : "#DCEEF6"
                            font.pixelSize: 11
                            font.strikeout: modelData.completed
                            wrapMode: Text.WordWrap
                        }
                        ToolButton { text: "×"; onClicked: jarvis.removeTodoTask(modelData.id) }
                    }
                }
            }
            TextField {
                id: androidNewTask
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
                    if (androidNewTask.text.trim().length) jarvis.addTodoTask(androidNewTask.text)
                    androidNewTask.text = ""
                }
            }
        }
    }

    Connections {
        target: jarvis
        function onTodoOpenRequested() { todoPopup.open() }
    }

}
