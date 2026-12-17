import QtQuick

Item {
    id: s
    property real value: 0
    property string accessibleName: ""
    signal moved(real v)
    Accessible.role: Accessible.Slider
    Accessible.name: accessibleName
    Accessible.onIncreaseAction: moved(Math.min(1, value + 0.1))
    Accessible.onDecreaseAction: moved(Math.max(0, value - 0.1))
    implicitWidth: 160; implicitHeight: 24
    property real shown: ma.pressed ? drag : value
    property real drag: 0
    Rectangle {
        id: track
        anchors.verticalCenter: parent.verticalCenter
        width: parent.width; height: 6; radius: 3
        color: Qt.rgba(1, 1, 1, 0.16)
        Rectangle { width: parent.width * s.shown; height: parent.height; radius: 3; color: "white" }
    }
    Rectangle {
        width: 22; height: 22; radius: 11
        anchors.verticalCenter: parent.verticalCenter
        x: (s.width - width) * s.shown
        color: "white"
        border.color: Qt.rgba(0, 0, 0, 0.12)
    }
    MouseArea {
        id: ma
        anchors.fill: parent
        cursorShape: Qt.PointingHandCursor
        function at(mx) { return Math.max(0, Math.min(1, (mx - 11) / (s.width - 22))) }
        onPressed: (m) => s.drag = at(m.x)
        onPositionChanged: (m) => s.drag = at(m.x)
        onReleased: s.moved(s.drag)
    }
}
