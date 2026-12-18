// Onda de la versión live con sus partes, cues y cursor. Lo ya escuchado va más brillante.
// Zoom como en rekordbox: pellizcar o desplazar en vertical (o ⌘ + rueda) acerca y aleja
// alrededor del ratón; desplazar en horizontal o arrastrar mueve la vista; mientras suena,
// la vista sigue al cursor (salvo que la muevas tú). Con zoom aparece abajo la canción
// entera con la ventana que se ve, que también se puede arrastrar.
// Inicio y Fin: dos marcas que se arrastran (con imán a las líneas de compás; con ⇧, de
// 4 en 4 compases), o clic derecho «Empezar aquí» / «Acabar aquí», o ⌥ + clic (Inicio)
// y ⌥⇧ + clic (Fin). Lo que queda fuera se ve apagado y no sale en la versión.
// Los bordes de las partes (en la cinta de arriba) se arrastran para alargarlas o
// acortarlas, como en la vista de pistas (PartDrag.js).
import QtQuick
import QtQuick.Effects
import VipLive
import "PartDrag.js" as PD

Item {
    id: w
    property var sections: []
    property var cues: []
    property real duration: 1
    property real position: 0
    property int version: 0
    property bool playing: false
    property real barLen: 2              // segundos por compás (límite del zoom: 4 compases)
    property string songKey: ""          // al cambiar de canción se ve entera otra vez
    property bool original: false
    // tapada por la vista de pistas: sigue llevando la vista, el zoom y el cursor, pero
    // no pinta sus ondas (al hacer zoom en las pistas se repintaban sin verse)
    property bool covered: false
    signal seek(real t)

    // ---- Editar rejilla (sobre el original): las líneas se arrastran (GridEdit.qml) y
    // se puede acercar mucho más (hasta ~0,3 s en pantalla, para ver el golpe)
    property bool gridEdit: false
    property var gridInfo: ({})
    signal gridShift(real dt, real grabbed)
    signal gridStretch(real fromT, real toT)
    signal gridDownbeat(real t)

    // ---- Inicio y Fin (segundos de la versión entera); trimBars: líneas de compás
    property real trimStart: 0
    property real trimEnd: duration
    property bool trimmed: false
    property var trimBars: []
    readonly property bool canTrim: !original && trimBars.length > 1
    signal startAt(real t)
    signal endAt(real t)
    signal clearTrim()

    // ---- bordes de las partes que se arrastran (vl.partEdges; en la cinta, uno por borde)
    property var edges: []
    signal dragPart(string id, int delta)
    property var dragEdge: null
    property int dragD: 0
    property bool dragPending: false
    readonly property var dragHandle: dragEdge ? dragEdge.handles[0] : null
    readonly property real dragT: dragEdge ? PD.barT(trimBars, dragEdge.bar + dragD) : 0
    readonly property var waveEdges: (edges || []).filter(e => e.wave)
    function clearDrag() { dragEdge = null; dragD = 0; dragPending = false }
    onSectionsChanged: clearDrag()           // ya está la versión nueva

    // la línea de compás más cercana a t para el Inicio (antes del Fin) o para el Fin
    // (después del Inicio, o el final de todo si hay cola). Con phrase, de 4 en 4.
    // Devuelve {t, bar} (bar: número de compás, desde 1, de la línea; 0 = el final)
    function snapTrim(t, which, phrase) {
        var b = trimBars, n = b.length - 1, best = -1, bd = 1e9, i, d
        if (n < 1) return { t: which === "start" ? 0 : duration, bar: 0 }
        if (which === "start") {
            for (i = 0; i < n && b[i] < trimEnd - 1e-3; i++) {
                if (phrase && i % 4 !== 0) continue
                d = Math.abs(b[i] - t)
                if (d < bd) { bd = d; best = i }
            }
            if (best < 0) best = 0
            return { t: b[best], bar: best + 1 }
        }
        for (i = 1; i <= n; i++) {
            if (b[i] <= trimStart + 1e-3 || (phrase && i % 4 !== 0 && i !== n)) continue
            d = Math.abs(b[i] - t)
            if (d < bd) { bd = d; best = i }
        }
        var tail = duration - b[n] > 0.05
        if (best < 0 || (tail && Math.abs(duration - t) < bd) || (!tail && best === n))
            return { t: duration, bar: 0 }
        return { t: b[best], bar: best + 1 }
    }

    // ---- vista: [viewStart, viewStart + viewLen] segundos
    property real viewStart: 0
    property real viewLen: duration
    property bool zoomed: false
    property bool follow: true           // la vista sigue al cursor mientras suena
    readonly property real minLen: Math.min(duration, gridEdit ? 0.3 : Math.max(4 * barLen, 2))
    readonly property bool canZoomIn: viewLen > minLen + 0.01
    readonly property string zoomLabel: !zoomed ? "Todo"
        : (viewLen / barLen >= 1.5 ? Math.round(viewLen / barLen) + " comp."
           : viewLen < 1 ? Math.round(viewLen * 1000) + " ms" : viewLen < 60 ? viewLen.toFixed(1).replace(".", ",") + " s"
           : w.fmt(viewLen))
    // posición que se pinta: el reproductor avisa cada ~50 ms y entre medias se interpola
    property real shownPos: 0
    property real _stamp: 0
    property real _relX: 0.5             // dónde está el cursor en la vista (0..1)

    function xOf(t) { return (t - viewStart) / viewLen * width }
    function tAt(x) { return viewStart + x / area.width * viewLen }
    function fmt(t) { t = Math.max(0, t); var s = Math.floor(t % 60); return Math.floor(t / 60) + ":" + (s < 10 ? "0" : "") + s }
    function fmtFine(t) {
        t = Math.max(0, t)
        var s = t % 60
        return Math.floor(t / 60) + ":" + (s < 10 ? "0" : "") + s.toFixed(viewLen < 2 ? 3 : viewLen < 20 ? 2 : 1)
    }
    function clampStart(s, len) { return Math.max(0, Math.min(s, duration - (len === undefined ? viewLen : len))) }
    function inView(t) { return t >= viewStart && t <= viewStart + viewLen }

    // fija la vista (sin animar); t0 queda en la fracción frac del ancho
    function setView(len, anchorT, frac) {
        len = Math.max(minLen, Math.min(len, duration))
        viewLen = len
        viewStart = clampStart(anchorT - frac * len, len)
        zoomed = len < duration - 0.01
        if (inView(shownPos)) _relX = (shownPos - viewStart) / viewLen
    }
    function zoomAt(f, x) {                 // f > 1 acerca; x en puntos dentro de la onda
        zoomAnim.stop()
        var frac = Math.max(0, Math.min(x / area.width, 1))
        setView(viewLen / f, tAt(x), frac)
    }
    function panBy(dx) {                    // dx en puntos: la onda sigue a los dedos
        if (!zoomed) return
        zoomAnim.stop()
        follow = false
        viewStart = clampStart(viewStart - dx / area.width * viewLen)
    }
    // botones y teclas: animado, alrededor del cursor si se ve (si no, del centro)
    function animateTo(len) {
        len = Math.max(minLen, Math.min(len, duration))
        var a = inView(shownPos) ? shownPos : viewStart + viewLen / 2
        zoomAnim.stop()
        zoomAnim.len0 = viewLen; zoomAnim.len1 = len
        zoomAnim.anchorT = a; zoomAnim.frac = (a - viewStart) / viewLen
        zoomAnim.k = 0
        zoomAnim.start()
    }
    function zoomIn() { animateTo(viewLen / 2) }
    function zoomOut() { animateTo(viewLen * 2) }
    function fit() { animateTo(duration) }
    function followNow() {
        follow = true
        if (zoomed && !inView(shownPos)) viewStart = clampStart(shownPos - viewLen / 2)
    }

    NumberAnimation {
        id: zoomAnim
        target: zoomAnim; property: "k"; from: 0; to: 1
        duration: 220; easing.type: Easing.OutCubic
        property real k: 0
        property real len0: 1
        property real len1: 1
        property real anchorT: 0
        property real frac: 0.5
        onKChanged: w.setView(Math.exp(Math.log(len0) + (Math.log(len1) - Math.log(len0)) * k), anchorT, frac)
    }

    onSongKeyChanged: { zoomAnim.stop(); zoomed = false; follow = true; viewStart = 0; viewLen = duration }
    onDurationChanged: {
        if (!zoomed) { viewStart = 0; viewLen = duration; return }
        viewLen = Math.min(viewLen, duration)
        viewStart = clampStart(viewStart)
        zoomed = viewLen < duration - 0.01
    }
    // versión ↔ original: el mismo momento queda en el mismo sitio de la pantalla
    onOriginalChanged: Qt.callLater(function () {
        shownPos = position
        if (zoomed) viewStart = clampStart(position - _relX * viewLen)
    })
    onPlayingChanged: {
        shownPos = position
        _stamp = Date.now()
        if (playing) followNow()
    }
    onPositionChanged: {
        var jump = Math.abs(position - shownPos) > 0.3
        _stamp = Date.now()
        if (!playing || jump) shownPos = position
        if (jump) {                         // se ha ido a otro sitio: ir con él
            follow = true
            if (zoomed && !inView(position)) viewStart = clampStart(position - viewLen / 2)
        } else if (zoomed && inView(shownPos)) {
            _relX = (shownPos - viewStart) / viewLen
        }
    }

    // mientras suena, cada fotograma: cursor interpolado y la vista detrás de él
    FrameAnimation {
        running: w.playing && w.visible
        onTriggered: {
            var c = w.position + Math.min((Date.now() - w._stamp) / 1000, 0.12)
            if (c < w.shownPos && w.shownPos - c < 0.05) c = w.shownPos   // sin tirones hacia atrás
            w.shownPos = Math.min(c, w.duration)
            if (!w.zoomed || !w.follow || hover.dragging || ovMa.pressed || zoomAnim.running) return
            var target = w.clampStart(w.shownPos - w.viewLen / 2)
            if (!w.inView(w.shownPos)) w.viewStart = target
            else if (target > w.viewStart)
                // acompaña al cursor y se acerca poco a poco al centro (sin saltos)
                w.viewStart = Math.min(target, w.viewStart + frameTime + (target - w.viewStart) * Math.min(1, frameTime * 5))
            w._relX = (w.shownPos - w.viewStart) / w.viewLen
        }
    }

    // ---- tramo pintado: algo más ancho que la vista, para moverse sin repintar
    property real tileStart: 0
    property real tileEnd: 1
    property real _tileLen: -1
    function retile() {
        if (!zoomed) { tileStart = 0; tileEnd = duration; _tileLen = viewLen; return }
        if (Math.abs(_tileLen - viewLen) < 1e-6 && viewStart >= tileStart - 1e-6
                && viewStart + viewLen <= tileEnd + 1e-6)
            return
        var m = viewLen * 0.5
        tileStart = Math.max(0, viewStart - m)
        tileEnd = Math.min(duration, viewStart + viewLen + m)
        _tileLen = viewLen
    }
    onViewStartChanged: retile()
    onViewLenChanged: retile()
    onZoomedChanged: retile()
    Component.onCompleted: retile()

    // partes (cinta de arriba + tinte suave detrás de la onda); con zoom, la etiqueta
    // de una parte que empieza antes de la vista se queda pegada al borde izquierdo
    Repeater {
        model: w.sections
        Item {
            required property var modelData
            readonly property real xs: w.xOf(modelData.start)
            readonly property real x0: Math.max(xs, 0)
            readonly property real x1: Math.min(w.xOf(modelData.start + modelData.length), w.width)
            x: x0
            width: Math.max(x1 - x0, 0)
            visible: width > 1
            height: w.height
            Rectangle {
                anchors.fill: parent
                anchors.topMargin: 34
                anchors.bottomMargin: ov.visible ? ov.height + 8 : 0
                color: modelData.color
                opacity: 0.06
            }
            // mientras se arrastra un borde, la que se mueve se ve apagada (y su contorno nuevo encima)
            readonly property var dg: w.dragEdge ? PD.span(modelData.start, modelData.start + modelData.length, w.dragEdge, w.dragT) : null
            readonly property bool dragMoved: !!dg && (Math.abs(dg[0] - modelData.start) > 1e-3
                                                       || Math.abs(dg[1] - modelData.start - modelData.length) > 1e-3)
            Rectangle {
                id: tag
                opacity: parent.dragMoved ? 0.4 : 1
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
            // línea donde empieza la parte (si se ve)
            Rectangle {
                visible: xs >= -0.5
                x: 0; y: 34; width: 1; height: area.y + area.height + 14 - 34
                color: Qt.rgba(1, 1, 1, 0.16)
            }
        }
    }

    // mientras se arrastra un borde: cómo quedan las partes en la cinta
    Repeater {
        model: w.dragEdge ? w.sections : []
        Rectangle {
            required property var modelData
            readonly property var g: PD.span(modelData.start, modelData.start + modelData.length, w.dragEdge, w.dragT)
            readonly property bool shifted: Math.abs(g[0] - modelData.start) > 1e-3
                                            || Math.abs(g[1] - modelData.start - modelData.length) > 1e-3
            // (recortada a la vista: la onda no recorta lo que se sale)
            readonly property real x0: Math.max(w.xOf(g[0]), 0)
            readonly property real x1: Math.min(w.xOf(g[1]), w.width)
            visible: shifted && g[1] > g[0] + 1e-3 && x1 - x0 > 3
            x: x0 + 1; width: Math.max(x1 - x0 - 2, 2)
            height: 26; radius: 9
            color: Qt.rgba(1, 1, 1, 0.10)
            border.color: modelData.color; border.width: 1.5
        }
    }
    Repeater {
        model: w.waveEdges
        Item {
            id: g
            required property var modelData
            readonly property real ex: w.xOf(modelData.t)
            readonly property var h: modelData.handles[0]
            readonly property bool atEnd: h.side === "end"
            readonly property bool hot: gma.containsMouse || gma.pressed
            // una parte a 0 compases (sin hueco en la cinta): el agarre se ve siempre y se
            // arrastra a la derecha para sacarla otra vez
            readonly property bool zero: !!modelData.zero
            width: zero ? 11 : 9; height: 26
            // (al final de la versión no cabe después: justo antes)
            x: zero ? Math.min(ex + 1, w.width - width - 1) : ex - 6
            z: zero ? 2 : 0                  // (encima de la etiqueta de la parte de al lado)
            visible: !w.original && !w.dragPending && ex > -10 && ex < w.width + 10
                     && (zero || Math.abs(w.xOf(atEnd ? h.t0 : h.t1) - ex) >= 18)
            Rectangle {                      // a 0 compases: la parte plegada
                visible: g.zero
                anchors.fill: parent; radius: 5
                color: Qt.rgba(0.1, 0.1, 0.16, g.hot ? 0.95 : 0.85)
                border.color: Qt.rgba(1, 1, 1, g.hot ? 0.7 : 0.4)
            }
            Rectangle {
                x: g.zero ? 4 : 5; y: g.zero ? 6 : 4; width: 3; height: parent.height - 2 * y; radius: 1.5
                color: "white"; opacity: g.hot ? 0.95 : g.zero ? 0.6 : 0
                Behavior on opacity { NumberAnimation { duration: 120 } }
            }
            MouseArea {
                id: gma
                anchors.fill: parent; anchors.leftMargin: -2; anchors.rightMargin: -2
                hoverEnabled: true
                cursorShape: Qt.SizeHorCursor
                property real pressX: 0
                property real grabDx: 0
                property bool moved: false
                onPressed: (m) => { pressX = mapToItem(w, m.x, m.y).x; grabDx = pressX - g.ex; moved = false; zoomAnim.stop() }
                onPositionChanged: (m) => {
                    if (!pressed) return
                    var px = mapToItem(w, m.x, m.y).x
                    if (!moved && Math.abs(px - pressX) < 3) return
                    if (!moved) { moved = true; w.dragEdge = g.modelData; w.dragPending = false }
                    w.dragD = PD.snap(g.modelData, w.trimBars, w.tAt(px - grabDx),
                                      (m.modifiers & Qt.ShiftModifier) !== 0, g.h.value, g.atEnd ? 1 : -1)
                }
                onReleased: {
                    if (!moved) { w.follow = true; w.seek(Math.max(0, w.tAt(Math.max(0, Math.min(pressX, w.width))))); return }
                    if (w.dragD === 0) { w.clearDrag(); return }
                    w.dragPending = true
                    w.dragPart(g.modelData.id, w.dragD)
                }
                onCanceled: if (moved) w.clearDrag()
            }
            ToolTipLite {
                anchors.horizontalCenter: undefined
                x: Math.max(-g.x + 2, Math.min(g.width / 2 - width / 2, w.width - g.x - width - 2))
                text: g.zero ? "Sin " + g.h.name.toLowerCase() + ": arrastra a la derecha para ponerla · ⇧: de 4 en 4"
                             : "Arrastra para alargar o acortar · ⇧: de 4 en 4"
                show: gma.containsMouse && !gma.pressed && !w.dragEdge
            }
        }
    }
    // una parte a 0 compases que se saca: dónde queda en la cinta
    Rectangle {
        readonly property real x0: Math.max(w.xOf(w.dragEdge ? w.dragEdge.t : 0), 0)
        readonly property real x1: Math.min(w.xOf(w.dragT), w.width)
        visible: !!w.dragEdge && !!w.dragEdge.zero && w.dragD > 0 && x1 - x0 > 3
        x: x0 + 1; width: Math.max(x1 - x0 - 2, 2)
        height: 26; radius: 9
        color: Qt.rgba(1, 1, 1, 0.10)
        border.color: Qt.rgba(1, 1, 1, 0.75); border.width: 1.5
    }
    // la línea del borde que se arrastra (hasta que está la versión nueva) y lo que dura
    Item {
        visible: !!w.dragEdge
        z: 5                                 // encima de la onda
        x: w.xOf(w.dragT)
        height: area.y + area.height + 14
        Rectangle { x: -1; width: 2; height: parent.height; radius: 1; color: "white"; opacity: 0.9 }
        Rectangle {
            id: wDragPill
            readonly property bool toRight: parent.x + width + 8 < w.width
            x: toRight ? 5 : -width - 5
            y: 30
            width: wDragRow.implicitWidth + 14; height: 20; radius: 7
            color: Qt.rgba(0.08, 0.08, 0.12, 0.92)
            border.color: Qt.rgba(1, 1, 1, 0.28)
            Row {
                id: wDragRow
                anchors.centerIn: parent
                spacing: 5
                Text {
                    text: w.dragHandle ? PD.label(w.dragHandle, w.dragD, w.dragT) : ""
                    color: "white"; font.pixelSize: 11; font.weight: Font.DemiBold; font.features: { "tnum": 1 }
                    anchors.verticalCenter: parent.verticalCenter
                }
                Spinner { visible: w.dragPending; size: 11; anchors.verticalCenter: parent.verticalCenter }
            }
        }
    }
    Timer { running: w.dragPending; interval: 45000; onTriggered: w.clearDrag() }   // por si falla

    Item {
        id: area
        anchors.fill: parent
        anchors.topMargin: 40
        anchors.bottomMargin: 14 + (ov.visible ? ov.height + 8 : 0)

        // la onda: el tramo pintado se desplaza con la vista (recortado a lo que se ve)
        Item {
            id: clipBox
            anchors.fill: parent
            visible: !w.covered
            clip: w.zoomed
            readonly property real tx: (w.tileStart - w.viewStart) / w.viewLen * width
            readonly property real tw: (w.tileEnd - w.tileStart) / w.viewLen * width
            WaveImage {
                x: clipBox.tx; width: clipBox.tw; height: clipBox.height
                t0: w.tileStart; t1: w.tileEnd
                version: w.version; opacity: 0.42
            }
            Item {
                clip: true
                width: Math.max(0, Math.min(clipBox.width, w.xOf(w.shownPos)))
                height: clipBox.height
                WaveImage {
                    x: clipBox.tx; width: clipBox.tw; height: clipBox.height
                    t0: w.tileStart; t1: w.tileEnd
                    version: w.version
                }
            }
        }

        // cues
        Repeater {
            model: w.cues
            Rectangle {
                required property var modelData
                x: w.xOf(modelData.t) - 4
                visible: x > -8 && x < area.width
                y: area.height + 4
                width: 8; height: 8; radius: 2; rotation: 45
                color: modelData.color
            }
        }

        // cursor al pasar el ratón
        Rectangle {
            visible: hover.containsMouse && !hover.dragging
            x: hover.mouseX; width: 1; height: area.height
            color: Qt.rgba(1, 1, 1, 0.45)
            Rectangle {
                y: -22
                x: Math.max(-hover.mouseX, Math.min(-width / 2, area.width - hover.mouseX - width))
                width: hl.implicitWidth + 12; height: 18; radius: 6
                color: Qt.rgba(0, 0, 0, 0.55)
                Text {
                    id: hl; anchors.centerIn: parent
                    text: w.zoomed && w.viewLen < 60 ? w.fmtFine(w.tAt(hover.mouseX)) : w.fmt(w.tAt(hover.mouseX))
                    color: "white"; font.pixelSize: 10; font.features: { "tnum": 1 }
                }
            }
        }

        // cabeza de reproducción
        Item {
            x: w.xOf(w.shownPos)
            visible: x >= -6 && x <= area.width + 6
            height: area.height
            Rectangle { x: -4; width: 8; height: parent.height; radius: 4; color: Qt.rgba(1, 1, 1, 0.16) }
            Rectangle { x: -1; width: 2; height: parent.height; radius: 1; color: "white" }
            Rectangle { x: -5; y: -5; width: 10; height: 10; radius: 5; color: "white" }
        }

        // pulsar: escuchar desde ahí; arrastrar (con zoom): mover la vista
        MouseArea {
            id: hover
            anchors.fill: parent
            hoverEnabled: true
            property bool dragging: false
            property real pressX: 0
            property real startView: 0
            cursorShape: dragging ? Qt.ClosedHandCursor : Qt.PointingHandCursor
            acceptedButtons: Qt.LeftButton | Qt.RightButton
            onPressed: (m) => {
                if (m.button === Qt.RightButton) {          // Inicio y Fin aquí
                    if (w.canTrim) {
                        trimMenu.at = w.tAt(m.x)
                        trimMenu.showAt(area, Math.min(m.x, area.width - trimMenu.width), m.y)
                    }
                    return
                }
                pressX = m.x; startView = w.viewStart; dragging = false
            }
            onPositionChanged: (m) => {
                if (!pressed || !w.zoomed || !(pressedButtons & Qt.LeftButton)) return
                if (!dragging && Math.abs(m.x - pressX) > 4) { dragging = true; zoomAnim.stop(); w.follow = false }
                if (dragging) w.viewStart = w.clampStart(startView - (m.x - pressX) / area.width * w.viewLen)
            }
            onReleased: (m) => {
                if (m.button === Qt.RightButton) return
                var t = w.tAt(Math.max(0, Math.min(m.x, area.width)))
                if (!dragging && (m.modifiers & Qt.AltModifier) && w.canTrim) {
                    // ⌥ + clic: Inicio; ⌥⇧ + clic: Fin
                    if (m.modifiers & Qt.ShiftModifier) w.endAt(t)
                    else w.startAt(t)
                } else if (!dragging) { w.follow = true; w.seek(t) }
                dragging = false
            }
            onCanceled: dragging = false
            // rueda / dos dedos: vertical acerca o aleja, horizontal mueve la vista
            property real lastWheel: 0
            property bool horiz: false
            onWheel: (e) => {
                var dx = e.pixelDelta.x !== 0 || e.pixelDelta.y !== 0 ? e.pixelDelta.x : e.angleDelta.x / 3
                var dy = e.pixelDelta.x !== 0 || e.pixelDelta.y !== 0 ? e.pixelDelta.y : e.angleDelta.y / 3
                if ((e.modifiers & Qt.ShiftModifier) && dx === 0) { dx = dy; dy = 0 }
                // un gesto no cambia de eje a medias
                var now = Date.now()
                if (now - lastWheel > 220) horiz = Math.abs(dx) > Math.abs(dy)
                lastWheel = now
                if (horiz) {
                    if (!w.zoomed) { e.accepted = false; return }
                    w.panBy(dx)
                } else {
                    var up = e.inverted ? -dy : dy          // dedos (o rueda) hacia arriba: acercar
                    if (up !== 0) w.zoomAt(Math.exp(up * 0.006), e.x)
                }
            }
        }
        PinchHandler {
            id: pinchH
            target: null
            property real last: 1
            onActiveChanged: last = 1
            onActiveScaleChanged: {
                var f = activeScale / last
                last = activeScale
                if (f > 0 && Math.abs(f - 1) > 1e-4) w.zoomAt(f, centroid.position.x)
            }
        }

        GridEdit {
            id: gridEd
            objectName: "gridEdit"
            anchors.fill: parent
            visible: w.gridEdit && w.original && !w.covered
            wv: w
            info: w.gridInfo
            onShift: (dt, grabbed) => w.gridShift(dt, grabbed)
            onStretch: (f, t) => w.gridStretch(f, t)
            onDownbeat: (t) => w.gridDownbeat(t)
            onSeek: (t) => { w.follow = true; w.seek(t) }
        }

        // con zoom, si la vista se ha quedado atrás mientras suena: volver al cursor
        Rectangle {
            id: back
            readonly property bool ahead: w.shownPos > w.viewStart + w.viewLen
            visible: opacity > 0
            opacity: w.zoomed && w.playing && !w.follow && !w.inView(w.shownPos) ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: 160 } }
            anchors.verticalCenter: parent.verticalCenter
            x: ahead ? parent.width - width - 8 : 8
            width: backRow.implicitWidth + 20; height: 28; radius: 14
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
            MouseArea { id: backMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: w.followNow() }
        }
    }

    // ---- Inicio y Fin: lo de fuera, apagado; y las dos marcas
    Rectangle {
        visible: w.canTrim && width > 0.5
        x: 0; y: 0
        width: Math.max(0, Math.min(w.xOf(startMark.t), w.width))
        height: area.y + area.height + 14
        color: Qt.rgba(0.02, 0.02, 0.05, 0.55)
    }
    Rectangle {
        visible: w.canTrim && width > 0.5
        x: Math.max(0, Math.min(w.xOf(endMark.t), w.width))
        y: 0; width: w.width - x
        height: area.y + area.height + 14
        color: Qt.rgba(0.02, 0.02, 0.05, 0.55)
    }
    TrimMark { id: startMark; which: "start"; t: dragging ? dragT : w.trimStart }
    TrimMark { id: endMark; which: "end"; t: dragging ? dragT : w.trimEnd }

    component TrimMark: Item {
        id: mk
        property string which: "start"
        property real t: 0
        property bool dragging: false
        property real dragT: 0
        property int dragBar: 0
        readonly property bool isStart: which === "start"
        readonly property bool moved: isStart ? w.trimStart > 1e-3 : w.trimEnd < w.duration - 1e-3
        readonly property bool hot: dragging || grip.containsMouse || pillMa.containsMouse
        // sin recortar y sin el ratón encima, la etiqueta se queda en una pestañita: si no,
        // tapaba el «1» de la regla (y el principio de la onda); al pasar el ratón se ve entera
        readonly property bool full: moved || hot
        visible: w.canTrim && x >= -8 && x <= w.width + 8
        x: Math.max(0, Math.min(w.xOf(t), w.width))
        y: 30
        height: area.y + area.height + 14 - 30
        opacity: moved || hot ? 1 : 0.5
        Behavior on opacity { NumberAnimation { duration: 140 } }
        // la línea
        Rectangle {
            x: mk.isStart ? 0 : -2; width: 2; height: parent.height; radius: 1
            color: "#ffd166"
        }
        // la etiqueta (Inicio hacia dentro, Fin hacia dentro)
        Rectangle {
            id: pill
            objectName: "trimPill_" + mk.which
            y: area.y - 30 + 4
            x: mk.isStart ? 0 : -width
            width: mk.full ? pillTxt.implicitWidth + 14 : 5
            Behavior on width { NumberAnimation { duration: 120; easing.type: Easing.OutCubic } }
            height: 20
            topLeftRadius: mk.isStart ? 0 : 7; bottomLeftRadius: mk.isStart ? 0 : 7
            topRightRadius: mk.isStart ? 7 : 0; bottomRightRadius: mk.isStart ? 7 : 0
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
                onPressed: (m) => mk.grab(mapToItem(w, m.x, m.y).x, m.modifiers)
                onPositionChanged: (m) => { if (pressed) mk.drag(mapToItem(w, m.x, m.y).x, m.modifiers) }
                onReleased: mk.drop()
                onCanceled: mk.dragging = false
            }
            ToolTipLite {
                anchors.horizontalCenter: undefined
                x: mk.isStart ? 0 : pill.width - width
                text: mk.isStart ? "Dónde empieza la versión (I) · ⇧: de 4 en 4 compases"
                                 : "Dónde acaba la versión (F) · ⇧: de 4 en 4 compases"
                show: (pillMa.containsMouse || grip.containsMouse) && !mk.dragging
            }
        }
        // mientras se arrastra: lo que va a durar
        Rectangle {
            visible: mk.dragging
            y: pill.y + pill.height + 4
            x: mk.isStart ? 0 : -width
            width: durTxt.implicitWidth + 12; height: 18; radius: 6
            color: Qt.rgba(0, 0, 0, 0.6)
            Text {
                id: durTxt; anchors.centerIn: parent
                text: "Dura " + w.fmt(mk.isStart ? w.trimEnd - mk.dragT : mk.dragT - w.trimStart)
                color: "white"; font.pixelSize: 10; font.features: { "tnum": 1 }
            }
        }
        // agarre a lo largo de la línea (un clic sin arrastrar escucha desde ahí)
        MouseArea {
            id: grip
            x: -6; width: 12; height: parent.height
            hoverEnabled: true
            cursorShape: Qt.SizeHorCursor
            property real pressX: 0               // (en la onda: la marca se mueve al arrastrar)
            property bool moved: false
            onPressed: (m) => {
                pressX = mapToItem(w, m.x, m.y).x; moved = false
                mk.grab(pressX, m.modifiers)
            }
            onPositionChanged: (m) => {
                if (!pressed) return
                var x = mapToItem(w, m.x, m.y).x
                if (Math.abs(x - pressX) >= 3) moved = true
                if (moved) mk.drag(x, m.modifiers)
            }
            onReleased: (m) => {
                if (!moved) {                             // clic: escuchar desde ahí
                    mk.dragging = false
                    w.follow = true
                    w.seek(w.tAt(Math.max(0, Math.min(pressX, w.width))))
                } else mk.drop()
            }
            onCanceled: mk.dragging = false
        }
        property real grabDx: 0             // dónde se ha cogido, respecto a la línea
        function grab(px, mods) {
            zoomAnim.stop()
            grabDx = px - w.xOf(t)
            var s = w.snapTrim(t, which, false)
            dragT = t; dragBar = s.bar
            dragging = true
        }
        function drag(px, mods) {
            var s = w.snapTrim(w.tAt(Math.max(0, Math.min(px - grabDx, w.width))), which,
                               (mods & Qt.ShiftModifier) !== 0)
            dragT = s.t; dragBar = s.bar
        }
        function drop() {
            if (!dragging) return
            if (isStart) w.startAt(dragT); else w.endAt(dragT)
            dragging = false
        }
    }

    GlassMenu {
        id: trimMenu
        property real at: 0
        width: 200
        title: w.fmt(at)
        actions: [{ key: "start", label: "Empezar aquí" }, { key: "end", label: "Acabar aquí" }]
                 .concat(w.trimmed ? [{ key: "clear", label: "Quitar recorte" }] : [])
        onChosen: (k) => k === "start" ? w.startAt(at) : k === "end" ? w.endAt(at) : w.clearTrim()
    }

    // ---- la canción entera con la ventana que se ve (solo con zoom)
    Item {
        id: ov
        visible: w.zoomed
        anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom
        height: 22
        function tOf(x) { return x / width * w.duration }
        function xOf(t) { return t / Math.max(w.duration, 0.001) * width }
        Rectangle { anchors.fill: parent; radius: 7; color: Qt.rgba(0, 0, 0, 0.16); border.color: Qt.rgba(1, 1, 1, 0.08) }
        // partes, en una línea de color
        Repeater {
            model: w.sections
            Rectangle {
                required property var modelData
                x: ov.xOf(modelData.start) + 1; width: Math.max(ov.xOf(modelData.length) - 2, 1)
                y: 1; height: 2; radius: 1
                color: modelData.color; opacity: 0.8
            }
        }
        WaveImage {
            visible: !w.covered
            anchors.fill: parent; anchors.topMargin: 3; anchors.bottomMargin: 1
            t0: 0; t1: w.duration
            version: w.version; opacity: 0.55
        }
        Rectangle {
            id: ovWin
            x: ov.xOf(w.viewStart)
            width: Math.max(ov.xOf(w.viewLen), 6)
            height: parent.height; radius: 6
            color: Qt.rgba(1, 1, 1, ovMa.containsMouse || ovMa.pressed ? 0.20 : 0.13)
            border.color: Qt.rgba(1, 1, 1, 0.65); border.width: 1
        }
        Rectangle {
            visible: w.canTrim && w.trimmed
            width: ov.xOf(w.trimStart); height: parent.height; radius: 7
            color: Qt.rgba(0.02, 0.02, 0.05, 0.6)
        }
        Rectangle {
            visible: w.canTrim && w.trimmed
            x: ov.xOf(w.trimEnd); width: parent.width - x; height: parent.height; radius: 7
            color: Qt.rgba(0.02, 0.02, 0.05, 0.6)
        }
        Rectangle { x: ov.xOf(w.shownPos) - 0.75; width: 1.5; height: parent.height; color: "white" }
        MouseArea {
            id: ovMa
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor
            property real grab: 0.5                 // dónde se ha cogido la ventana (0..1)
            function moveTo(x) { w.viewStart = w.clampStart(ov.tOf(x) - grab * w.viewLen) }
            onPressed: (m) => {
                zoomAnim.stop()
                w.follow = false
                var inside = m.x >= ovWin.x && m.x <= ovWin.x + ovWin.width
                grab = inside ? (ov.tOf(m.x) - w.viewStart) / w.viewLen : 0.5
                moveTo(m.x)
            }
            onPositionChanged: (m) => { if (pressed) moveTo(m.x) }
            onWheel: (e) => { e.accepted = false }
        }
    }
}
