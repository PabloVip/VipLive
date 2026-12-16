import QtQuick
import QtQuick.Layouts

RowLayout {
    id: r
    property string label
    property string hint: ""
    default property alias control: holder.data
    Layout.fillWidth: true
    spacing: 12
    Column {
        Layout.fillWidth: true
        spacing: 2
        Text { width: parent.width; text: r.label; color: "white"; font.pixelSize: 13; wrapMode: Text.WordWrap }
        Text {
            width: parent.width
            visible: r.hint !== ""
            text: r.hint; color: Qt.rgba(1, 1, 1, 0.5); font.pixelSize: 11; wrapMode: Text.WordWrap
        }
    }
    Item {
        id: holder
        Layout.preferredWidth: childrenRect.width
        Layout.preferredHeight: Math.max(30, childrenRect.height)
    }
}
