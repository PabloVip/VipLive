// Editar rejilla: las líneas de la rejilla encima de la onda del original (los «1» más
// marcados, con su número de compás arriba). Como en rekordbox:
// - arrastrar una línea mueve toda la rejilla (sin imán, al milisegundo);
// - ⌥ + arrastrar estira el tempo: el ancla (el último pulso colocado) no se mueve y la
//   línea cogida va donde la sueltas;
// - doble clic en una línea: ese pulso pasa a ser el «1»; un clic: escuchar desde ahí.
// Fuera de las líneas, la onda funciona como siempre (pulsar escucha, arrastrar o
// deslizar mueve la vista, pellizcar o rueda vertical acerca). Las mismas cuentas que
// viplive/gridedit.py, solo para verlo mientras se arrastra; al soltar lo hace vl.
import QtQuick

Item {
    id: ge
    property var wv                          // la WaveView (xOf, tAt, viewStart, viewLen)
    property var info: ({})                  // vl.gridInfo
    signal shift(real dt, real grabbed)
    signal stretch(real fromT, real toT)
    signal downbeat(real t)
    signal seek(real t)

    readonly property var beats: info.beats || []
    readonly property var nums: info.nums || []
    readonly property real anchor: info.anchor !== undefined ? info.anchor : 0
    readonly property real beatLen: info.bpm ? 60 / info.bpm : 0.5
    readonly property real beatPx: wv ? beatLen / Math.max(wv.viewLen, 1e-6) * width : 0
    readonly property bool showBeats: beatPx >= 10
    readonly property bool showBars: beatPx * 4 >= 28    // (como la rejilla de la onda)
    // los pulsos que se ven, con una vista de margen por cada lado (lo que se arrastra
    // no desaparece a medio camino)
    readonly property int i0: lowerBound(wv ? wv.viewStart - wv.viewLen : 0)
    readonly property int i1: lowerBound(wv ? wv.viewStart + 2 * wv.viewLen : 0)
    readonly property int count: showBars && i1 - i0 <= 900 ? Math.max(0, i1 - i0) : 0
    readonly property int anchorIdx: nearest(anchor)

    // vista previa mientras se arrastra: 0 nada, 1 mover, 2 estirar
    property int mode: 0
    property real dt: 0
    property real fromT: 0
    property real toT: 0
    property real dragX: 0
    readonly property real ratio: mode === 2 && Math.abs(fromT - anchor) > 1e-6 ? (toT - anchor) / (fromT - anchor) : 1
    function shown(t) { return mode === 1 ? t + dt : mode === 2 ? anchor + (t - anchor) * ratio : t }
    onInfoChanged: mode = 0                   // ya está la rejilla nueva

    function lowerBound(t) {
        var a = 0, b = beats.length
        while (a < b) { var m = (a + b) >> 1; if (beats[m] < t) a = m + 1; else b = m }
        return a
    }
    function nearest(t) {
        if (!beats.length) return -1
        var i = Math.min(lowerBound(t), beats.length - 1)
        return i > 0 && Math.abs(beats[i - 1] - t) <= Math.abs(beats[i] - t) ? i - 1 : i
    }
    function fmtBpm(v) { return v.toFixed(2).replace(".", ",") }
    // lo que dice la etiqueta mientras se arrastra
    readonly property string dragText: {
        if (mode === 1) {
            var ms = dt * 1000
            return (ms >= 0 ? "+" : "−") + Math.abs(ms).toFixed(Math.abs(ms) < 100 ? 1 : 0).replace(".", ",") + " ms"
        }
        if (mode === 2 && Math.abs(ratio) > 1e-6) return fmtBpm(info.bpm / ratio) + " BPM"
        return ""
    }

    Repeater {
        model: ge.count
        Item {
            id: ln
            required property int index
            readonly property int bi: ge.i0 + index
            readonly property real bt: ge.beats[bi] !== undefined ? ge.beats[bi] : 0
            readonly property int num: ge.nums[bi] || 0
            readonly property bool isBar: num > 0
            readonly property bool isAnchor: bi === ge.anchorIdx
            readonly property real lx: ge.wv.xOf(ge.shown(bt))
            visible: (isBar || ge.showBeats) && lx > -12 && lx < ge.width + 12
            x: lx
            height: ge.height
            // la línea (el «1», más gruesa; el ancla, dorada)
            Rectangle {
                x: -width / 2
                width: ln.isBar ? 2 : 1
                height: parent.height
                color: ln.isAnchor ? "#ffd166" : ln.isBar ? Qt.rgba(1, 0.35, 0.35, 0.95) : Qt.rgba(1, 1, 1, 0.55)
                opacity: lma.containsMouse || lma.pressed ? 1 : 0.85
            }
            // número de compás (arriba, fuera de la onda) y marca del ancla
            Text {
                visible: ln.isBar && (ge.beatPx * 4 >= 26 || ln.num % 4 === 1)
                x: 3; y: -17
                text: ln.num
                color: ln.isAnchor ? "#ffd166" : Qt.rgba(1, 1, 1, 0.8)
                font.pixelSize: 10; font.weight: Font.DemiBold; font.features: { "tnum": 1 }
            }
            Rectangle {
                visible: ln.isAnchor
                x: -4; y: -5; width: 8; height: 8; radius: 2; rotation: 45
                color: "#ffd166"
            }
            // agarre
            MouseArea {
                id: lma
                x: -6; width: 12; height: parent.height
                hoverEnabled: true
                cursorShape: Qt.SizeHorCursor
                property real pressX: 0
                property real grabDx: 0
                property bool moved: false
                property bool alt: false
                onPressed: (m) => {
                    pressX = mapToItem(ge, m.x, m.y).x
                    grabDx = pressX - ln.lx
                    moved = false
                    alt = (m.modifiers & Qt.AltModifier) !== 0
                }
                onPositionChanged: (m) => {
                    if (!pressed) return
                    var px = mapToItem(ge, m.x, m.y).x
                    if (!moved && Math.abs(px - pressX) < 3) return
                    moved = true
                    var t = ge.wv.tAt(Math.max(-ge.width, Math.min(px - grabDx, 2 * ge.width)))
                    ge.dragX = px
                    if (alt && ln.bi !== ge.anchorIdx) { ge.fromT = ln.bt; ge.toT = t; ge.mode = 2 }
                    else { ge.dt = t - ln.bt; ge.mode = 1 }
                }
                onReleased: {
                    if (!moved) { ge.seek(ln.bt); return }
                    // (antes de avisar: con la rejilla nueva esta línea puede desaparecer)
                    var m = ge.mode, d = ge.dt, f = ge.fromT, to = ge.toT, b = ln.bt, g = ge
                    g.mode = 0
                    if (m === 1 && Math.abs(d) > 1e-6) g.shift(d, b)
                    else if (m === 2) g.stretch(f, to)
                }
                onCanceled: ge.mode = 0
                onDoubleClicked: { var g = ge, b = ln.bt; g.downbeat(b) }
            }
        }
    }

    // la etiqueta del arrastre: cuánto se mueve o a qué tempo queda
    Rectangle {
        visible: ge.mode !== 0 && ge.dragText !== ""
        x: Math.max(0, Math.min(ge.dragX + 10, ge.width - width))
        y: 6
        width: dragTxt.implicitWidth + 14; height: 20; radius: 7
        color: Qt.rgba(0.08, 0.08, 0.12, 0.92)
        border.color: Qt.rgba(1, 1, 1, 0.28)
        Text {
            id: dragTxt; anchors.centerIn: parent
            text: ge.dragText
            color: "white"; font.pixelSize: 11; font.weight: Font.DemiBold; font.features: { "tnum": 1 }
        }
    }

    // muy lejos: no caben las líneas
    Rectangle {
        visible: !ge.showBars || (ge.count === 0 && ge.beats.length > 0)
        anchors.horizontalCenter: parent.horizontalCenter
        y: 8
        width: farTxt.implicitWidth + 20; height: 24; radius: 12
        color: Qt.rgba(0.08, 0.08, 0.12, 0.8)
        border.color: Qt.rgba(1, 1, 1, 0.2)
        Text {
            id: farTxt; anchors.centerIn: parent
            text: "Acércate para ver y mover la rejilla (+ o pellizca)"
            color: "white"; font.pixelSize: 11; font.weight: Font.DemiBold
        }
    }
}
