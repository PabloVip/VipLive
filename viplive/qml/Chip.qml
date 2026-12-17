import QtQuick

Rectangle {
    id: c
    property alias text: t.text
    property string tip: ""
    property bool clickable: false
    property bool highlight: false        // valor cambiado (p. ej. otro tempo)
    signal clicked()
    Accessible.role: clickable ? Accessible.Button : Accessible.StaticText
    Accessible.name: text
    Accessible.description: tip
    Accessible.onPressAction: if (clickable) clicked()
    height: 26
    width: t.implicitWidth + 20
    radius: 13
    color: c.highlight ? Qt.rgba(0.55, 0.36, 0.96, ma.containsMouse && c.clickable ? 0.55 : 0.40)
                       : Qt.rgba(1, 1, 1, ma.containsMouse && c.clickable ? 0.20 : 0.12)
    border.color: c.highlight ? Qt.rgba(0.77, 0.71, 0.99, 0.5) : Qt.rgba(1, 1, 1, 0.16)
    Behavior on color { ColorAnimation { duration: 140 } }
    Text { id: t; anchors.centerIn: parent; color: "white"; font.pixelSize: 12; font.weight: Font.DemiBold }
    MouseArea {
        id: ma; anchors.fill: parent
        hoverEnabled: c.tip !== "" || c.clickable
        acceptedButtons: c.clickable ? Qt.LeftButton : Qt.NoButton
        cursorShape: c.clickable ? Qt.PointingHandCursor : Qt.ArrowCursor
        onClicked: c.clicked()
    }
    ToolTipLite { text: c.tip; show: ma.containsMouse && c.tip !== "" }
}
