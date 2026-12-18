// La versión como pistas, al estilo de la Playlist de FL Studio: regla de compases,
// una fila por tipo de parte (intro, voz, tema, final) con sus partes como clips (con su
// trozo de onda) y, si se quiere, una fila por stem con dónde suena cada uno.
// Comparte el zoom, la vista y el cursor con la onda (wv): cambiar de vista no mueve nada.
// Los bordes de los clips se arrastran, como al recortar un clip en FL Studio: alargan o
// acortan esa parte (con imán a los compases; con ⇧, de 4 en 4) y se vuelve a montar al
// soltar (PartDrag.js y viplive/partdrag.py).
import QtQuick
import VipLive
import "PartDrag.js" as PD

Item {
    id: lv
    property Item wv                     // la WaveView (vista, zoom y cursor)
    property var lanes: ({})             // vl.lanes
    property bool stems: true
    property int version: 0
    property bool compact: false
    signal seek(real t)
    signal stemsToggled(bool on)

    // ---- bordes de las partes que se arrastran (vl.partEdges)
    property var edges: []
    signal dragPart(string id, int delta)
    property var dragEdge: null              // el borde que se arrastra (o se está montando)
    property var dragHandle: null            // por dónde se ha cogido (fila, lado, parte)
    property int dragD: 0                    // compases que se mueve
    property bool dragPending: false         // soltado: esperando a la versión nueva
    readonly property real dragT: dragEdge ? PD.barT(bars, dragEdge.bar + dragD) : 0
    function clearDrag() { dragEdge = null; dragHandle = null; dragD = 0; dragPending = false }
    onLanesChanged: clearDrag()              // ya está la versión nueva
    // dónde se coge cada borde: uno por fila (a la derecha o a la izquierda de su clip)
    readonly property var grips: {
        var out = []
        if (!edges || !laneList.length) return out
        for (var i = 0; i < edges.length; i++)
            for (var j = 0; j < edges[i].handles.length; j++) {
                var h = edges[i].handles[j]
                var li = laneList.findIndex(l => l.key === h.lane)
                if (li >= 0) out.push({ edge: edges[i], handle: h, lane: li })
            }
        return out
    }

    readonly property var laneList: lanes.lanes || []
    readonly property var stemList: stems ? (lanes.stems || []) : []
    property bool gripHot: false             // el ratón está sobre el borde de un clip
    readonly property var bars: lanes.bars || []
    readonly property real headW: compact ? 70 : 82
    readonly property real rulerH: 22
    readonly property real gap: 3
    readonly property real stemGap: stemList.length ? 8 : 0
    readonly property real bodyH: height - rulerH - 6
    readonly property real stemH: stemList.length ? Math.max(9, Math.min(15, bodyH * 0.065)) : 0
    readonly property real laneH: Math.max(16, Math.min(72,
        (bodyH - stemGap - stemList.length * (stemH + gap)) / Math.max(laneList.length, 1) - gap))
    readonly property real lanesTop: rulerH + 6
    readonly property real stemsTop: lanesTop + laneList.length * (laneH + gap) + stemGap
    readonly property real usedH: stemsTop + stemList.length * (stemH + gap)

    // Oculta, se queda quieta como estaba (no sigue a la vista ni al cursor mientras suena
    // con la onda) y al volver a verse solo cambia lo que se haya movido entretanto: si la
    // vista es la misma, no se recalcula nada (antes todo pasaba por 0 y vuelta, y cambiar
    // de vista costaba 50–350 ms)
    readonly property bool live: visible && wv !== null
    property real viewStart: 0
    property real viewLen: 1
    property real shownPos: 0
    property real tileStart: 0
    property real tileEnd: 0
    Binding { target: lv; property: "viewStart"; value: lv.wv ? lv.wv.viewStart : 0; when: lv.live; restoreMode: Binding.RestoreNone }
    Binding { target: lv; property: "viewLen"; value: lv.wv ? Math.max(lv.wv.viewLen, 0.001) : 1; when: lv.live; restoreMode: Binding.RestoreNone }
    Binding { target: lv; property: "shownPos"; value: lv.wv ? lv.wv.shownPos : 0; when: lv.live; restoreMode: Binding.RestoreNone }
    Binding { target: lv; property: "tileStart"; value: lv.wv ? lv.wv.tileStart : 0; when: lv.live; restoreMode: Binding.RestoreNone }
    Binding { target: lv; property: "tileEnd"; value: lv.wv ? lv.wv.tileEnd : 0; when: lv.live; restoreMode: Binding.RestoreNone }
    // Inicio y Fin: los de la onda (con su imán a los compases y sus señales); no se
    // mueven mientras suena, así que siguen a la onda también ocultas
    readonly property bool canTrim: !!wv && wv.canTrim
    readonly property real trimStart: wv ? wv.trimStart : 0
    readonly property real trimEnd: wv ? wv.trimEnd : 0
    readonly property real barPx: bars.length > 1 ? (bars[bars.length - 1] - bars[0]) / (bars.length - 1) / viewLen * tl.width : 40
    // cada cuántos compases va el número: que no se pisen
    readonly property int labelStep: [1, 2, 4, 8, 16, 32, 64].find(s => s * barPx >= 30) || 64

    function xOf(t) { return (t - viewStart) / viewLen * tl.width }
    function tAt(x) { return viewStart + x / tl.width * viewLen }
    function fmt(t) { t = Math.max(0, t); var s = Math.floor(t % 60); return Math.floor(t / 60) + ":" + (s < 10 ? "0" : "") + s }
    function barAt(t) {                       // compás de la versión (desde 1) en t
        var lo = 0, hi = bars.length - 1
        if (hi < 1) return 0
        while (lo < hi) { var m = (lo + hi + 1) >> 1; if (bars[m] <= t + 1e-6) lo = m; else hi = m - 1 }
        return Math.min(lo, bars.length - 2) + 1
    }
    function rowAt(y) {                       // {lane: i} o {stem: j} o null
        if (y >= lanesTop && y < lanesTop + laneList.length * (laneH + gap)) {
            var i = Math.floor((y - lanesTop) / (laneH + gap))
            return y - lanesTop - i * (laneH + gap) <= laneH ? { lane: i } : null
        }
        if (y >= stemsTop && y < stemsTop + stemList.length * (stemH + gap))
            return { stem: Math.floor((y - stemsTop) / (stemH + gap)) }
        return null
    }
    function clipAt(x, y) {
        var r = rowAt(y)
        if (!r || r.lane === undefined) return null
        var t = tAt(x), cl = laneList[r.lane].clips
        for (var k = 0; k < cl.length; k++)
            if (t >= cl[k].start && t < cl[k].start + cl[k].length) return cl[k]
        return null
    }
    function blockAt(x, y) {
        var r = rowAt(y)
        if (!r || r.stem === undefined) return null
        var t = tAt(x), bl = stemList[r.stem].blocks, hit = null
        for (var k = 0; k < bl.length; k++)
            if (t >= bl[k].start && t < bl[k].start + bl[k].length && (!hit || bl[k].fx)) hit = bl[k]
        return hit ? { block: hit, stem: stemList[r.stem] } : null
    }
    function rgba(c, a) { return Qt.rgba(c.r, c.g, c.b, a) }
    FontMetrics { id: fm; font.pixelSize: 10; font.weight: Font.DemiBold }   // nombres de los clips

    // ---------------------------------------------------------------- cabeceras
    Item {
        id: head
        width: lv.headW; height: parent.height

        // mostrar u ocultar las filas de stems
        Rectangle {
            id: stemBtn
            x: 0; y: 1; height: lv.rulerH - 2
            width: stemRow.implicitWidth + 14; radius: height / 2
            color: Qt.rgba(1, 1, 1, stemMa.containsMouse ? 0.16 : (lv.stems ? 0.10 : 0.05))
            border.color: Qt.rgba(1, 1, 1, lv.stems ? 0.22 : 0.12)
            Row {
                id: stemRow
                anchors.centerIn: parent
                spacing: 4
                Icon { name: lv.stems ? "check" : "plus"; size: 10; stroke: 2.2; anchors.verticalCenter: parent.verticalCenter; opacity: 0.85 }
                Text { text: "Stems"; color: lv.stems ? "white" : Qt.rgba(1, 1, 1, 0.65); font.pixelSize: 10; font.weight: Font.DemiBold; anchors.verticalCenter: parent.verticalCenter }
            }
            MouseArea { id: stemMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: lv.stemsToggled(!lv.stems) }
            ToolTipLite { text: lv.stems ? "Ocultar voz, batería, bajo y melodía" : "Ver dónde suena cada stem"; show: stemMa.containsMouse }
        }

        Repeater {
            model: lv.laneList
            Item {
                required property var modelData
                required property int index
                y: lv.lanesTop + index * (lv.laneH + lv.gap)
                width: lv.headW - 8; height: lv.laneH
                Rectangle { anchors.fill: parent; radius: 7; color: Qt.rgba(1, 1, 1, 0.06); border.color: Qt.rgba(1, 1, 1, 0.08) }
                Rectangle { x: 6; width: 3; radius: 1.5; height: Math.min(parent.height - 8, 16); anchors.verticalCenter: parent.verticalCenter; color: modelData.color }
                Text {
                    x: 14; width: parent.width - 18; anchors.verticalCenter: parent.verticalCenter
                    text: modelData.name; elide: Text.ElideRight
                    color: modelData.clips.length ? "white" : Qt.rgba(1, 1, 1, 0.4)
                    font.pixelSize: lv.laneH < 22 ? 10 : 11; font.weight: Font.DemiBold
                }
            }
        }
        Repeater {
            model: lv.stemList
            Item {
                required property var modelData
                required property int index
                y: lv.stemsTop + index * (lv.stemH + lv.gap)
                width: lv.headW - 8; height: lv.stemH
                Rectangle { x: 7; width: 6; height: 6; radius: 3; anchors.verticalCenter: parent.verticalCenter; color: modelData.color }
                Text {
                    x: 18; anchors.verticalCenter: parent.verticalCenter
                    text: modelData.name
                    color: Qt.rgba(1, 1, 1, 0.62); font.pixelSize: lv.stemH < 12 ? 9 : 10
                }
            }
        }
    }

    // ---------------------------------------------------------------- línea de tiempo
    Item {
        id: tl
        x: lv.headW; width: parent.width - lv.headW; height: parent.height
        clip: true

        // regla
        Rectangle { width: tl.width; height: lv.rulerH; radius: 6; color: Qt.rgba(0, 0, 0, 0.14) }

        // fondo de cada fila
        Repeater {
            model: lv.laneList.length
            Rectangle {
                required property int index
                y: lv.lanesTop + index * (lv.laneH + lv.gap)
                width: tl.width; height: lv.laneH; radius: 7
                color: Qt.rgba(0, 0, 0, index % 2 ? 0.10 : 0.16)
            }
        }
        Rectangle {
            visible: lv.stemList.length > 0
            y: lv.stemsTop - lv.stemGap / 2; width: tl.width; height: 1
            color: Qt.rgba(1, 1, 1, 0.08)
        }

        // rejilla y regla de compases (más marcada cada 4 y cada 8)
        Repeater {
            model: lv.bars
            Item {
                required property real modelData
                required property int index
                readonly property real px: lv.xOf(modelData)
                readonly property bool major: index % 8 === 0
                readonly property bool mid: index % 4 === 0
                readonly property bool shown: (major || (mid && lv.barPx >= 3) || lv.barPx >= 7)
                x: px
                visible: shown && px >= -30 && px <= tl.width + 1
                Rectangle {
                    y: index % lv.labelStep === 0 ? 4 : lv.rulerH - 6
                    width: 1; height: lv.usedH - y
                    color: Qt.rgba(1, 1, 1, major ? 0.16 : mid ? 0.10 : 0.05)
                }
                Text {
                    visible: index % lv.labelStep === 0 && index < lv.bars.length - 1
                    x: 4; y: 3
                    text: index + 1
                    color: Qt.rgba(1, 1, 1, major ? 0.8 : 0.55)
                    font.pixelSize: 10; font.weight: major ? Font.DemiBold : Font.Normal
                    font.features: { "tnum": 1 }
                }
            }
        }

        // clips
        Repeater {
            model: lv.laneList
            Item {
                id: laneItem
                required property var modelData
                required property int index
                y: lv.lanesTop + index * (lv.laneH + lv.gap)
                width: tl.width; height: lv.laneH
                Repeater {
                    model: laneItem.modelData.clips
                    Item {
                        id: clipItem
                        required property var modelData
                        readonly property real x0: lv.xOf(modelData.start)
                        readonly property real x1: lv.xOf(modelData.start + modelData.length)
                        readonly property color c: modelData.color
                        readonly property bool hot: !!hover.clip && hover.clip.start === modelData.start && hover.clip.kind === modelData.kind
                        x: x0 + 1; width: Math.max(x1 - x0 - 2, 2); height: laneItem.height
                        visible: x1 > -2 && x0 < tl.width + 2
                        readonly property bool roomy: height >= 30
                        Rectangle {
                            anchors.fill: parent; radius: 6
                            opacity: clipItem.dim
                            color: lv.rgba(clipItem.c, clipItem.hot ? 0.40 : 0.28)
                            border.color: lv.rgba(clipItem.c, 0.75); border.width: 1
                        }
                        // mientras se arrastra un borde: dónde queda (y el de ahora, apagado)
                        readonly property var ghost: lv.dragEdge
                            ? PD.span(modelData.start, modelData.start + modelData.length, lv.dragEdge, lv.dragT) : null
                        readonly property bool shifted: !!ghost && (Math.abs(ghost[0] - modelData.start) > 1e-3
                            || Math.abs(ghost[1] - modelData.start - modelData.length) > 1e-3)
                        readonly property real dim: shifted ? 0.45 : 1
                        Rectangle {
                            visible: clipItem.shifted && clipItem.ghost[1] > clipItem.ghost[0] + 1e-3
                            x: clipItem.shifted ? lv.xOf(clipItem.ghost[0]) - clipItem.x + 1 : 0
                            width: clipItem.shifted ? Math.max(lv.xOf(clipItem.ghost[1]) - lv.xOf(clipItem.ghost[0]) - 2, 2) : 0
                            height: parent.height; radius: 6
                            color: lv.rgba(clipItem.c, 0.22)
                            border.color: lv.rgba(clipItem.c, 1); border.width: 1.5
                        }
                        // su trozo de onda (solo lo que hay en el tramo pintado de la vista)
                        ClipWave {
                            readonly property real w0: Math.max(clipItem.modelData.start, lv.tileStart)
                            readonly property real w1: Math.min(clipItem.modelData.start + clipItem.modelData.length, lv.tileEnd)
                            visible: w1 > w0 && clipItem.width > 6
                            x: lv.xOf(w0) - clipItem.x
                            width: Math.max(lv.xOf(w1) - lv.xOf(w0), 1)
                            y: clipItem.roomy ? 15 : 2; height: clipItem.height - y - 2
                            t0: w0; t1: w1
                            version: lv.version
                            color: Qt.rgba(1, 1, 1, 0.42)
                            opacity: clipItem.dim
                        }
                        // nombre (pegado al borde izquierdo si el clip empieza antes de la vista)
                        // el texto más largo que quepa: nombre y compases, nombre, corto
                        readonly property var names: [modelData.label + "  ·  " + modelData.bars, modelData.label,
                                                      modelData.short + "  ·  " + modelData.bars]
                        Rectangle {             // fila baja: el nombre va sobre la onda
                            visible: !clipItem.roomy && clipName.visible
                            x: clipName.x - 3; y: clipName.y
                            width: Math.min(clipName.contentWidth, clipName.width) + 6; height: clipName.height
                            radius: 4; color: Qt.rgba(0, 0, 0, 0.38)
                            opacity: clipItem.dim
                        }
                        Text {
                            id: clipName
                            readonly property real lx: Math.max(6, -clipItem.x + 6)
                            readonly property real room: Math.max(Math.min(clipItem.width, tl.width - clipItem.x) - lx - 4, 0)
                            x: lx
                            y: clipItem.roomy ? 2 : (clipItem.height - height) / 2
                            width: room
                            text: clipItem.names.find(n => fm.advanceWidth(n) <= room) ?? clipItem.modelData.short
                            elide: Text.ElideRight
                            color: "white"; style: Text.Raised; styleColor: Qt.rgba(0, 0, 0, 0.35)
                            font.pixelSize: 10; font.weight: Font.DemiBold
                            visible: room > 14
                            opacity: clipItem.dim
                        }
                    }
                }
            }
        }

        // stems
        Repeater {
            model: lv.stemList
            Item {
                id: stemItem
                required property var modelData
                required property int index
                y: lv.stemsTop + index * (lv.stemH + lv.gap)
                width: tl.width; height: lv.stemH
                Rectangle { anchors.fill: parent; radius: height / 2; color: Qt.rgba(0, 0, 0, 0.10) }
                Repeater {
                    model: stemItem.modelData.blocks
                    Rectangle {
                        required property var modelData
                        readonly property real x0: lv.xOf(modelData.start)
                        readonly property real x1: lv.xOf(modelData.start + modelData.length)
                        x: x0 + 0.5; width: Math.max(x1 - x0 - 1, 2)
                        visible: x1 > -2 && x0 < tl.width + 2
                        y: modelData.fx ? 1.5 : 0; height: stemItem.height - 2 * y
                        radius: height / 2
                        color: stemItem.modelData.color
                        opacity: modelData.fx ? 0.42 : 0.85
                    }
                }
            }
        }

        // fuera del recorte (antes del Inicio y después del Fin): más oscuro
        Rectangle {
            readonly property real x1: lv.xOf(startMark.t)
            visible: lv.canTrim && x1 > 0.5
            x: 0; width: Math.max(0, Math.min(x1, tl.width)); height: lv.usedH
            color: Qt.rgba(0.02, 0.02, 0.05, 0.55)
        }
        Rectangle {
            readonly property real x0: lv.xOf(endMark.t)
            visible: lv.canTrim && x0 < tl.width - 0.5
            x: Math.max(0, x0); width: tl.width - x; height: lv.usedH
            color: Qt.rgba(0.02, 0.02, 0.05, 0.55)
        }

        // cursor al pasar el ratón: compás y tiempo
        Rectangle {
            visible: hover.containsMouse && !hover.dragging
            x: hover.mouseX; width: 1; height: lv.usedH
            color: Qt.rgba(1, 1, 1, 0.4)
        }

        // cabeza de reproducción
        Item {
            x: lv.xOf(lv.shownPos)
            visible: x >= -6 && x <= tl.width + 6
            height: lv.usedH
            Rectangle { x: -4; width: 8; height: parent.height; radius: 4; color: Qt.rgba(1, 1, 1, 0.14) }
            Rectangle { x: -1; width: 2; height: parent.height; radius: 1; color: "white" }
            Rectangle { x: -5; y: lv.rulerH - 10; width: 10; height: 10; radius: 2; rotation: 45; color: "white" }
        }

        // pulsar un clip: escucharlo desde su inicio; en otro sitio, desde ahí.
        // Arrastrar (con zoom) mueve la vista; rueda y pellizco, como en la onda.
        MouseArea {
            id: hover
            anchors.fill: parent
            hoverEnabled: true
            property bool dragging: false
            property real pressX: 0
            property real startView: 0
            property var clip: containsMouse && !dragging ? lv.clipAt(mouseX, mouseY) : null
            readonly property var block: containsMouse && !dragging && !clip ? lv.blockAt(mouseX, mouseY) : null
            cursorShape: dragging ? Qt.ClosedHandCursor : Qt.PointingHandCursor
            acceptedButtons: Qt.LeftButton | Qt.RightButton
            onPressed: (m) => {
                if (m.button === Qt.RightButton) {          // Inicio y Fin aquí
                    if (lv.canTrim) {
                        trimMenu.at = lv.tAt(m.x)
                        trimMenu.showAt(tl, Math.min(m.x, tl.width - trimMenu.width), m.y)
                    }
                    return
                }
                pressX = m.x; startView = lv.viewStart; dragging = false
            }
            onPositionChanged: (m) => {
                if (!pressed || !lv.wv.zoomed || !(pressedButtons & Qt.LeftButton)) return
                if (!dragging && Math.abs(m.x - pressX) > 4) { dragging = true; lv.wv.follow = false }
                if (dragging) lv.wv.viewStart = lv.wv.clampStart(startView - (m.x - pressX) / tl.width * lv.viewLen)
            }
            onReleased: (m) => {
                if (m.button === Qt.RightButton) return
                if (!dragging && (m.modifiers & Qt.AltModifier) && lv.canTrim) {
                    // ⌥ + clic: Inicio; ⌥⇧ + clic: Fin (como en la onda)
                    var t = lv.tAt(Math.max(0, Math.min(m.x, tl.width)))
                    if (m.modifiers & Qt.ShiftModifier) lv.wv.endAt(t)
                    else lv.wv.startAt(t)
                } else if (!dragging) {
                    var c = lv.clipAt(m.x, m.y)
                    lv.wv.follow = true
                    lv.seek(c ? c.start : Math.max(0, lv.tAt(Math.max(0, Math.min(m.x, tl.width)))))
                }
                dragging = false
            }
            onCanceled: dragging = false
            property real lastWheel: 0
            property bool horiz: false
            onWheel: (e) => {
                var px = e.pixelDelta.x !== 0 || e.pixelDelta.y !== 0
                var dx = px ? e.pixelDelta.x : e.angleDelta.x / 3
                var dy = px ? e.pixelDelta.y : e.angleDelta.y / 3
                if ((e.modifiers & Qt.ShiftModifier) && dx === 0) { dx = dy; dy = 0 }
                var now = Date.now()
                if (now - lastWheel > 220) horiz = Math.abs(dx) > Math.abs(dy)
                lastWheel = now
                if (horiz) {
                    if (!lv.wv.zoomed) { e.accepted = false; return }
                    lv.wv.panBy(dx * lv.wv.width / tl.width)
                } else {
                    var up = e.inverted ? -dy : dy
                    if (up !== 0) lv.wv.zoomAt(Math.exp(up * 0.006), e.x / tl.width * lv.wv.width)
                }
            }
        }
        PinchHandler {
            target: null
            property real last: 1
            onActiveChanged: last = 1
            onActiveScaleChanged: {
                var f = activeScale / last
                last = activeScale
                if (f > 0 && Math.abs(f - 1) > 1e-4) lv.wv.zoomAt(f, centroid.position.x / tl.width * lv.wv.width)
            }
        }

        // bordes de las partes (encima de los clips; debajo del Inicio y el Fin)
        Repeater {
            model: lv.grips
            EdgeGrip {
                required property var modelData
                edge: modelData.edge
                handle: modelData.handle
                y: lv.lanesTop + modelData.lane * (lv.laneH + lv.gap)
                height: lv.laneH
            }
        }
        // mientras se arrastra (y hasta que está la versión nueva): la línea y lo que dura
        Item {
            id: dragMark
            visible: !!lv.dragEdge
            x: lv.xOf(lv.dragT)
            height: lv.usedH
            readonly property color c: lv.dragHandle ? (lv.laneList.find(l => l.key === lv.dragHandle.lane) || {}).color || "white" : "white"
            Rectangle { x: -1; width: 2; height: parent.height; radius: 1; color: "white"; opacity: 0.9 }
            Rectangle {
                id: dragPill
                y: 2
                readonly property bool toRight: dragMark.x + width + 8 < tl.width
                x: toRight ? 4 : -width - 4
                width: dragRow.implicitWidth + 14; height: lv.rulerH - 4; radius: 6
                color: Qt.rgba(0.08, 0.08, 0.12, 0.92)
                border.color: Qt.rgba(1, 1, 1, 0.28)
                Row {
                    id: dragRow
                    anchors.centerIn: parent
                    spacing: 5
                    Rectangle { width: 6; height: 6; radius: 3; color: dragMark.c; anchors.verticalCenter: parent.verticalCenter }
                    Text {
                        text: lv.dragHandle ? PD.label(lv.dragHandle, lv.dragD, lv.dragT) : ""
                        color: "white"; font.pixelSize: 10; font.weight: Font.DemiBold; font.features: { "tnum": 1 }
                        anchors.verticalCenter: parent.verticalCenter
                    }
                    Spinner { visible: lv.dragPending; size: 10; anchors.verticalCenter: parent.verticalCenter }
                }
            }
        }
        Timer { running: lv.dragPending; interval: 45000; onTriggered: lv.clearDrag() }   // por si falla

        // Inicio y Fin: se arrastran (imán a los compases; con ⇧, de 4 en 4)
        TrimMark { id: startMark; which: "start"; t: dragging ? dragT : lv.trimStart }
        TrimMark { id: endMark; which: "end"; t: dragging ? dragT : lv.trimEnd }

        GlassMenu {
            id: trimMenu
            property real at: 0
            width: 200
            title: lv.fmt(at)
            actions: [{ key: "start", label: "Empezar aquí" }, { key: "end", label: "Acabar aquí" }]
                     .concat(lv.wv && lv.wv.trimmed ? [{ key: "clear", label: "Quitar recorte" }] : [])
            onChosen: (k) => k === "start" ? lv.wv.startAt(at) : k === "end" ? lv.wv.endAt(at) : lv.wv.clearTrim()
        }

        // etiqueta del ratón: compás y tiempo, o lo que es el clip / el stem
        Rectangle {
            id: tip
            visible: hover.containsMouse && !hover.dragging && lv.bars.length > 1 && !lv.dragEdge && !lv.gripHot
            readonly property string txt: hover.clip
                ? hover.clip.label + " · " + hover.clip.bars + " comp. · " + lv.fmt(hover.clip.length)
                : hover.block ? hover.block.stem.name + (hover.block.block.note ? " · " + hover.block.block.note : "")
                : "Comp. " + lv.barAt(lv.tAt(hover.mouseX)) + " · " + lv.fmt(lv.tAt(hover.mouseX))
            x: Math.max(0, Math.min(hover.mouseX + 10, tl.width - width))
            y: Math.min(hover.mouseY + 16, Math.max(lv.usedH, lv.height) - height - 2)
            width: tipText.implicitWidth + 14; height: 20; radius: 6
            color: Qt.rgba(0.08, 0.08, 0.12, 0.88)
            border.color: Qt.rgba(1, 1, 1, 0.14)
            Text { id: tipText; anchors.centerIn: parent; text: tip.txt; color: "white"; font.pixelSize: 10; font.features: { "tnum": 1 } }
        }

        // con zoom, si la vista se ha quedado atrás mientras suena: volver al cursor
        Rectangle {
            id: back
            readonly property bool ahead: lv.shownPos > lv.viewStart + lv.viewLen
            visible: opacity > 0
            opacity: lv.live && lv.wv.zoomed && lv.wv.playing && !lv.wv.follow
                     && (lv.shownPos < lv.viewStart || lv.shownPos > lv.viewStart + lv.viewLen) ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: 160 } }
            y: Math.max(lv.rulerH + 4, (lv.usedH - height) / 2)
            x: ahead ? tl.width - width - 8 : 8
            width: backRow.implicitWidth + 20; height: 26; radius: 13
            color: Qt.rgba(0.08, 0.08, 0.12, backMa.containsMouse ? 0.9 : 0.75)
            border.color: Qt.rgba(1, 1, 1, 0.2)
            Row {
                id: backRow
                anchors.centerIn: parent
                spacing: 4
                layoutDirection: back.ahead ? Qt.LeftToRight : Qt.RightToLeft
                Text { text: "Seguir la reproducción"; color: "white"; font.pixelSize: 11; font.weight: Font.DemiBold; anchors.verticalCenter: parent.verticalCenter }
                Icon { name: back.ahead ? "chevR" : "chevL"; size: 14; anchors.verticalCenter: parent.verticalCenter }
            }
            MouseArea { id: backMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: lv.wv.followNow() }
        }
    }

    component TrimMark: Item {
        id: mk
        property string which: "start"
        property real t: 0
        property bool dragging: false
        property real dragT: 0
        property int dragBar: 0
        property real grabDx: 0
        readonly property bool isStart: which === "start"
        readonly property bool moved: isStart ? lv.trimStart > 1e-3 : lv.trimEnd < lv.wv.duration - 1e-3
        readonly property bool hot: dragging || grip.containsMouse || pillMa.containsMouse
        // sin recortar y sin el ratón encima, la etiqueta se queda en una pestañita: si no,
        // tapaba el «1» de la regla (y el principio de la onda); al pasar el ratón se ve entera
        readonly property bool full: moved || hot
        visible: lv.canTrim && x >= -8 && x <= tl.width + 8
        x: Math.max(0, Math.min(lv.xOf(t), tl.width))
        height: lv.usedH
        opacity: moved || hot ? 1 : 0.5
        Behavior on opacity { NumberAnimation { duration: 140 } }
        Rectangle { x: mk.isStart ? 0 : -2; width: 2; height: parent.height; radius: 1; color: "#ffd166" }
        // la etiqueta, en la regla y hacia dentro
        Rectangle {
            id: pill
            objectName: "trimPill_" + mk.which
            y: 2
            x: mk.isStart ? 0 : -width
            width: mk.full ? pillTxt.implicitWidth + 12 : 5
            Behavior on width { NumberAnimation { duration: 120; easing.type: Easing.OutCubic } }
            height: lv.rulerH - 4
            topLeftRadius: mk.isStart ? 0 : 6; bottomLeftRadius: mk.isStart ? 0 : 6
            topRightRadius: mk.isStart ? 6 : 0; bottomRightRadius: mk.isStart ? 6 : 0
            color: mk.hot ? "#ffd166" : Qt.rgba(1, 0.82, 0.4, 0.88)
            Text {
                id: pillTxt; anchors.centerIn: parent
                opacity: mk.full ? 1 : 0
                Behavior on opacity { NumberAnimation { duration: 120 } }
                text: mk.dragging ? (mk.dragBar > 0 ? "Compás " + mk.dragBar : "Final")
                                  : (mk.isStart ? "Inicio" : "Fin")
                color: "#1d1606"; font.pixelSize: 10; font.weight: Font.Bold
            }
            MouseArea {
                id: pillMa
                anchors.fill: parent; anchors.margins: -2
                anchors.leftMargin: mk.full ? -2 : -5; anchors.rightMargin: mk.full ? -2 : -5
                hoverEnabled: true
                cursorShape: Qt.SizeHorCursor
                onPressed: (m) => mk.grab(mapToItem(tl, m.x, m.y).x)
                onPositionChanged: (m) => { if (pressed) mk.drag(mapToItem(tl, m.x, m.y).x, m.modifiers) }
                onReleased: mk.drop()
                onCanceled: mk.dragging = false
            }
            ToolTipLite {
                anchors.horizontalCenter: undefined
                anchors.top: parent.bottom; anchors.topMargin: 4
                x: mk.isStart ? 0 : pill.width - width
                text: mk.isStart ? "Dónde empieza la versión (I) · ⇧: de 4 en 4 compases"
                                 : "Dónde acaba la versión (F) · ⇧: de 4 en 4 compases"
                show: (pillMa.containsMouse || grip.containsMouse) && !mk.dragging
            }
        }
        // mientras se arrastra: lo que va a durar
        Rectangle {
            visible: mk.dragging
            y: lv.rulerH + 2
            x: mk.isStart ? 3 : -width - 3
            width: durTxt.implicitWidth + 12; height: 18; radius: 6
            color: Qt.rgba(0, 0, 0, 0.6)
            Text {
                id: durTxt; anchors.centerIn: parent
                text: "Dura " + lv.fmt(mk.isStart ? lv.trimEnd - mk.dragT : mk.dragT - lv.trimStart)
                color: "white"; font.pixelSize: 10; font.features: { "tnum": 1 }
            }
        }
        // agarre a lo largo de la línea (un clic sin arrastrar escucha desde ahí)
        MouseArea {
            id: grip
            x: -6; y: lv.rulerH; width: 12; height: parent.height - y
            hoverEnabled: true
            cursorShape: Qt.SizeHorCursor
            property real pressX: 0
            property bool moved: false
            onPressed: (m) => { pressX = mapToItem(tl, m.x, m.y).x; moved = false; mk.grab(pressX) }
            onPositionChanged: (m) => {
                if (!pressed) return
                var x = mapToItem(tl, m.x, m.y).x
                if (Math.abs(x - pressX) >= 3) moved = true
                if (moved) mk.drag(x, m.modifiers)
            }
            onReleased: {
                if (!moved) {
                    mk.dragging = false
                    lv.wv.follow = true
                    lv.seek(Math.max(0, lv.tAt(Math.max(0, Math.min(pressX, tl.width)))))
                } else mk.drop()
            }
            onCanceled: mk.dragging = false
        }
        function grab(px) {
            grabDx = px - lv.xOf(t)
            var s = lv.wv.snapTrim(t, which, false)
            dragT = t; dragBar = s.bar
            dragging = true
        }
        function drag(px, mods) {
            var s = lv.wv.snapTrim(lv.tAt(Math.max(0, Math.min(px - grabDx, tl.width))), which,
                                   (mods & Qt.ShiftModifier) !== 0)
            dragT = s.t; dragBar = s.bar
        }
        function drop() {
            if (!dragging) return
            if (isStart) lv.wv.startAt(dragT); else lv.wv.endAt(dragT)
            dragging = false
        }
    }

    // borde de un clip que se arrastra: alarga o acorta esa parte. Un clic sin arrastrar
    // escucha desde ahí, como en el resto del clip.
    component EdgeGrip: Item {
        id: g
        property var edge
        property var handle
        readonly property bool atEnd: handle.side === "end"
        readonly property real ex: lv.xOf(edge.t)
        readonly property bool mine: lv.dragEdge !== null && lv.dragEdge.id === edge.id
        readonly property bool hot: ma.containsMouse || ma.pressed
        // una parte a 0 compases (sin clip): su agarre se ve siempre, fino y del color de
        // la fila, y se arrastra hacia la derecha para sacarla otra vez
        readonly property bool zero: !!handle.zero
        readonly property color laneColor: (lv.laneList.find(l => l.key === handle.lane) || {}).color || "white"
        // dentro del clip, pegado a su borde (si el clip es muy estrecho, no se coge); a 0
        // compases, un clip plegado justo después del borde, por encima del agarre del
        // Inicio (que sin recorte está en el mismo sitio). Al final de la versión (el
        // final a 0 compases) no cabe después: va justo antes, para que se vea
        width: zero ? 11 : 9
        x: zero ? Math.min(ex + 3, tl.width - width - 1) : atEnd ? ex - width : ex
        z: zero ? 3 : 0
        visible: !lv.dragPending && ex > -10 && ex < tl.width + 10
                 && (zero || Math.abs(lv.xOf(atEnd ? handle.t0 : handle.t1) - ex) >= 18)
        // mientras se saca: dónde queda la parte nueva
        Rectangle {
            visible: g.zero && g.mine && lv.dragD > 0
            x: -2; width: Math.max(lv.xOf(lv.dragT) - g.ex - 2, 2); height: parent.height; radius: 6
            color: lv.rgba(g.laneColor, 0.22)
            border.color: g.laneColor; border.width: 1.5
        }
        Rectangle {           // el clip plegado
            visible: g.zero && !g.mine
            y: 3; width: parent.width; height: parent.height - 6; radius: 4
            color: lv.rgba(g.laneColor, g.hot ? 0.45 : 0.28)
            border.color: lv.rgba(g.laneColor, 0.9); border.width: 1
        }
        Rectangle {           // el agarre: una barrita clara, como en FL Studio
            x: g.zero ? (g.width - 3) / 2 : g.atEnd ? g.width - 4 : 1
            y: g.zero ? 7 : 3; width: 3; height: parent.height - 2 * y; radius: 1.5
            color: "white"
            opacity: g.hot ? 0.95 : g.zero ? 0.55 : 0
            Behavior on opacity { NumberAnimation { duration: 120 } }
        }
        Rectangle {           // y un corchete hacia dentro del clip
            visible: g.hot && !g.zero
            x: g.atEnd ? g.width - 9 : 1
            y: 3; width: 8; height: 2; radius: 1; color: "white"
        }
        Rectangle {
            visible: g.hot && !g.zero
            x: g.atEnd ? g.width - 9 : 1
            y: parent.height - 5; width: 8; height: 2; radius: 1; color: "white"
        }
        MouseArea {
            id: ma
            anchors.fill: parent; anchors.leftMargin: g.atEnd ? -2 : -3; anchors.rightMargin: g.atEnd ? -3 : -2
            hoverEnabled: true
            cursorShape: Qt.SizeHorCursor
            property real pressX: 0
            property real grabDx: 0
            property bool moved: false
            onContainsMouseChanged: lv.gripHot = containsMouse
            onPressed: (m) => {
                pressX = mapToItem(tl, m.x, m.y).x
                grabDx = pressX - g.ex
                moved = false
            }
            onPositionChanged: (m) => {
                if (!pressed) return
                var px = mapToItem(tl, m.x, m.y).x
                if (!moved && Math.abs(px - pressX) < 3) return
                if (!moved) { moved = true; lv.dragEdge = g.edge; lv.dragHandle = g.handle; lv.dragPending = false }
                lv.dragD = PD.snap(g.edge, lv.bars, lv.tAt(px - grabDx), (m.modifiers & Qt.ShiftModifier) !== 0,
                                   g.handle.value, g.atEnd ? 1 : -1)
            }
            onReleased: {
                if (!moved) {
                    lv.wv.follow = true
                    lv.seek(Math.max(0, lv.tAt(Math.max(0, Math.min(pressX, tl.width)))))
                    return
                }
                if (lv.dragD === 0) { lv.clearDrag(); return }
                lv.dragPending = true
                lv.dragPart(g.edge.id, lv.dragD)
            }
            onCanceled: if (moved) lv.clearDrag()
        }
        ToolTipLite {
            // hacia dentro del clip y sin salirse de la vista
            anchors.horizontalCenter: undefined
            x: Math.max(-g.x + 2, Math.min(g.atEnd ? g.width - width : 0, tl.width - g.x - width - 2))
            text: g.zero ? "Sin " + g.handle.name.toLowerCase() + ": arrastra a la derecha para ponerla · ⇧: de 4 en 4"
                         : "Arrastra para alargar o acortar · ⇧: de 4 en 4"
            show: ma.containsMouse && !ma.pressed && !lv.dragEdge
        }
    }
}
