// Editar rejilla: la barra de debajo de la onda (BPM, ×2 ÷2, Tap, el «1» aquí, mover
// 1 ms, clic de metrónomo, qué rejilla y Listo). Si no cabe en una fila, baja a dos.
import QtQuick

Item {
    id: bar
    readonly property var gi: vl.gridInfo
    readonly property var rh: vl.rhythm
    implicitHeight: flow.implicitHeight
    // en la barra, «VipLive» es la automática
    readonly property var opts: (rh.options || []).map(o => ({ key: o.key, label: o.key === "auto" ? "Automática" : o.label }))

    Flow {
        id: flow
        width: parent.width
        spacing: 8

        // título
        Item {
            width: titleRow.implicitWidth + 4; height: 30
            Row {
                id: titleRow
                anchors.verticalCenter: parent.verticalCenter
                spacing: 6
                Icon { name: "wave"; size: 15; color: "#ff6b6b"; anchors.verticalCenter: parent.verticalCenter }
                Text { text: "Rejilla"; color: "white"; font.pixelSize: 13; font.weight: Font.Bold; anchors.verticalCenter: parent.verticalCenter }
            }
        }

        // BPM: escrito (2 decimales) y a pasos
        Row {
            spacing: 4
            GlassButton { text: "−1"; size: 30; fontSize: 12; tip: "1 BPM menos"; onClicked: vl.gridStepBpm(-1) }
            GlassButton { text: "−0,01"; size: 30; fontSize: 12; tip: "0,01 BPM menos"; onClicked: vl.gridStepBpm(-0.01) }
            Rectangle {
                width: 84; height: 30; radius: 15
                color: Qt.rgba(0, 0, 0, 0.22); border.color: bpmIn.activeFocus ? Qt.rgba(1, 1, 1, 0.5) : Qt.rgba(1, 1, 1, 0.16)
                TextInput {
                    id: bpmIn
                    objectName: "gridBpm"
                    anchors.fill: parent; anchors.leftMargin: 8; anchors.rightMargin: 8
                    verticalAlignment: Text.AlignVCenter; horizontalAlignment: Text.AlignHCenter
                    text: bar.gi.bpm !== undefined ? bar.gi.bpm.toFixed(2).replace(".", ",") : ""
                    color: "white"; font.pixelSize: 13; font.weight: Font.DemiBold; font.features: { "tnum": 1 }
                    selectByMouse: true
                    validator: RegularExpressionValidator { regularExpression: /[0-9]{0,3}([.,][0-9]{0,2})?/ }
                    onEditingFinished: {
                        var v = parseFloat(text.replace(",", "."))
                        if (v >= 40 && v <= 250) vl.gridSetBpm(v)
                        else text = Qt.binding(() => bar.gi.bpm !== undefined ? bar.gi.bpm.toFixed(2).replace(".", ",") : "")
                        focus = false
                    }
                    Keys.onEscapePressed: focus = false
                }
                Text {
                    anchors.right: parent.right; anchors.rightMargin: 7; anchors.verticalCenter: parent.verticalCenter
                    visible: !bpmIn.activeFocus && parent.width - bpmIn.contentWidth > 50
                    text: "BPM"; color: Qt.rgba(1, 1, 1, 0.4); font.pixelSize: 8; font.weight: Font.Bold
                }
            }
            GlassButton { text: "+0,01"; size: 30; fontSize: 12; tip: "0,01 BPM más"; onClicked: vl.gridStepBpm(0.01) }
            GlassButton { text: "+1"; size: 30; fontSize: 12; tip: "1 BPM más"; onClicked: vl.gridStepBpm(1) }
        }
        Row {
            spacing: 4
            GlassButton { text: "÷2"; size: 30; fontSize: 12; tip: "La mitad de pulsos (mismo «1»)"; onClicked: vl.gridScale(0.5) }
            GlassButton { text: "×2"; size: 30; fontSize: 12; tip: "El doble de pulsos (mismo «1»)"; onClicked: vl.gridScale(2.0) }
            GlassButton { text: "Tap"; size: 30; fontSize: 12; tip: "Púlsalo al ritmo: el tempo de tus golpes (T)"; onClicked: vl.gridTap() }
        }
        Row {
            spacing: 4
            GlassButton { icon: "target"; text: "Poner el 1 aquí"; size: 30; fontSize: 12; iconSize: 14
                          tip: "El pulso más cercano a lo que suena pasa a ser el «1» (o doble clic en una línea)"
                          onClicked: vl.gridDownbeatHere() }
            GlassButton { icon: "chevL"; size: 30; iconSize: 15; tip: "Rejilla 1 ms antes (←) · ⇧: 10 ms"; accessibleName: "Rejilla 1 ms antes"; onClicked: vl.gridNudgeMs(-1) }
            GlassButton { icon: "chevR"; size: 30; iconSize: 15; tip: "Rejilla 1 ms después (→) · ⇧: 10 ms"; accessibleName: "Rejilla 1 ms después"; onClicked: vl.gridNudgeMs(1) }
        }
        // clic de metrónomo
        Rectangle {
            width: clickRow.implicitWidth + 20; height: 30; radius: 15
            color: vl.gridClick ? Qt.rgba(1, 0.42, 0.42, clickMa.containsMouse ? 0.42 : 0.32) : Qt.rgba(1, 1, 1, clickMa.containsMouse ? 0.20 : 0.11)
            border.color: Qt.rgba(1, 1, 1, 0.2)
            Accessible.role: Accessible.CheckBox
            Accessible.name: "Clic de metrónomo"
            Accessible.checked: vl.gridClick
            Row {
                id: clickRow
                anchors.centerIn: parent
                spacing: 6
                Rectangle { width: 8; height: 8; radius: 4; anchors.verticalCenter: parent.verticalCenter
                            color: vl.gridClick ? "#ff6b6b" : Qt.rgba(1, 1, 1, 0.35) }
                Text { text: "Clic"; color: "white"; font.pixelSize: 12; font.weight: Font.DemiBold; anchors.verticalCenter: parent.verticalCenter }
            }
            MouseArea { id: clickMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: vl.setGridClick(!vl.gridClick) }
            ToolTipLite { text: "Un clic en cada pulso encima de la canción, para oír si va con la rejilla"; show: clickMa.containsMouse }
        }
        Segmented {
            visible: bar.opts.length > 1
            model: bar.opts.map(o => o.label)
            itemHeight: 30; fontSize: 12
            accessibleName: "Qué rejilla"
            currentIndex: Math.max(0, bar.opts.findIndex(o => o.key === bar.rh.source))
            onActivated: (i) => { if (bar.opts[i].key !== "manual") vl.setGridSource(bar.opts[i].key) }
        }
        GlassButton {
            visible: !!bar.gi.var
            text: "Tempo fijo"; size: 30; fontSize: 12
            tip: "Sigue el tempo real de la canción: pásala a un tempo fijo (la media de sus pulsos)"
            onClicked: vl.gridFixed()
        }
        GlassButton {
            objectName: "gridDone"
            primary: true
            icon: "check"; text: "Listo"; size: 30; fontSize: 12; iconSize: 14
            tip: "Acabar y montar la versión con esta rejilla (Esc o R)"
            onClicked: vl.setGridEdit(false)
        }
    }
}
