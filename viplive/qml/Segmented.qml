// Control segmentado de cápsula con una «pastilla» que se desliza.
import QtQuick

Item {
    id: s
    property var model: []
    property int currentIndex: 0
    property real itemHeight: 30
    property real fontSize: 12
    property bool equal: false
    property string accessibleName: ""
    signal activated(int index)
    Accessible.role: Accessible.Grouping
    Accessible.name: accessibleName

    implicitHeight: itemHeight
    implicitWidth: row.implicitWidth + 6

    Rectangle {
        anchors.fill: parent
        radius: height / 2
        color: Qt.rgba(0, 0, 0, 0.18)
        border.color: Qt.rgba(1, 1, 1, 0.12)
    }
    Rectangle {
        id: knob
        property Item target: rep.count > s.currentIndex && s.currentIndex >= 0 ? rep.itemAt(s.currentIndex) : null
        visible: target !== null
        x: target ? row.x + target.x : 0
        width: target ? target.width : 0
        y: 3; height: parent.height - 6
        radius: height / 2
        color: Qt.rgba(1, 1, 1, 0.24)
        border.color: Qt.rgba(1, 1, 1, 0.30)
        Behavior on x { NumberAnimation { duration: 260; easing.type: Easing.OutCubic } }
        Behavior on width { NumberAnimation { duration: 260; easing.type: Easing.OutCubic } }
    }
    Row {
        id: row
        x: 3
        anchors.verticalCenter: parent.verticalCenter
        Repeater {
            id: rep
            model: s.model
            Item {
                required property int index
                required property var modelData
                height: s.itemHeight - 6
                Accessible.role: Accessible.RadioButton
                Accessible.name: String(modelData)
                Accessible.checkable: true
                Accessible.checked: index === s.currentIndex
                Accessible.onPressAction: s.activated(index)
                width: s.equal ? (s.width - 6) / Math.max(1, rep.count) : lbl.implicitWidth + 24
                Text {
                    id: lbl
                    anchors.centerIn: parent
                    text: modelData
                    color: index === s.currentIndex ? "white" : Qt.rgba(1, 1, 1, 0.68)
                    font.pixelSize: s.fontSize
                    font.weight: index === s.currentIndex ? Font.DemiBold : Font.Medium
                }
                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    // sin asignar currentIndex: rompería su enlace y el selector se quedaría
                    // fijo aunque el valor cambie desde fuera (teclas X y O, otra canción…)
                    onClicked: s.activated(index)
                }
            }
        }
    }
}
