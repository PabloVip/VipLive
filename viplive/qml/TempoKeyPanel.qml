// Tempo y tono de la versión: el BPM al que suena y su tonalidad (en el panel que se
// abre desde los chips de la cabecera y en Ajustes).
import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: tk
    readonly property var d: vl.tempoKey
    readonly property bool has: d.bpmText !== undefined
    spacing: 10

    SettingRow {
        label: "Tempo"
        hint: tk.d.tempoChanged ? "Original: " + tk.d.origBpmText + " BPM · " + tk.d.pctText
                                : "Sin cambiar de tono, como el Master Tempo"
        Row {
            spacing: 6
            GlassButton {
                icon: "chevL"; size: 28; iconSize: 14
                enabled: !!tk.d.canDown
                tip: "1 BPM menos"
                onClicked: vl.nudgeTempo(-1)
            }
            Text {
                width: 74
                horizontalAlignment: Text.AlignHCenter
                anchors.verticalCenter: parent.verticalCenter
                text: (tk.d.bpmText || "") + " BPM"
                color: tk.d.tempoChanged ? "#c4b5fd" : "white"
                font.pixelSize: 13; font.weight: Font.DemiBold
                font.features: { "tnum": 1 }
            }
            GlassButton {
                icon: "chevR"; size: 28; iconSize: 14
                enabled: !!tk.d.canUp
                tip: "1 BPM más"
                onClicked: vl.nudgeTempo(1)
            }
        }
    }
    Flow {
        Layout.fillWidth: true
        spacing: 6
        GlassButton {
            text: "Original"; size: 28; fontSize: 12
            accent: !tk.d.tempoChanged
            onClicked: vl.setTempo(0)
        }
        Repeater {
            model: tk.d.quick || []
            GlassButton {
                required property var modelData
                text: modelData; size: 28; fontSize: 12
                accent: !!tk.d.tempoChanged && Math.abs(tk.d.bpm - modelData) < 0.01
                onClicked: vl.setTempo(modelData)
            }
        }
    }
    Text {
        visible: !!tk.d.tempoWarn
        Layout.fillWidth: true
        text: "Más de un 8 %: puede sonar artificial"
        color: "#ffd08a"; font.pixelSize: 11; wrapMode: Text.WordWrap
    }

    SettingRow {
        label: "Tono"
        hint: tk.d.keyChanged ? "Original: " + tk.d.origKey : "En semitonos, sin cambiar el tempo"
        Row {
            spacing: 6
            GlassButton {
                icon: "chevL"; size: 28; iconSize: 14
                enabled: (tk.d.semitones || 0) > -6
                tip: "Medio tono más grave"
                onClicked: vl.setSemitones((tk.d.semitones || 0) - 1)
            }
            Text {
                width: 74
                horizontalAlignment: Text.AlignHCenter
                anchors.verticalCenter: parent.verticalCenter
                text: tk.d.semitones ? tk.d.semiText + " st" : "0"
                color: tk.d.keyChanged ? "#c4b5fd" : "white"
                font.pixelSize: 13; font.weight: Font.DemiBold
                font.features: { "tnum": 1 }
            }
            GlassButton {
                icon: "chevR"; size: 28; iconSize: 14
                enabled: (tk.d.semitones || 0) < 6
                tip: "Medio tono más agudo"
                onClicked: vl.setSemitones((tk.d.semitones || 0) + 1)
            }
        }
    }
    SettingRow {
        visible: (tk.d.keys || []).length > 0
        label: "Tonalidad"
        hint: "Elige una de la rueda de Camelot"
        Picker {
            options: (tk.d.keys || []).map(k => ({ key: k.camelot, label: k.label + "   " + k.shift }))
            current: (tk.d.key || "").split(" · ")[0]
            onPicked: (k) => vl.setTargetKey(k)
        }
    }
    Text {
        visible: !!tk.d.keyWarn
        Layout.fillWidth: true
        text: "Tanto cambio de tono puede sonar artificial en la voz"
        color: "#ffd08a"; font.pixelSize: 11; wrapMode: Text.WordWrap
    }
}
