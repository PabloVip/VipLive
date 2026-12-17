// Zoom de la onda: alejar, cuánto se ve (pulsar = ver la canción entera) y acercar.
import QtQuick

Item {
    id: z
    property string label: "Todo"
    property bool canIn: true
    property bool canOut: false
    property real itemHeight: 30
    signal zoomIn
    signal zoomOut
    signal fit

    implicitHeight: itemHeight
    implicitWidth: row.implicitWidth + 6

    Rectangle {
        anchors.fill: parent
        radius: height / 2
        color: Qt.rgba(0, 0, 0, 0.18)
        border.color: Qt.rgba(1, 1, 1, 0.12)
    }

    // (un componente en línea no ve los id de fuera: todo le llega por propiedades)
    component Btn: Item {
        id: btn
        property string icon
        property string tip
        property bool active: true
        signal clicked
        width: 24; height: 24
        opacity: active ? 1 : 0.35
        Accessible.role: Accessible.Button
        Accessible.name: btn.tip
        Accessible.onPressAction: if (btn.active) btn.clicked()
        Rectangle {
            anchors.fill: parent; radius: height / 2
            color: Qt.rgba(1, 1, 1, ma.containsMouse && btn.active ? 0.18 : 0)
        }
        Icon { anchors.centerIn: parent; name: btn.icon; size: 14; stroke: 2 }
        MouseArea {
            id: ma; anchors.fill: parent; hoverEnabled: true
            cursorShape: btn.active ? Qt.PointingHandCursor : Qt.ArrowCursor
            onClicked: if (btn.active) btn.clicked()
        }
        ToolTipLite { text: btn.tip; show: ma.containsMouse }
    }

    Row {
        id: row
        x: 3
        anchors.verticalCenter: parent.verticalCenter
        Btn { icon: "minus"; tip: "Alejar (−)"; active: z.canOut; width: z.itemHeight - 6; height: width; onClicked: z.zoomOut() }
        Item {
            width: Math.max(lbl.implicitWidth + 14, 52); height: z.itemHeight - 6
            Rectangle {
                anchors.fill: parent; radius: height / 2
                color: Qt.rgba(1, 1, 1, lma.containsMouse && z.canOut ? 0.14 : 0)
            }
            Text {
                id: lbl
                anchors.centerIn: parent
                text: z.label
                color: z.canOut ? "white" : Qt.rgba(1, 1, 1, 0.68)
                font.pixelSize: 12; font.weight: Font.DemiBold
                font.features: { "tnum": 1 }
            }
            MouseArea {
                id: lma; anchors.fill: parent; hoverEnabled: true
                cursorShape: z.canOut ? Qt.PointingHandCursor : Qt.ArrowCursor
                onClicked: if (z.canOut) z.fit()
            }
            ToolTipLite {
                text: z.canOut ? "Ver la canción entera (0)"
                               : "Pellizca o desliza en vertical sobre la onda para hacer zoom"
                show: lma.containsMouse
            }
        }
        Btn { icon: "plus"; tip: "Acercar (+)"; active: z.canIn; width: z.itemHeight - 6; height: width; onClicked: z.zoomIn() }
    }
}
