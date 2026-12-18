// Cápsula con el valor elegido; al pulsar abre un menú de cristal oscuro.
import QtQuick
import QtQuick.Controls.Basic

Item {
    id: p
    property var options: []          // [{key, label}]
    property string current: ""
    property string accessibleName: ""
    signal picked(string key)
    Accessible.role: Accessible.ComboBox
    Accessible.name: accessibleName
    Accessible.description: labelFor(current)
    Accessible.onPressAction: menu.open()
    implicitHeight: 30
    implicitWidth: Math.min(220, lbl.implicitWidth + 44)

    function labelFor(k) {
        for (var i = 0; i < options.length; i++) if (options[i].key === k) return options[i].label
        return k
    }

    Rectangle {
        anchors.fill: parent; radius: height / 2
        color: Qt.rgba(1, 1, 1, ma.containsMouse ? 0.19 : 0.11)
        border.color: Qt.rgba(1, 1, 1, 0.18)
    }
    Text {
        id: lbl
        anchors.left: parent.left; anchors.leftMargin: 14
        anchors.right: chev.left; anchors.rightMargin: 4
        anchors.verticalCenter: parent.verticalCenter
        text: p.labelFor(p.current)
        elide: Text.ElideRight
        color: "white"; font.pixelSize: 12; font.weight: Font.DemiBold
    }
    Icon { id: chev; name: "chevD"; size: 13; anchors.right: parent.right; anchors.rightMargin: 12; anchors.verticalCenter: parent.verticalCenter }
    MouseArea { id: ma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: menu.open() }

    Popup {
        id: menu
        y: p.height + 6
        x: p.width - width
        width: 240
        padding: 6
        background: Rectangle {
            radius: 14
            color: Qt.rgba(0.11, 0.10, 0.15, 0.96)
            border.color: Qt.rgba(1, 1, 1, 0.16)
        }
        contentItem: Column {
            spacing: 2
            Repeater {
                model: p.options
                Rectangle {
                    required property var modelData
                    width: 228; height: 32; radius: 9
                    color: hov.containsMouse ? Qt.rgba(1, 1, 1, 0.12) : "transparent"
                    Icon {
                        name: "check"; size: 14
                        visible: modelData.key === p.current
                        anchors.left: parent.left; anchors.leftMargin: 10
                        anchors.verticalCenter: parent.verticalCenter
                    }
                    Text {
                        anchors.left: parent.left; anchors.leftMargin: 32
                        anchors.verticalCenter: parent.verticalCenter
                        text: modelData.label; color: "white"; font.pixelSize: 13
                    }
                    MouseArea {
                        id: hov
                        anchors.fill: parent; hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: { menu.close(); p.picked(modelData.key) }
                    }
                }
            }
        }
    }
}
