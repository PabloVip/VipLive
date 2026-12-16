// Onda de la versión live con sus partes, cues y cursor. Lo ya escuchado va más brillante.
import QtQuick
import QtQuick.Effects
import VipLive

Item {
    id: w
    property var sections: []
    property var cues: []
    property real duration: 1
    property real position: 0
    property int version: 0
    signal seek(real t)

    function xOf(t) { return duration > 0 ? t / duration * width : 0 }
    function fmt(t) { t = Math.max(0, t); var s = Math.floor(t % 60); return Math.floor(t / 60) + ":" + (s < 10 ? "0" : "") + s }

    // partes (cinta de arriba + tinte suave detrás de la onda)
    Repeater {
        model: w.sections
        Item {
            required property var modelData
            x: w.xOf(modelData.start)
            width: w.xOf(modelData.length)
            height: w.height
            Rectangle {
                anchors.fill: parent
                anchors.topMargin: 34
                color: modelData.color
                opacity: 0.06
            }
            Rectangle {
                id: tag
                x: 1; width: parent.width - 2; height: 26; radius: 9
                color: Qt.rgba(1, 1, 1, tagMa.containsMouse ? 0.16 : 0.08)
                border.color: Qt.rgba(1, 1, 1, 0.10)
                // estrecho: sin la barrita de color, para que quepa al menos el nombre corto
                readonly property bool narrow: t3.advanceWidth > width - 24
                Rectangle { visible: !tag.narrow; width: 3; height: 14; radius: 1.5; x: 8; anchors.verticalCenter: parent.verticalCenter; color: modelData.color }
                // el texto más largo que quepa: nombre y compases, nombre, nombre corto
                TextMetrics { id: t0; font.pixelSize: 11; font.weight: Font.DemiBold; text: modelData.label + "  ·  " + modelData.bars + " comp." }
                TextMetrics { id: t1; font.pixelSize: 11; font.weight: Font.DemiBold; text: modelData.label }
                TextMetrics { id: t2; font.pixelSize: 11; font.weight: Font.DemiBold; text: modelData.short + "  ·  " + modelData.bars }
                TextMetrics { id: t3; font.pixelSize: 11; font.weight: Font.DemiBold; text: modelData.short }
                Text {
                    readonly property real room: tag.narrow ? tag.width - 8 : tag.width - 24
                    x: tag.narrow ? 4 : 17; anchors.verticalCenter: parent.verticalCenter
                    width: tag.narrow ? parent.width - 8 : parent.width - 22
                    horizontalAlignment: tag.narrow ? Text.AlignHCenter : Text.AlignLeft
                    text: [t0, t1, t2, t3].find(m => m.advanceWidth <= room)?.text ?? ""
                    elide: Text.ElideRight
                    color: "white"; font.pixelSize: 11; font.weight: Font.DemiBold
                }
                ToolTipLite {
                    text: modelData.label + " · " + modelData.bars + " compases · " + w.fmt(modelData.length)
                    show: tagMa.containsMouse
                }
                MouseArea { id: tagMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: w.seek(modelData.start) }
            }
            Rectangle { x: 0; y: 34; width: 1; height: parent.height - 34; color: Qt.rgba(1, 1, 1, 0.16) }
        }
    }

    Item {
        id: area
        anchors.fill: parent
        anchors.topMargin: 40
        anchors.bottomMargin: 14

        WaveImage { id: dim; anchors.fill: parent; version: w.version; opacity: 0.42 }
        Item {
            clip: true
            width: Math.min(area.width, w.xOf(w.position))
            height: area.height
            WaveImage { width: area.width; height: area.height; version: w.version }
        }

        // cues
        Repeater {
            model: w.cues
            Rectangle {
                required property var modelData
                x: w.xOf(modelData.t) - 4
                y: area.height + 4
                width: 8; height: 8; radius: 2; rotation: 45
                color: modelData.color
            }
        }

        // cursor al pasar el ratón
        Rectangle {
            visible: hover.containsMouse
            x: hover.mouseX; width: 1; height: area.height
            color: Qt.rgba(1, 1, 1, 0.45)
            Rectangle {
                y: -22; x: -width / 2
                width: hl.implicitWidth + 12; height: 18; radius: 6
                color: Qt.rgba(0, 0, 0, 0.55)
                Text { id: hl; anchors.centerIn: parent; text: w.fmt(hover.mouseX / area.width * w.duration); color: "white"; font.pixelSize: 10; font.features: { "tnum": 1 } }
            }
        }

        // cabeza de reproducción
        Item {
            x: w.xOf(w.position)
            height: area.height
            Rectangle { x: -4; width: 8; height: parent.height; radius: 4; color: Qt.rgba(1, 1, 1, 0.16) }
            Rectangle { x: -1; width: 2; height: parent.height; radius: 1; color: "white" }
            Rectangle { x: -5; y: -5; width: 10; height: 10; radius: 5; color: "white" }
        }

        MouseArea {
            id: hover
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: (m) => w.seek(m.x / width * w.duration)
        }
    }
}
