import QtQuick

Rectangle {
    id: t
    property string text
    property bool show: false
    visible: opacity > 0
    opacity: show ? 1 : 0
    Behavior on opacity { NumberAnimation { duration: 150 } }
    z: 100
    anchors.top: parent.bottom
    anchors.topMargin: 6
    anchors.horizontalCenter: parent.horizontalCenter
    width: label.implicitWidth + 16
    height: 24
    radius: 8
    color: Qt.rgba(0.1, 0.1, 0.14, 0.92)
    border.color: Qt.rgba(1, 1, 1, 0.15)
    Text { id: label; anchors.centerIn: parent; text: t.text; color: "white"; font.pixelSize: 11 }
}
