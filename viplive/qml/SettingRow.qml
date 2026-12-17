import QtQuick
import QtQuick.Layouts

// Una fila de Ajustes: el nombre (y una ayuda debajo) a la izquierda y el control a la
// derecha. Si el control es ancho (un selector de tres opciones…) y el nombre se
// quedaría en tres o cuatro renglones, el control baja debajo del nombre.
GridLayout {
    id: r
    property string label
    property string hint: ""
    default property alias control: holder.data
    // lo que le queda al nombre al lado del control (los anchos naturales no dependen
    // del de la fila: sin bucles)
    readonly property real room: width - holder.childrenRect.width - columnSpacing
    readonly property bool stacked: width > 0 && room < 150
                                    && (lbl.implicitWidth > room || hintTxt.implicitWidth > 2 * room)
    Layout.fillWidth: true
    columns: stacked ? 1 : 2
    columnSpacing: 12
    rowSpacing: 8
    Column {
        Layout.fillWidth: true
        spacing: 2
        Text { id: lbl; width: parent.width; text: r.label; color: "white"; font.pixelSize: 13; wrapMode: Text.WordWrap }
        Text {
            id: hintTxt
            width: parent.width
            visible: r.hint !== ""
            text: r.hint; color: Qt.rgba(1, 1, 1, 0.6); font.pixelSize: 11; wrapMode: Text.WordWrap
        }
    }
    Item {
        id: holder
        Layout.preferredWidth: childrenRect.width
        Layout.preferredHeight: Math.max(30, childrenRect.height)
        Layout.alignment: r.stacked ? Qt.AlignRight : Qt.AlignVCenter
    }
    // el control se llama como la fila (VoiceOver)
    Component.onCompleted: {
        for (var i = 0; i < holder.children.length; i++) {
            var c = holder.children[i]
            if (c.accessibleName === "")
                c.accessibleName = Qt.binding(() => r.label)
        }
    }
}
