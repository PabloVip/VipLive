// Menú de cristal oscuro (clic derecho o botón): una lista de acciones, con un título
// opcional arriba. Si no cabe, se desplaza.
import QtQuick
import QtQuick.Controls.Basic

Popup {
    id: m
    property var actions: []          // [{key, label, danger?}]
    property string title: ""
    property real maxHeight: 380
    signal chosen(string key)
    function showAt(item, px, py) { parent = item; x = px; y = py; open() }
    width: 230
    padding: 6
    background: Rectangle {
        radius: 14
        color: Qt.rgba(0.11, 0.10, 0.15, 0.96)
        border.color: Qt.rgba(1, 1, 1, 0.16)
    }
    contentItem: Flickable {
        implicitHeight: Math.min(col.implicitHeight, m.maxHeight)
        contentHeight: col.implicitHeight
        clip: col.implicitHeight > m.maxHeight
        interactive: col.implicitHeight > m.maxHeight
        boundsBehavior: Flickable.StopAtBounds
        Column {
            id: col
            width: m.width - 12
            spacing: 2
            Text {
                visible: m.title !== ""
                width: parent.width
                leftPadding: 12; rightPadding: 12; topPadding: 6; bottomPadding: 4
                text: m.title; color: Qt.rgba(1, 1, 1, 0.62)
                font.pixelSize: 11; font.weight: Font.DemiBold
                elide: Text.ElideRight
            }
            Repeater {
                model: m.actions
                Rectangle {
                    required property var modelData
                    width: col.width; height: 32; radius: 9
                    color: hov.containsMouse ? Qt.rgba(1, 1, 1, 0.12) : "transparent"
                    Text {
                        anchors.left: parent.left; anchors.leftMargin: 12
                        anchors.right: parent.right; anchors.rightMargin: 12
                        anchors.verticalCenter: parent.verticalCenter
                        text: modelData.label; font.pixelSize: 13
                        elide: Text.ElideRight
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
}
