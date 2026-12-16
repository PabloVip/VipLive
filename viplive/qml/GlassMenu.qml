// Menú de cristal oscuro (clic derecho o botón): una lista de acciones.
import QtQuick
import QtQuick.Controls.Basic

Popup {
    id: m
    property var actions: []          // [{key, label, danger?}]
    signal chosen(string key)
    function showAt(item, px, py) { parent = item; x = px; y = py; open() }
    width: 230
    padding: 6
    background: Rectangle {
        radius: 14
        color: Qt.rgba(0.11, 0.10, 0.15, 0.96)
        border.color: Qt.rgba(1, 1, 1, 0.16)
    }
    contentItem: Column {
        spacing: 2
        Repeater {
            model: m.actions
            Rectangle {
                required property var modelData
                width: m.width - 12; height: 32; radius: 9
                color: hov.containsMouse ? Qt.rgba(1, 1, 1, 0.12) : "transparent"
                Text {
                    anchors.left: parent.left; anchors.leftMargin: 12
                    anchors.verticalCenter: parent.verticalCenter
                    text: modelData.label; font.pixelSize: 13
                    color: modelData.danger ? "#ff8a8a" : "white"
                }
                MouseArea {
                    id: hov
                    anchors.fill: parent; hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: { m.close(); m.chosen(modelData.key) }
                }
            }
        }
    }
}
