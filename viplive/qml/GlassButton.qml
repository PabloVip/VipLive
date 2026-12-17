import QtQuick

Item {
    id: b
    property string text
    property string icon
    property bool accent: false
    property bool primary: false
    property real size: 34
    property real fontSize: 13
    property real iconSize: size * 0.5
    property string tip: ""
    // nombre para VoiceOver (los botones de solo icono): si no, el texto o la ayuda
    property string accessibleName: ""
    signal clicked

    Accessible.role: Accessible.Button
    Accessible.name: accessibleName !== "" ? accessibleName : text !== "" ? text : tip
    Accessible.onPressAction: if (enabled) clicked()

    readonly property bool round: text === ""
    readonly property real pad: size * 0.46
    implicitHeight: size
    implicitWidth: round ? size : row.implicitWidth + 2 * pad
    opacity: enabled ? 1 : 0.38
    scale: ma.pressed ? 0.95 : 1
    Behavior on scale { NumberAnimation { duration: 120; easing.type: Easing.OutCubic } }

    Rectangle {
        id: bg
        anchors.fill: parent
        radius: height / 2
        color: b.accent ? (ma.containsMouse ? "#9d74ff" : "#8b5cf6")
             : b.primary ? (ma.containsMouse ? "#ffffff" : "#f2f2f5")
             : Qt.rgba(1, 1, 1, ma.containsMouse ? 0.20 : 0.11)
        border.width: 1
        border.color: Qt.rgba(1, 1, 1, b.primary ? 0 : 0.20)
        Behavior on color { ColorAnimation { duration: 140 } }
        Rectangle {
            anchors.fill: parent; radius: parent.radius
            gradient: Gradient {
                GradientStop { position: 0.0; color: Qt.rgba(1, 1, 1, 0.16) }
                GradientStop { position: 0.55; color: Qt.rgba(1, 1, 1, 0.0) }
            }
        }
    }
    Row {
        id: row
        anchors.centerIn: parent
        spacing: 7
        Icon {
            visible: b.icon !== ""
            name: b.icon
            size: b.iconSize
            anchors.verticalCenter: parent.verticalCenter
            color: b.primary ? "#14121c" : "white"
        }
        Text {
            visible: b.text !== ""
            text: b.text
            font.pixelSize: b.fontSize
            font.weight: Font.DemiBold
            color: b.primary ? "#14121c" : "white"
            anchors.verticalCenter: parent.verticalCenter
        }
    }
    MouseArea {
        id: ma
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: b.clicked()
    }
    ToolTipLite { text: b.tip; show: ma.containsMouse && b.tip !== "" }
}
