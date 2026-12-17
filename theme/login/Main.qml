// Desktop-Aura's login screen (an SDDM theme), in the same palette, fonts and
// framed-panel style as elecdex. theme/aura-theme.py fills theme.conf with the
// palette and copies in the wallpaper and fonts; setup.sh installs the result
// as /usr/share/sddm/themes/desktop-aura.
//
// Every monitor shows the wallpaper; the primary one also shows the clock,
// the login panel and the power buttons.

import QtQuick 2.11

Rectangle {
    id: root
    width: 1920
    height: 1080
    color: config.s1

    readonly property bool main: typeof primaryScreen === "undefined" || primaryScreen
    property int sessionIndex: sessionModel.lastIndex >= 0 ? sessionModel.lastIndex : 0
    property int userIndex: userModel.lastIndex >= 0 ? userModel.lastIndex : 0
    property string message: ""
    property color messageColor: config.danger
    readonly property real unit: Math.max(0.6, Math.min(width / 1920, height / 1080))

    FontLoader { id: display; source: "fonts/ChakraPetch-Medium.ttf" }
    FontLoader { source: "fonts/ChakraPetch-SemiBold.ttf" }
    FontLoader { source: "fonts/ChakraPetch-Regular.ttf" }
    FontLoader { id: ui; source: "fonts/SairaCondensed-Medium.ttf" }
    FontLoader { source: "fonts/SairaCondensed-Regular.ttf" }
    FontLoader { source: "fonts/SairaCondensed-SemiBold.ttf" }
    FontLoader { id: mono; source: "fonts/JetBrainsMono.ttf" }

    // The names behind sessionModel and userModel, to step through.
    Repeater { id: sessions; model: sessionModel; delegate: Item { property string label: model.name } }
    Repeater { id: users; model: userModel; delegate: Item { property string label: model.name } }

    // (sessions.count makes the binding follow the list as it fills.)
    readonly property string sessionName: sessions.count > sessionIndex && sessions.itemAt(sessionIndex)
                                          ? sessions.itemAt(sessionIndex).label : ""

    function login() {
        if (userField.text === "") {
            userField.forceActiveFocus()
            return
        }
        message = ""
        busy.running = true
        sddm.login(userField.text, passwordField.text, sessionIndex)
    }

    Connections {
        target: sddm
        function onLoginFailed() {
            busy.running = false
            messageColor = config.danger
            message = "ACCESS DENIED"
            passwordField.text = ""
            passwordField.forceActiveFocus()
            shake.start()
        }
        function onLoginSucceeded() {
            busy.running = false
            messageColor = config.ok
            message = "ACCESS GRANTED"
        }
    }

    Image {
        anchors.fill: parent
        source: config.background
        fillMode: Image.PreserveAspectCrop
        asynchronous: false
        smooth: true
    }

    // A text label in the UI face, letter-spaced as elecdex labels are.
    component Label: Text {
        color: config.muted
        font.family: ui.name
        font.pixelSize: 15 * unit
        font.letterSpacing: 3 * unit
        font.capitalization: Font.AllUppercase
    }

    // A frame with two corners cut off, elecdex's panel.
    component Frame: Canvas {
        property color edge: config.accentDim
        property color fill: config.panel
        property real notch: 14 * unit
        onEdgeChanged: requestPaint()
        onWidthChanged: requestPaint()
        onHeightChanged: requestPaint()
        onPaint: {
            var c = getContext("2d")
            c.reset()
            var w = width - 1, h = height - 1, n = notch
            c.beginPath()
            c.moveTo(0.5 + n, 0.5)
            c.lineTo(w, 0.5)
            c.lineTo(w, h - n)
            c.lineTo(w - n, h)
            c.lineTo(0.5, h)
            c.lineTo(0.5, 0.5 + n)
            c.closePath()
            c.fillStyle = fill
            c.fill()
            c.lineWidth = 1
            c.strokeStyle = edge
            c.stroke()
        }
    }

    // A field: its label, the text, and a line under it that lights on focus.
    component Field: Item {
        property alias label: caption.text
        property alias input: entry
        property alias text: entry.text
        property bool secret: false
        width: 360 * unit
        height: 66 * unit
        Label { id: caption; anchors.top: parent.top }
        TextInput {
            id: entry
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: underline.top
            anchors.bottomMargin: 6 * unit
            color: config.strong
            font.family: secret ? mono.name : ui.name
            font.pixelSize: (secret ? 20 : 24) * unit
            font.letterSpacing: secret ? 4 * unit : 1 * unit
            echoMode: secret ? TextInput.Password : TextInput.Normal
            passwordCharacter: "\u25aa"
            selectionColor: config.accent
            selectedTextColor: config.s1
            clip: true
            cursorDelegate: Rectangle {
                width: 2 * unit
                color: config.accent
                visible: entry.activeFocus
                SequentialAnimation on opacity {
                    loops: Animation.Infinite
                    running: entry.activeFocus
                    NumberAnimation { to: 0; duration: 530; easing.type: Easing.InOutQuad }
                    NumberAnimation { to: 1; duration: 530; easing.type: Easing.InOutQuad }
                }
            }
            Keys.onReturnPressed: root.login()
            Keys.onEnterPressed: root.login()
        }
        Rectangle {
            id: underline
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            height: entry.activeFocus ? 2 : 1
            color: entry.activeFocus ? config.accent : config.accentDim
        }
        MouseArea {
            anchors.fill: parent
            onClicked: entry.forceActiveFocus()
            cursorShape: Qt.IBeamCursor
            propagateComposedEvents: true
        }
    }

    // A text button, in capitals, lit on hover.
    component TextButton: Text {
        id: button
        signal clicked()
        property color normal: config.muted
        color: hover.containsMouse ? config.strong : normal
        font.family: ui.name
        font.pixelSize: 16 * unit
        font.letterSpacing: 3 * unit
        font.capitalization: Font.AllUppercase
        Behavior on color { ColorAnimation { duration: 120 } }
        MouseArea {
            id: hover
            anchors.fill: parent
            anchors.margins: -8 * unit
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: button.clicked()
        }
    }

    // ------------------------------------------------------------------
    // The other monitors: just the time, small, in a corner.

    Text {
        visible: !main
        anchors.left: parent.left
        anchors.bottom: parent.bottom
        anchors.margins: 48 * unit
        color: config.muted
        font.family: display.name
        font.pixelSize: 28 * unit
        text: clock.time
    }

    // ------------------------------------------------------------------
    // The primary monitor

    Item {
        id: clock
        property string time: Qt.formatTime(new Date(), "HH:mm")
        property string date: Qt.formatDate(new Date(), "dddd  \u00b7  d MMMM yyyy")
        Timer {
            interval: 1000
            running: true
            repeat: true
            onTriggered: {
                clock.time = Qt.formatTime(new Date(), "HH:mm")
                clock.date = Qt.formatDate(new Date(), "dddd  \u00b7  d MMMM yyyy")
            }
        }
    }

    Column {
        id: panel
        visible: main
        x: Math.round(parent.width * 0.09)
        anchors.verticalCenter: parent.verticalCenter
        spacing: 0

        Row {
            spacing: 12 * unit
            // The machine's logo in the palette (LOGO in its theme settings) ...
            Image {
                visible: !!config.logo
                source: config.logo ? config.logo : ""
                width: 30 * unit
                height: 30 * unit
                sourceSize.width: 128
                sourceSize.height: 128
                smooth: true
                mipmap: true
                anchors.verticalCenter: parent.verticalCenter
            }
            // ... else elecdex's hexagon.
            Canvas {
                visible: !config.logo
                width: 22 * unit
                height: 22 * unit
                anchors.verticalCenter: parent.verticalCenter
                onPaint: {
                    var c = getContext("2d"), w = width, h = height
                    c.reset()
                    c.strokeStyle = config.accent
                    c.lineWidth = 2
                    c.beginPath()
                    for (var k = 0; k < 6; k++) {
                        var a = Math.PI / 3 * k - Math.PI / 2
                        var px = w / 2 + (w / 2 - 2) * Math.cos(a), py = h / 2 + (h / 2 - 2) * Math.sin(a)
                        if (k === 0) c.moveTo(px, py); else c.lineTo(px, py)
                    }
                    c.closePath()
                    c.stroke()
                }
            }
            Text {
                text: sddm.hostName ? sddm.hostName : "DESKTOP-AURA"
                color: config.accent
                font.family: ui.name
                font.weight: Font.DemiBold
                font.pixelSize: 20 * unit
                font.letterSpacing: 6 * unit
                font.capitalization: Font.AllUppercase
            }
        }

        Item { width: 1; height: 18 * unit }
        Text {
            text: clock.time
            color: config.strong
            font.family: display.name
            font.pixelSize: 132 * unit
            lineHeight: 0.82
        }
        Label {
            text: clock.date
            font.pixelSize: 20 * unit
            color: config.accent
        }
        Item { width: 1; height: 42 * unit }

        Item {
            id: card
            width: 460 * unit
            height: form.height + 56 * unit
            Frame { anchors.fill: parent }
            SequentialAnimation {
                id: shake
                NumberAnimation { target: card; property: "x"; to: -10 * unit; duration: 45 }
                NumberAnimation { target: card; property: "x"; to: 10 * unit; duration: 70 }
                NumberAnimation { target: card; property: "x"; to: -6 * unit; duration: 60 }
                NumberAnimation { target: card; property: "x"; to: 0; duration: 45 }
            }

            Column {
                id: form
                x: 32 * unit
                y: 28 * unit
                spacing: 22 * unit

                Field {
                    id: userField
                    label: "User"
                    text: userModel.lastUser ? userModel.lastUser : ""
                    KeyNavigation.tab: passwordField.input
                }
                Field {
                    id: passwordField
                    label: "Passphrase"
                    secret: true
                    KeyNavigation.tab: userField.input
                }

                Row {
                    spacing: 18 * unit
                    Rectangle {
                        id: go
                        width: 150 * unit
                        height: 42 * unit
                        color: goArea.pressed ? config.strong : (goArea.containsMouse ? config.accent : config.accentSoft)
                        Behavior on color { ColorAnimation { duration: 120 } }
                        Text {
                            anchors.centerIn: parent
                            text: busy.running ? "\u2026" : "LOG IN"
                            color: config.s1
                            font.family: display.name
                            font.weight: Font.DemiBold
                            font.pixelSize: 17 * unit
                            font.letterSpacing: 3 * unit
                        }
                        MouseArea {
                            id: goArea
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: root.login()
                        }
                        Timer { id: busy; interval: 15000; onTriggered: running = false }
                    }
                    Column {
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 2 * unit
                        Label { text: "Session"; font.pixelSize: 12 * unit }
                        Row {
                            spacing: 10 * unit
                            TextButton {
                                text: "\u25c2"
                                visible: sessions.count > 1
                                onClicked: sessionIndex = (sessionIndex + sessions.count - 1) % sessions.count
                            }
                            Text {
                                text: root.sessionName
                                color: config.accent
                                font.family: ui.name
                                font.pixelSize: 17 * unit
                                font.letterSpacing: 1 * unit
                            }
                            TextButton {
                                text: "\u25b8"
                                visible: sessions.count > 1
                                onClicked: sessionIndex = (sessionIndex + 1) % sessions.count
                            }
                        }
                    }
                }

                Label {
                    height: 18 * unit
                    text: message !== "" ? message
                          : (keyboard.capsLock.enabled ? "Caps Lock is on" : "")
                    color: message !== "" ? messageColor : config.warn
                    font.pixelSize: 14 * unit
                }
            }
        }
    }

    Row {
        visible: main
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.margins: 48 * unit
        spacing: 36 * unit
        TextButton { text: "Suspend"; visible: sddm.canSuspend; onClicked: sddm.suspend() }
        TextButton { text: "Restart"; visible: sddm.canReboot; onClicked: sddm.reboot() }
        TextButton {
            text: "Shut down"
            visible: sddm.canPowerOff
            normal: config.accent
            onClicked: sddm.powerOff()
        }
    }

    Component.onCompleted: {
        if (!main)
            return
        if (userField.text === "")
            userField.input.forceActiveFocus()
        else
            passwordField.input.forceActiveFocus()
    }
}
