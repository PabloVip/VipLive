import QtQuick

Rectangle {
    property alias text: t.text
    height: 26
    width: t.implicitWidth + 20
    radius: 13
    color: Qt.rgba(1, 1, 1, 0.12)
    border.color: Qt.rgba(1, 1, 1, 0.16)
    Text { id: t; anchors.centerIn: parent; color: "white"; font.pixelSize: 12; font.weight: Font.DemiBold }
}
