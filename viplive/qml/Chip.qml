import QtQuick

Rectangle {
    id: c
    property alias text: t.text
    property string tip: ""
    height: 26
    width: t.implicitWidth + 20
    radius: 13
    color: Qt.rgba(1, 1, 1, 0.12)
    border.color: Qt.rgba(1, 1, 1, 0.16)
    Text { id: t; anchors.centerIn: parent; color: "white"; font.pixelSize: 12; font.weight: Font.DemiBold }
    MouseArea { id: ma; anchors.fill: parent; hoverEnabled: c.tip !== ""; acceptedButtons: Qt.NoButton }
    ToolTipLite { text: c.tip; show: ma.containsMouse && c.tip !== "" }
}
