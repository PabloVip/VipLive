import QtQuick

Item {
    id: t
    property bool checked: false
    property string accessibleName: ""
    signal toggled(bool on)
    Accessible.role: Accessible.CheckBox
    Accessible.name: accessibleName
    Accessible.checkable: true
    Accessible.checked: checked
    Accessible.onToggleAction: toggled(!checked)
    Accessible.onPressAction: toggled(!checked)
    implicitWidth: 44; implicitHeight: 26
    Rectangle {
        anchors.fill: parent
        radius: height / 2
        color: t.checked ? "#8b5cf6" : Qt.rgba(1, 1, 1, 0.16)
        border.color: Qt.rgba(1, 1, 1, t.checked ? 0.25 : 0.15)
        Behavior on color { ColorAnimation { duration: 180 } }
    }
    Rectangle {
        width: 22; height: 22; radius: 11
        y: 2
        x: t.checked ? t.width - width - 2 : 2
        color: "white"
        Behavior on x { NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }
    }
    MouseArea {
        anchors.fill: parent
        cursorShape: Qt.PointingHandCursor
        // no se cambia `checked` aquí: eso rompería el enlace con el ajuste y el interruptor
        // dejaría de seguirlo (al cambiar de canción, con ⌘Z…); lo pone el controlador
        onClicked: t.toggled(!t.checked)
    }
}
