import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Effects

ApplicationWindow {
    id: win
    width: 1280; height: 820
    minimumWidth: 1040; minimumHeight: 680
    visible: true
    title: "VipLive"
    color: "#0c0b12"
    flags: Qt.Window | Qt.ExpandedClientAreaHint | Qt.NoTitleBarBackgroundHint
    // el contenido llega hasta arriba (debajo de los botones de la ventana)
    topPadding: 0; leftPadding: 0; rightPadding: 0; bottomPadding: 0

    readonly property var cur: vl.cur
    readonly property bool hasSong: cur.status !== "none"
    readonly property bool ready: cur.status === "lista" || cur.status === "exportada"
    readonly property real side: Math.round(Math.max(240, Math.min(300, width * 0.23)))
    readonly property bool compact: height < 820       // ventana baja: todo más apretado
    readonly property real coverSize: compact ? 112 : 148
    readonly property real gap: 28

    function toast(msg) { toastText.text = msg; toastBox.shown = true; toastTimer.restart() }
    // cerrar (o ⌘Q) mientras se exporta: el archivo se quedaría a medias
    property bool quitAnyway: false
    onClosing: (close) => {
        if (vl.busy && !quitAnyway) {
            close.accepted = false
            quitAsk.shown = true
        }
    }
    Connections {
        target: vl
        function onToast(msg) { win.toast(msg) }
        function onAskOverwrite(n) { overwrite.count = n; overwrite.shown = true }
    }
    readonly property var watch: vl.watch

    // mashup: una canción (carátula, «Voz»/«Base» y nombre) y un control con su etiqueta
    component SongPill: Rectangle {
        id: pill
        property string label
        property string name
        property string cover
        property real maxWidth: 300
        height: 32; radius: 16
        width: Math.min(pillRow.implicitWidth + 20, maxWidth)
        color: Qt.rgba(1, 1, 1, 0.10)
        border.color: Qt.rgba(1, 1, 1, 0.16)
        Row {
            id: pillRow
            x: 5; anchors.verticalCenter: parent.verticalCenter
            spacing: 8
            RoundImage { width: 22; height: 22; radius: 11; source: pill.cover; sourceSize: Qt.size(44, 44); anchors.verticalCenter: parent.verticalCenter }
            Text { text: pill.label; color: Qt.rgba(1, 1, 1, 0.66); font.pixelSize: 12; font.weight: Font.DemiBold; anchors.verticalCenter: parent.verticalCenter }
            Text {
                text: pill.name; color: "white"; font.pixelSize: 13; font.weight: Font.DemiBold
                width: Math.min(implicitWidth, 200, pill.maxWidth - x - 25); elide: Text.ElideRight
                anchors.verticalCenter: parent.verticalCenter
            }
        }
    }
    component Labeled: Row {
        property alias text: lbl.text
        spacing: 8
        Text { id: lbl; color: Qt.rgba(1, 1, 1, 0.6); font.pixelSize: 12; anchors.verticalCenter: parent.verticalCenter }
    }

    Shortcut { sequence: "Space"; enabled: !overwrite.shown && !quitAsk.shown; onActivated: vl.togglePlay() }
    Shortcut { sequence: "G"; onActivated: vl.markOne() }
    // Editar rejilla (R): ← → la mueven 1 ms (⇧: 10 ms), T es Tap
    Shortcut { sequence: "R"; enabled: win.ready && win.cur.kind !== "mashup"; onActivated: vl.toggleGridEdit() }
    Shortcut { sequence: "Left"; enabled: vl.gridEdit; onActivated: vl.gridNudgeMs(-1) }
    Shortcut { sequence: "Right"; enabled: vl.gridEdit; onActivated: vl.gridNudgeMs(1) }
    Shortcut { sequence: "Shift+Left"; enabled: vl.gridEdit; onActivated: vl.gridNudgeMs(-10) }
    Shortcut { sequence: "Shift+Right"; enabled: vl.gridEdit; onActivated: vl.gridNudgeMs(10) }
    Shortcut { sequence: "T"; enabled: vl.gridEdit; onActivated: vl.gridTap() }
    Shortcut { sequences: [StandardKey.Open]; onActivated: vl.openFiles() }
    Shortcut { sequence: "Ctrl+E"; onActivated: vl.exportCurrent() }
    Shortcut { sequence: "Ctrl+Shift+E"; enabled: vl.readyCount > 1 && !vl.busy; onActivated: vl.exportAll() }
    Shortcut { sequences: ["Up"]; onActivated: vl.step(-1) }
    Shortcut { sequences: ["Down"]; onActivated: vl.step(1) }
    Shortcut { sequence: "1"; enabled: win.ready; onActivated: vl.presetAt(0) }
    Shortcut { sequence: "2"; enabled: win.ready; onActivated: vl.presetAt(1) }
    Shortcut { sequence: "3"; enabled: win.ready; onActivated: vl.presetAt(2) }
    Shortcut { sequence: "4"; enabled: win.ready; onActivated: vl.presetAt(3) }
    Shortcut { sequence: "5"; enabled: win.ready; onActivated: vl.presetAt(4) }
    Shortcut { sequence: "6"; enabled: win.ready; onActivated: vl.presetAt(5) }
    Shortcut { sequence: "D"; enabled: win.ready; onActivated: vl.cycleVariant() }
    Shortcut { sequence: "X"; enabled: win.ready; onActivated: vl.toggleKind() }
    Shortcut { sequence: "O"; enabled: win.ready; onActivated: vl.toggleOriginal() }
    Shortcut { sequence: "V"; enabled: win.ready; onActivated: vl.toggleLanesView() }
    // Inicio y Fin donde está el cursor (la O ya es versión ↔ original)
    Shortcut { sequence: "I"; enabled: win.ready && !vl.original; onActivated: vl.trimHere("start") }
    Shortcut { sequence: "F"; enabled: win.ready && !vl.original; onActivated: vl.trimHere("end") }
    Shortcut { sequence: "Ctrl+,"; onActivated: sheet.open = !sheet.open }
    Shortcut { sequences: [StandardKey.Undo]; onActivated: vl.undo() }
    Shortcut { sequences: [StandardKey.Redo]; onActivated: vl.redo() }
    // zoom de la onda
    Shortcut { sequences: ["+", "=", StandardKey.ZoomIn]; enabled: wave.visible; onActivated: wave.zoomIn() }
    Shortcut { sequences: ["-", StandardKey.ZoomOut]; enabled: wave.visible; onActivated: wave.zoomOut() }
    Shortcut { sequences: ["0", "Ctrl+0"]; enabled: wave.visible; onActivated: wave.fit() }
    Shortcut { sequence: "M"; enabled: vl.count > 1; onActivated: vl.mix.state === "idle" ? vl.mixWithNext(-1) : vl.stopMix() }
    Shortcut { sequences: ["?", "Shift+?", StandardKey.HelpContents]; onActivated: help.shown = !help.shown }
    Shortcut { sequence: "Esc"; onActivated: { if (vl.gridEdit && !sheet.open && !help.shown && !overwrite.shown && !quitAsk.shown) vl.setGridEdit(false); sheet.open = false; overwrite.shown = false; quitAsk.shown = false; help.shown = false; vl.stopMix() } }

    Backdrop {
        id: backdrop
        anchors.fill: parent
        anchors.margins: -80
        colors: win.cur.palette || ["#7c3aed", "#2563eb", "#db2777"]
        cover: win.cur.cover || ""
        veil: win.cur.veil || 0
        level: vl.level
    }

    // arrastrar la ventana desde la franja de arriba (no hay barra de título)
    Item {
        anchors.left: parent.left; anchors.right: parent.right
        height: 38; z: 50
        DragHandler { target: null; onActiveChanged: if (active) win.startSystemMove() }
    }

    // ------------------------------------------------------------------ barra lateral
    Glass {
        id: sidebar
        backdrop: backdrop
        x: 10; y: 10
        width: win.side; height: parent.height - 20
        radius: 26

        RowLayout {
            id: sideHead
            x: 18; y: 46; width: parent.width - 36
            Text { text: "Canciones"; color: "white"; font.pixelSize: 20; font.weight: Font.Bold; Layout.fillWidth: true }
            GlassButton {
                id: listBtn
                visible: vl.count > 0
                icon: "trash"; size: 30; iconSize: 15; tip: listMenu.opened ? "" : "Quitar canciones de la lista"
                onClicked: listMenu.showAt(listBtn, listBtn.width - listMenu.width, listBtn.height + 6)
            }
            GlassButton { icon: "plus"; size: 30; iconSize: 16; tip: "Añadir canciones (⌘O)"; onClicked: vl.openFiles() }
        }
        GlassMenu {
            id: listMenu
            actions: [{key: "exported", label: "Quitar las ya exportadas"},
                      {key: "all", label: "Vaciar la lista", danger: true}]
            onChosen: (k) => k === "all" ? vl.clearList() : vl.removeExported()
        }
        GlassMenu {
            id: rowMenu
            objectName: "rowMenu"
            property int row: -1
            property bool hasOut: false
            property bool hasNext: false
            property bool canMash: false
            property bool canSplit: false
            property bool isMash: false
            property bool canThird: false
            property Item at: null
            property real px: 0
            property real py: 0
            width: 270
            actions: (canMash ? [{key: "mashup", label: "Mashup con…"}, {key: "transition", label: "Transición a…"}] : [])
                     .concat(canThird ? [{key: "third", label: "Añadir una tercera canción…"}] : [])
                     .concat(hasNext ? [{key: "mix", label: "Escuchar la mezcla con la siguiente"}] : [])
                     .concat(canSplit ? [{key: "stems", label: "Separar en stems"}] : [])
                     .concat(hasOut ? [{key: "out", label: isMash ? "Mostrar el mashup exportado" : "Mostrar la versión exportada"}] : [])
                     .concat([{key: "finder", label: isMash ? "Mostrar la canción de la voz en el Finder" : "Mostrar el original en el Finder"},
                              {key: "remove", label: "Quitar de la lista", danger: true}])
            onChosen: (k) => {
                if (k === "mashup" || k === "transition") {
                    mashMenu.voice = row
                    mashMenu.mode = k
                    mashMenu.actions = vl.mashCandidates(row).map(c => ({key: String(c.row), label: c.title}))
                    mashMenu.showAt(at, px, py)
                } else if (k === "third") {
                    mashMenu.voice = row
                    mashMenu.mode = "third"
                    mashMenu.actions = vl.thirdCandidates(row).map(c => ({key: String(c.row), label: c.title}))
                    mashMenu.showAt(at, px, py)
                } else if (k === "mix") vl.mixWithNext(row)
                else if (k === "stems") vl.separateAt(row)
                else if (k === "out") vl.revealExported(row)
                else if (k === "finder") vl.revealSong(row)
                else vl.removeAt(row)
            }
        }
        // «Mashup con…»: la voz de la canción elegida sobre la base de otra de la lista;
        // «Transición a…»: pasar de esta a otra (cambio de tempo); y la tercera canción
        GlassMenu {
            id: mashMenu
            objectName: "mashMenu"
            property int voice: -1
            property string mode: "mashup"
            width: 290
            title: mode === "transition" ? "Pasar de esta a… (cambio de tempo)"
                 : mode === "third" ? "Después de B, entra…" : "Su voz sobre la base de…"
            onChosen: (k) => mode === "transition" ? vl.makeTransition(voice, parseInt(k))
                           : mode === "third" ? vl.addThirdSong(voice, parseInt(k))
                           : vl.makeMashup(voice, parseInt(k))
        }

        // carpeta vigilada: lo nuevo que llegue se prepara y se exporta solo
        Rectangle {
            id: watchPill
            visible: win.watch.on
            anchors.top: sideHead.bottom; anchors.topMargin: 12
            x: 18
            width: Math.min(watchRow.implicitWidth + 24, parent.width - 36)
            height: 28; radius: 14
            color: Qt.rgba(1, 1, 1, watchMa.containsMouse ? 0.16 : 0.09)
            border.color: Qt.rgba(1, 1, 1, 0.14)
            Behavior on color { ColorAnimation { duration: 140 } }
            Row {
                id: watchRow
                x: 12; anchors.verticalCenter: parent.verticalCenter
                spacing: 7
                Rectangle {
                    id: watchDot
                    width: 7; height: 7; radius: 3.5
                    anchors.verticalCenter: parent.verticalCenter
                    color: "#7ee2a8"
                    SequentialAnimation on opacity {
                        running: watchPill.visible; loops: Animation.Infinite
                        NumberAnimation { to: 0.35; duration: 1100; easing.type: Easing.InOutSine }
                        NumberAnimation { to: 1.0; duration: 1100; easing.type: Easing.InOutSine }
                    }
                }
                Text {
                    width: Math.min(implicitWidth, win.side - 36 - 24 - 14)
                    elide: Text.ElideRight
                    anchors.verticalCenter: parent.verticalCenter
                    text: "Vigilando " + win.watch.name + (win.watch.waiting > 0 ? " · " + win.watch.waiting + " en curso" : "")
                    color: Qt.rgba(1, 1, 1, 0.85); font.pixelSize: 12; font.weight: Font.DemiBold
                }
            }
            MouseArea { id: watchMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: sheet.open = true }
            ToolTipLite {
                text: "Lo nuevo de " + win.watch.dirShort + " se exporta solo (" + win.watch.style + ", " + win.watch.fmt + ")"
                show: watchMa.containsMouse
            }
        }

        ListView {
            id: list
            objectName: "songList"
            anchors.top: watchPill.visible ? watchPill.bottom : sideHead.bottom; anchors.topMargin: watchPill.visible ? 8 : 12
            anchors.left: parent.left; anchors.right: parent.right
            anchors.bottom: exportAll.visible ? exportAll.top : parent.bottom
            anchors.leftMargin: 10; anchors.rightMargin: 10; anchors.bottomMargin: 10
            model: vl.songs
            clip: true
            spacing: 2
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded; width: 7 }

            delegate: Item {
                id: row
                required property int index
                required property string title
                required property string subtitle
                required property string status
                required property real progress
                required property string cover
                required property string outFile
                required property int mix
                required property bool mashup
                required property string cover2
                required property string mixTo
                required property bool exporting
                readonly property bool sel: index === vl.currentIndex
                width: list.width; height: 60
                // el botón de mezcla asoma sobre la fila siguiente: esta va delante
                z: rowMa.containsMouse || joinMa.containsMouse ? 2 : 1

                Rectangle {
                    anchors.fill: parent; radius: 14
                    color: row.sel ? Qt.rgba(1, 1, 1, 0.17) : (rowMa.containsMouse ? Qt.rgba(1, 1, 1, 0.07) : "transparent")
                    border.color: row.sel ? Qt.rgba(1, 1, 1, 0.18) : "transparent"
                    Behavior on color { ColorAnimation { duration: 140 } }
                }
                RoundImage {
                    id: thumb
                    x: 9; anchors.verticalCenter: parent.verticalCenter
                    width: 42; height: 42; radius: 9
                    source: row.cover
                    sourceSize: Qt.size(84, 84)
                }
                // mashup: la carátula de la base, pequeña, encima
                Rectangle {
                    visible: row.mashup
                    x: thumb.x + thumb.width - 18; y: thumb.y + thumb.height - 18
                    width: 24; height: 24; radius: 7
                    color: "#16141e"
                    RoundImage {
                        anchors.fill: parent; anchors.margins: 2; radius: 5
                        source: row.cover2
                        sourceSize: Qt.size(48, 48)
                    }
                }
                Column {
                    anchors.left: thumb.right; anchors.leftMargin: 11
                    anchors.right: badge.left; anchors.rightMargin: 8
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 3
                    Text { width: parent.width; text: row.title; elide: Text.ElideRight; color: "white"; font.pixelSize: 13; font.weight: Font.DemiBold }
                    // (en la fila elegida, más claro: su fondo también lo es)
                    Text { width: parent.width; text: row.subtitle; elide: Text.ElideRight; color: Qt.rgba(1, 1, 1, row.sel ? 0.86 : 0.74); font.pixelSize: 11 }
                    Rectangle {
                        visible: row.status === "analizando"
                        width: parent.width; height: 3; radius: 1.5
                        color: Qt.rgba(1, 1, 1, 0.15)
                        Rectangle { width: parent.width * row.progress; height: 3; radius: 1.5; color: "white"
                            Behavior on width { NumberAnimation { duration: 300 } } }
                    }
                }
                Item {
                    id: badge
                    width: 22; height: 22
                    anchors.right: parent.right; anchors.rightMargin: 10
                    anchors.verticalCenter: parent.verticalCenter
                    Spinner { anchors.centerIn: parent; size: 15; visible: (row.status === "analizando" || row.exporting) && !rowMa.containsMouse }
                    Icon { anchors.centerIn: parent; name: "check"; size: 16; color: "#7ee2a8"; visible: row.status === "exportada" && !row.exporting && !rowMa.containsMouse }
                    Icon { anchors.centerIn: parent; name: "warn"; size: 16; color: "#ffb340"; visible: row.status === "error" && !rowMa.containsMouse }
                    GlassButton {
                        anchors.centerIn: parent
                        visible: rowMa.containsMouse && !row.exporting
                        icon: "close"; size: 22; iconSize: 11
                        tip: "Quitar de la lista"
                        onClicked: vl.removeAt(row.index)
                    }
                }
                Item {
                    id: dragProxy
                    width: 1; height: 1
                    Drag.active: rowMa.drag.active
                    Drag.dragType: Drag.Automatic
                    Drag.supportedActions: Qt.CopyAction
                    Drag.mimeData: ({"text/uri-list": row.outFile})
                    Drag.hotSpot.x: 21; Drag.hotSpot.y: 21
                }
                ToolTipLite {
                    text: "Arrástrala a rekordbox o al Finder"
                    show: row.outFile !== "" && hoverTimer.done && !rowMa.drag.active
                }
                Timer {
                    id: hoverTimer
                    property bool done: false
                    interval: 900
                    running: rowMa.containsMouse && row.outFile !== ""
                    onTriggered: done = true
                    onRunningChanged: if (!running) done = false
                }
                MouseArea {
                    id: rowMa
                    anchors.fill: parent
                    hoverEnabled: true
                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                    z: -1
                    // la versión exportada se arrastra a rekordbox, al Finder…
                    drag.target: row.outFile !== "" ? dragProxy : null
                    drag.threshold: 8
                    onPressed: if (row.outFile !== "") thumb.grabToImage(r => dragProxy.Drag.imageSource = r.url, Qt.size(42, 42))
                    onReleased: { dragProxy.x = 0; dragProxy.y = 0 }
                    onClicked: (ev) => {
                        if (ev.button === Qt.RightButton) {
                            rowMenu.row = row.index
                            rowMenu.hasOut = row.outFile !== ""
                            rowMenu.hasNext = row.mix > 0
                            rowMenu.isMash = row.mashup
                            rowMenu.canMash = !row.mashup && vl.mashCandidates(row.index).length > 0
                            rowMenu.canThird = row.mashup && vl.thirdCandidates(row.index).length > 0
                            rowMenu.canSplit = !row.mashup && (row.status === "lista" || row.status === "exportada")
                            rowMenu.at = row; rowMenu.px = ev.x; rowMenu.py = ev.y
                            rowMenu.showAt(row, ev.x, ev.y)
                        } else vl.select(row.index)
                    }
                }
                // «Mezcla»: entre esta canción y la siguiente, al pasar el ratón
                Rectangle {
                    id: joinPill
                    readonly property bool ok: row.mix === 2
                    readonly property bool active: vl.mix.state !== "idle" && vl.mix.row === row.index
                    visible: row.mix > 0 && (rowMa.containsMouse || joinMa.containsMouse || active)
                    anchors.horizontalCenter: parent.horizontalCenter
                    y: parent.height - height / 2 + list.spacing / 2
                    height: 20; radius: 10
                    width: joinRow.implicitWidth + 18
                    color: active ? "#8b5cf6" : Qt.rgba(0.17, 0.16, 0.23, joinMa.containsMouse && ok ? 1 : 0.94)
                    border.color: Qt.rgba(1, 1, 1, joinMa.containsMouse && ok ? 0.4 : 0.2)
                    Row {
                        id: joinRow
                        anchors.centerIn: parent
                        spacing: 5
                        opacity: joinPill.ok ? 1 : 0.5
                        Icon { name: joinPill.active && vl.mix.playing ? "pause" : "mix"; size: 12; anchors.verticalCenter: parent.verticalCenter }
                        Text { text: "Mezcla"; color: "white"; font.pixelSize: 10; font.weight: Font.DemiBold; anchors.verticalCenter: parent.verticalCenter }
                    }
                    MouseArea {
                        id: joinMa
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: joinPill.ok ? Qt.PointingHandCursor : Qt.ArrowCursor
                        onClicked: if (joinPill.ok) vl.mixWithNext(row.index)
                    }
                    ToolTipLite {
                        text: !joinPill.ok ? "Espera a que estén listas las dos"
                            : joinPill.active ? "Pausa / sigue (espacio)"
                            : row.mixTo !== "" ? "Escuchar cómo pasa a la siguiente canción, «" + row.mixTo + "» (M)"
                            : "Escuchar cómo pasa a la siguiente (M)"
                        show: joinMa.containsMouse
                    }
                }
            }
        }

        Column {
            visible: vl.count === 0
            anchors.centerIn: parent
            spacing: 6
            width: parent.width - 60
            Text { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: "Aún no hay canciones"; color: Qt.rgba(1, 1, 1, 0.75); font.pixelSize: 14; font.weight: Font.DemiBold }
            Text { width: parent.width; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap; text: win.watch.on ? "Las nuevas de " + win.watch.name + " aparecerán aquí" : "Arrástralas a la ventana"; color: Qt.rgba(1, 1, 1, 0.62); font.pixelSize: 12 }
        }

        GlassButton {
            id: exportAll
            visible: vl.readyCount > 1
            enabled: !vl.busy
            anchors.bottom: parent.bottom; anchors.bottomMargin: 16
            anchors.horizontalCenter: parent.horizontalCenter
            width: parent.width - 32
            size: 38
            icon: "share"
            text: "Exportar todas (" + vl.readyCount + ")"
            onClicked: vl.exportAll()
        }
    }

    // ------------------------------------------------------------------ zona principal
    Item {
        id: mainArea
        anchors.left: sidebar.right; anchors.leftMargin: win.gap
        anchors.right: parent.right; anchors.rightMargin: win.gap - 10
        anchors.top: parent.top; anchors.bottom: parent.bottom
    }

    // vacío: invitación a soltar canciones
    Glass {
        id: empty
        backdrop: backdrop
        visible: !win.hasSong
        width: 460; height: emptyCol.implicitHeight + 80
        anchors.centerIn: mainArea
        radius: 32
        Column {
            id: emptyCol
            anchors.centerIn: parent
            spacing: 14
            Rectangle {
                anchors.horizontalCenter: parent.horizontalCenter
                width: 76; height: 76; radius: 38
                color: Qt.rgba(1, 1, 1, 0.12); border.color: Qt.rgba(1, 1, 1, 0.22)
                Icon { anchors.centerIn: parent; name: "music"; size: 34 }
            }
            Text { anchors.horizontalCenter: parent.horizontalCenter; text: "Suelta aquí tus canciones"; color: "white"; font.pixelSize: 24; font.weight: Font.Bold }
            Text {
                anchors.horizontalCenter: parent.horizontalCenter
                text: "MP3, WAV, FLAC, AIFF o M4A. También carpetas enteras."
                color: Qt.rgba(1, 1, 1, 0.6); font.pixelSize: 13
            }
            Item { width: 1; height: 4 }
            GlassButton {
                anchors.horizontalCenter: parent.horizontalCenter
                accent: true; size: 40; fontSize: 14
                icon: "plus"; text: "Elegir canciones…"
                onClicked: vl.openFiles()
            }
            GlassButton {
                visible: !win.watch.on
                anchors.horizontalCenter: parent.horizontalCenter
                size: 32; fontSize: 12; iconSize: 15
                icon: "eye"; text: "Vigilar una carpeta…"
                tip: "Lo que llegue a la carpeta se prepara y se exporta solo"
                onClicked: vl.setWatch(true)
            }
        }
    }

    // cabecera: carátula, título y datos
    Item {
        id: hero
        visible: win.hasSong
        anchors.left: mainArea.left; anchors.right: mainArea.right
        anchors.top: parent.top; anchors.topMargin: win.compact ? 34 : 44
        // con varios avisos, los datos ocupan más que la carátula: la cabecera crece
        // (si no, el título se sube bajo los botones de la ventana y los avisos tapan
        // lo de debajo)
        height: Math.max(win.coverSize, info.implicitHeight)

        RectangularShadow {
            anchors.fill: bigCover
            radius: 20; blur: 36; offset.y: 14; color: Qt.rgba(0, 0, 0, 0.5)
        }
        RoundImage {
            id: bigCover
            width: win.coverSize; height: win.coverSize; radius: win.compact ? 16 : 20
            source: win.cur.cover || ""
            sourceSize: Qt.size(296, 296)
        }
        Column {
            id: info
            anchors.left: bigCover.right; anchors.leftMargin: 26
            anchors.right: helpBtn.left; anchors.rightMargin: 16
            anchors.verticalCenter: parent.verticalCenter
            spacing: 6
            Text {
                width: parent.width
                text: win.cur.title || ""
                color: "white"; font.pixelSize: win.compact ? 26 : 32; font.weight: Font.Bold
                elide: Text.ElideRight
            }
            Text {
                width: parent.width
                visible: text !== ""
                text: win.cur.artist || ""
                color: Qt.rgba(1, 1, 1, 0.72); font.pixelSize: 17; font.weight: Font.Medium
                elide: Text.ElideRight
            }
            Item { width: 1; height: 6 }
            Row {
                id: chips
                spacing: 8
                visible: win.ready
                readonly property var tk: vl.tempoKey
                Chip {
                    id: bpmChip
                    text: chips.tk.tempoChanged ? chips.tk.origBpmText + " → " + chips.tk.bpmText + " BPM"
                                                : (win.cur.bpm || "") + " BPM"
                    highlight: !!chips.tk.tempoChanged
                    clickable: win.cur.kind !== "mashup"
                    tip: tkPop.opened || win.cur.kind === "mashup" ? "" : "Cambiar el tempo o el tono"
                    onClicked: tkPop.opened ? tkPop.close() : tkPop.open()
                }
                Chip {
                    text: chips.tk.keyChanged ? chips.tk.origKey.split(" · ")[0] + " → " + chips.tk.key
                                              : (win.cur.key || "")
                    highlight: !!chips.tk.keyChanged
                    clickable: win.cur.kind !== "mashup"
                    tip: tkPop.opened ? "" : (win.cur.keyTip || "")
                    visible: !!win.cur.key
                    onClicked: tkPop.opened ? tkPop.close() : tkPop.open()
                }
                Chip {
                    objectName: "durationChip"
                    text: vl.versionDuration > 0 ? (win.cur.versionLabel || "Live") + ": " + wave.fmt(vl.versionDuration) : (win.cur.duration || "")
                    highlight: vl.trimmed          // con Inicio o Fin: lo que dura recortada
                    tip: vl.trimmed ? "Recortada (entera dura " + wave.fmt(vl.duration) + ")" : ""
                }
            }
            Repeater {
                model: win.cur.warnings || []
                Row {
                    required property string modelData
                    width: info.width
                    spacing: 6
                    Icon { id: warnIcon; name: "warn"; size: 14; color: "#ffb340"; anchors.verticalCenter: parent.verticalCenter }
                    Text {
                        id: warnTxt
                        // los largos no pasan por debajo de «Ajustes»: se cortan y se leen enteros al pasar el ratón
                        width: parent.width - warnIcon.width - parent.spacing
                        text: modelData; color: "#ffd08a"; font.pixelSize: 12
                        elide: Text.ElideRight
                        HoverHandler { id: warnHover }
                        ToolTipLite {
                            anchors.horizontalCenter: undefined; x: 0
                            text: warnTxt.text; show: warnHover.hovered && warnTxt.truncated
                        }
                    }
                }
            }
        }

        // tempo y tono de la versión: se abre al pulsar los chips de BPM o tonalidad
        Popup {
            id: tkPop
            objectName: "tempoKeyPopup"
            parent: bpmChip
            x: 0; y: bpmChip.height + 8
            width: 360
            padding: 16
            background: Rectangle {
                radius: 18
                color: Qt.rgba(0.11, 0.10, 0.15, 0.96)
                border.color: Qt.rgba(1, 1, 1, 0.16)
            }
            contentItem: ColumnLayout {
                spacing: 10
                Text { text: "Tempo y tono de la versión"; color: "white"; font.pixelSize: 14; font.weight: Font.Bold }
                TempoKeyPanel { Layout.fillWidth: true }
            }
        }

        GlassButton {
            id: helpBtn
            anchors.right: settingsBtn.left; anchors.rightMargin: 8; anchors.top: parent.top
            icon: "help"; size: 34; iconSize: 17
            tip: "Atajos y gestos (?)"
            accessibleName: "Atajos y gestos"
            onClicked: help.shown = !help.shown
        }
        GlassButton {
            id: settingsBtn
            anchors.right: parent.right; anchors.top: parent.top
            icon: "sliders"; text: "Ajustes"; size: 34
            tip: "⌘,"
            accessibleName: "Ajustes"
            onClicked: sheet.open = !sheet.open
        }
    }

    // estilo (plantillas)
    Item {
        id: styles
        objectName: "styles"
        // una canción que no se pudo procesar no tiene estilos: solo el aviso y «Reintentar»
        visible: win.hasSong && win.cur.status !== "error"
        enabled: win.ready
        opacity: win.ready ? 1 : 0.45
        anchors.left: mainArea.left; anchors.right: mainArea.right
        anchors.top: hero.bottom; anchors.topMargin: win.compact ? 18 : 26
        readonly property bool ext: win.cur.kind === "extended" || win.cur.kind === "short"    // sin tarjetas
        readonly property bool mash: win.cur.kind === "mashup"
        readonly property var m: win.cur.mash || ({})
        readonly property bool seq: m.structure === "seq"
        readonly property bool trans: m.mode === "transition"
        readonly property bool three: (m.count || 2) > 2
        // tres canciones «Una base, dos voces»: la base de una y las voces de las otras dos
        readonly property bool base2: m.structure === "base"
        readonly property var roles: m.roles || []
        function role(i, letter) { return roles[i] === "base" ? "Base" : "Voz " + letter }
        readonly property var voiceLetters: ["A", "B", "C"].filter((x, i) => roles[i] === "voz")
        readonly property var kinds: ["live", "extended", "short"]
        readonly property var livePresets: vl.presets.filter(p => p.kind === "live")
        // tarjetas compactas (solo icono y nombre) si no caben bien con la descripción
        readonly property bool slim: win.compact || (width - 40) / Math.max(livePresets.length, 1) < 165
        // ventana estrecha: la fila de arriba (tipo, variantes, «Personalizado», «Aplicar a
        // todas») se aprieta para que quepa
        readonly property bool narrow: width < 900
        height: mash ? mashHead.height + 12 + mashOpts.height
              : ext ? styleHead.height : styleHead.height + 12 + (slim ? 46 : 76)
        Behavior on height { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }

        Row {
            id: styleHead
            visible: !styles.mash
            spacing: 10
            Segmented {
                anchors.verticalCenter: parent.verticalCenter
                model: ["Live Mashup", "Extended", "Corta"]
                itemHeight: 30; fontSize: styles.narrow ? 12 : 13
                currentIndex: Math.max(0, styles.kinds.indexOf(win.cur.kind || "live"))
                onActivated: (i) => vl.setKind(styles.kinds[i])
            }
            // variantes del estilo (sin tarjeta propia): Clásico corto / normal / largo y
            // Hype Intro normal / con intro de 4 / con final a capela (tecla D)
            Segmented {
                objectName: "variant"
                readonly property var vs: vl.variants[win.cur.base || ""] || []
                visible: win.cur.kind === "live" && vs.length > 0
                anchors.verticalCenter: parent.verticalCenter
                // estrecha: «Intro 4», «A capela»
                model: vs.map(v => styles.narrow ? v.label.replace("Intro de ", "Intro ").replace("Final a capela", "A capela") : v.label)
                itemHeight: 26; fontSize: 12
                currentIndex: win.cur.variant !== undefined ? win.cur.variant : -1
                onActivated: (i) => vl.pickVariant(i)
            }
            // la Corta: seguida (como las DJ pools, de serie) o con salto al último estribillo
            Segmented {
                objectName: "shortStyle"
                visible: win.cur.kind === "short"
                anchors.verticalCenter: parent.verticalCenter
                model: ["Seguida", "Con salto"]
                itemHeight: 26; fontSize: 12
                currentIndex: win.cur.preset === "Short Edit con salto" ? 1 : 0
                onActivated: (i) => vl.setPreset(i === 1 ? "Short Edit con salto" : "Short Edit")
            }
            Text {
                visible: styles.ext
                anchors.verticalCenter: parent.verticalCenter
                text: win.cur.kind === "short"
                      ? (win.cur.preset === "Short Edit con salto" ? "Estrofa, estribillo y salto al último"
                                                                    : "Un bloque seguido, con intro y final de batería y bajo")
                      : "Intro con ritmo y el tema entero hasta su final"
                color: Qt.rgba(1, 1, 1, 0.6); font.pixelSize: 12
            }
            Rectangle {
                visible: !!win.cur.custom
                anchors.verticalCenter: parent.verticalCenter
                height: 22; width: (styles.narrow ? 22 : customRow.implicitWidth + 16); radius: 11
                color: Qt.rgba(1, 1, 1, customMa.containsMouse ? 0.18 : 0.10)
                Row {
                    id: customRow; anchors.centerIn: parent; spacing: 5
                    Text { visible: !styles.narrow; text: "Personalizado"; color: Qt.rgba(1, 1, 1, 0.85); font.pixelSize: 11; font.weight: Font.DemiBold; anchors.verticalCenter: parent.verticalCenter }
                    Icon { name: "reset"; size: 11; anchors.verticalCenter: parent.verticalCenter }
                }
                MouseArea { id: customMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: vl.setPreset(win.cur.preset) }
                ToolTipLite { text: styles.narrow ? "Personalizado: volver al estilo sin cambios" : "Volver al estilo sin cambios"; show: customMa.containsMouse }
            }
            Rectangle {
                visible: vl.count > 1 && vl.params.intro_bars !== undefined
                anchors.verticalCenter: parent.verticalCenter
                height: 22; width: allTxt.implicitWidth + 16; radius: 11
                color: Qt.rgba(1, 1, 1, allMa.containsMouse ? 0.18 : 0.10)
                Text { id: allTxt; anchors.centerIn: parent; text: "Aplicar a todas"; color: Qt.rgba(1, 1, 1, 0.85); font.pixelSize: 11; font.weight: Font.DemiBold }
                MouseArea { id: allMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: vl.applyToAll() }
                ToolTipLite { text: "Usar este estilo y estos ajustes en todas las canciones de la lista"; show: allMa.containsMouse }
            }
        }

        // mashup: qué canción pone la voz y cuál la base, y cómo se cuadran
        Row {
            id: mashHead
            visible: styles.mash
            spacing: 8
            // con nombres largos y la ventana estrecha, las dos se acortan a la vez
            readonly property real pillMax: Math.max(styles.three ? 110 : 140, Math.min(300, (styles.width - 110 - mashInfoRow.implicitWidth) / (styles.three ? 3 : 2)))
            SongPill { label: styles.base2 ? styles.role(0, "A") : styles.seq || styles.trans ? "A" : "Voz"; name: styles.m.voice || ""; cover: styles.m.coverA || ""; maxWidth: mashHead.pillMax }
            GlassButton {
                visible: !styles.three
                icon: "swap"; size: 32; iconSize: 15
                anchors.verticalCenter: parent.verticalCenter
                tip: styles.seq || styles.trans ? "Cambiar el orden: B primero" : "Cambiar: la voz pasa a ser la base"
                enabled: !vl.busy
                onClicked: vl.swapMashup()
            }
            Text { visible: styles.three; text: styles.base2 ? "+" : "→"; color: Qt.rgba(1, 1, 1, 0.5); font.pixelSize: 14; anchors.verticalCenter: parent.verticalCenter }
            SongPill { label: styles.base2 ? styles.role(1, "B") : styles.seq || styles.trans ? "B" : "Base"; name: styles.m.base || ""; cover: styles.m.coverB || ""; maxWidth: mashHead.pillMax }
            Text { visible: styles.three; text: styles.base2 ? "+" : "→"; color: Qt.rgba(1, 1, 1, 0.5); font.pixelSize: 14; anchors.verticalCenter: parent.verticalCenter }
            SongPill { visible: styles.three; label: styles.base2 ? styles.role(2, "C") : "C"; name: styles.m.third || ""; cover: styles.m.coverC || ""; maxWidth: mashHead.pillMax }
            GlassButton {
                objectName: "thirdButton"
                visible: !styles.trans
                icon: styles.three ? "close" : "plus"; size: 32; iconSize: 14
                anchors.verticalCenter: parent.verticalCenter
                tip: styles.three ? "Quitar la tercera canción" : "Añadir una tercera canción"
                enabled: !vl.busy
                onClicked: {
                    if (styles.three) { vl.removeThirdSong(); return }
                    mashMenu.voice = vl.currentIndex
                    mashMenu.mode = "third"
                    mashMenu.actions = vl.thirdCandidates(vl.currentIndex).map(c => ({key: String(c.row), label: c.title}))
                    if (mashMenu.actions.length === 0) win.toast("Añade otra canción a la lista para hacer un mashup de tres")
                    else mashMenu.showAt(this, 0, height + 6)
                }
            }
            Item { width: 4; height: 1 }
            Row {
                id: mashInfoRow
                anchors.verticalCenter: parent.verticalCenter
                spacing: 6
                Icon {
                    visible: (!!styles.m.tempoFar || !!styles.m.keyClash) && !styles.three && !styles.trans
                    name: "warn"; size: 13; color: "#ffb340"
                    anchors.verticalCenter: parent.verticalCenter
                }
                Text {
                    id: mashInfo
                    text: (styles.m.tempo || "") + (styles.m.keyText ? "  ·  " + styles.m.keyText : "")
                    color: (styles.m.tempoFar || styles.m.keyClash) ? "#ffd08a" : Qt.rgba(1, 1, 1, 0.62)
                    font.pixelSize: 12
                    anchors.verticalCenter: parent.verticalCenter
                    HoverHandler { id: mashInfoHover }
                    ToolTipLite {
                        text: styles.three || styles.trans
                              ? "A " + (styles.m.bpmA || "") + " BPM " + (styles.m.keyA || "") + "  →  B " + (styles.m.bpmB || "") + " BPM " + (styles.m.keyB || "")
                                + (styles.three ? "  →  C " + (styles.m.bpmC || "") + " BPM " + (styles.m.keyC || "") : "")
                              : "Voz " + (styles.m.bpmA || "") + " BPM " + (styles.m.keyA || "") + "  →  base " + (styles.m.bpmB || "") + " BPM " + (styles.m.keyB || "")
                        show: mashInfoHover.hovered
                    }
                }
            }
        }
        Flow {
            id: mashOpts
            visible: styles.mash
            anchors.top: mashHead.bottom; anchors.topMargin: 12
            width: parent.width
            spacing: 18
            Labeled {
                visible: !styles.three
                text: "Tipo"
                Segmented {
                    objectName: "mashKind"
                    model: ["Mashup", "Transición"]
                    itemHeight: 30; fontSize: 12
                    currentIndex: styles.trans ? 1 : 0
                    accessibleName: "Mashup o transición"
                    onActivated: (i) => vl.setMashKind(i === 1 ? "transition" : "mashup")
                    HoverHandler { id: kindHover }
                    ToolTipLite {
                        text: "Mashup: las dos canciones mezcladas.\nTransición: una edición corta para cambiar de tempo en la sesión (A, el cambio y B)"
                        show: kindHover.hovered
                    }
                }
            }
            Text {
                visible: styles.trans
                height: 30; verticalAlignment: Text.AlignVCenter
                text: "A desde su estribillo, el cambio y B a su tempo · alarga A o B arrastrando sus bordes en Pistas"
                color: Qt.rgba(1, 1, 1, 0.6); font.pixelSize: 12
            }
            Labeled {
                visible: !styles.three && !styles.trans
                text: "Cómo"
                Segmented {
                    model: ["Voz de A sobre B", "Primero A, luego B"]
                    itemHeight: 30; fontSize: 12
                    currentIndex: styles.seq ? 1 : 0
                    accessibleName: "Estructura del mashup"
                    onActivated: (i) => vl.setMashParam("structure", i === 1 ? "seq" : "over")
                    HoverHandler { id: structHover }
                    ToolTipLite {
                        text: "Voz de A sobre B: la voz de A sobre la base de B y luego B.\nPrimero A, luego B: A tal cual, un puente y B desde su estribillo"
                              + (styles.m.structureAuto ? "\n(Elegido solo: con tempos lejanos, primero A y luego B)" : "")
                        show: structHover.hovered
                    }
                }
            }
            // tres canciones: seguidas o una base con las dos voces por turnos
            Labeled {
                visible: styles.three
                text: "Cómo"
                Segmented {
                    objectName: "threeMode"
                    model: ["Seguidas (A → B → C)", "Una base, dos voces"]
                    itemHeight: 30; fontSize: 12
                    currentIndex: styles.m.threeMode === "base" ? 1 : 0
                    accessibleName: "Cómo van las tres canciones"
                    onActivated: (i) => vl.setMashParam("structure", i === 1 ? "base" : "seq")
                    HoverHandler { id: threeHover }
                    ToolTipLite {
                        text: "Seguidas: A, B y C una tras otra, con un puente entre medias.\nUna base, dos voces: la base de una canción todo el rato y encima, por turnos, la voz de las otras dos; al final entra la de la base con su voz"
                        show: threeHover.hovered
                    }
                }
            }
            Labeled {
                visible: styles.three && styles.m.threeMode === "base"
                text: "Base"
                Segmented {
                    objectName: "baseSong"
                    model: ["A", "B", "C"]
                    itemHeight: 30; fontSize: 12
                    currentIndex: styles.m.baseSong !== undefined ? styles.m.baseSong : 1
                    accessibleName: "Qué canción pone la base"
                    onActivated: (i) => vl.setMashParam("base_song", i)
                    HoverHandler { id: baseHover }
                    ToolTipLite {
                        text: "Qué canción pone la base (batería, bajo y melodía); las otras dos ponen la voz.\nDe serie, la del tempo del medio: así las voces se estiran menos"
                              + (styles.m.baseAuto ? "\n(Elegida sola)" : "")
                        show: baseHover.hovered
                    }
                }
            }
            Row {
                objectName: "baseWhy"
                visible: styles.three && styles.m.threeMode === "base" && !styles.m.baseOk
                height: 30; spacing: 6
                Icon { name: "warn"; size: 13; color: "#ffb340"; anchors.verticalCenter: parent.verticalCenter }
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    width: Math.min(implicitWidth, mashOpts.width - 30)
                    elide: Text.ElideMiddle
                    text: styles.m.baseWhy || ""
                    color: "#ffd08a"; font.pixelSize: 12
                    HoverHandler { id: whyHover }
                    ToolTipLite { text: styles.m.baseWhy || ""; show: whyHover.hovered && parent.truncated }
                }
            }
            Labeled {
                visible: !styles.seq && !styles.trans && !styles.three
                text: "Después"
                Segmented {
                    model: ["Entra la base con su voz", "Solo esta voz"]
                    itemHeight: 30; fontSize: 12
                    currentIndex: styles.m.ending === "a" ? 1 : 0
                    onActivated: (i) => vl.setMashParam("ending", i === 1 ? "a" : "b")
                }
            }
            Labeled {
                visible: !styles.trans
                text: styles.base2 ? "La 1.ª voz desde" : "La voz desde"
                Segmented {
                    model: ["Que empieza a cantar", "El estribillo"]
                    itemHeight: 30; fontSize: 12
                    currentIndex: styles.m.vocalStart === "hook" ? 1 : 0
                    onActivated: (i) => vl.setMashParam("vocal_start", i === 1 ? "hook" : "voice")
                }
            }
            Labeled {
                visible: styles.seq && !styles.trans && (styles.three ? (styles.m.seqModes || []).indexOf("same") >= 0 : styles.m.seqMode === "same")
                text: "Puente"
                Segmented {
                    readonly property var bars: styles.three ? [0, 4, 6, 8] : [0, 4, 8, 16]
                    model: styles.three ? ["Corte", "4", "6", "8"] : ["Corte", "4", "8", "16"]
                    itemHeight: 30; fontSize: 12
                    currentIndex: Math.max(0, bars.indexOf(styles.m.bridgeBars))
                    accessibleName: "Compases de la voz de A sobre la base de B"
                    onActivated: (i) => { vl.setMashParam("bridge_bars", bars[i]); if (styles.three) vl.setMashParam("bridge2_bars", -1) }
                    HoverHandler { id: bridgeHover }
                    ToolTipLite { text: "Compases con la voz de A sobre la base de B antes de que entre B (Corte: cambio seco en la frase)"; show: bridgeHover.hovered }
                }
            }
            Labeled {
                visible: styles.m.ending !== "a" && !styles.trans
                text: styles.base2 ? "Sin graves antes de la base" : styles.three ? "Sin graves antes de entrar" : "Sin graves antes de B"
                Segmented {
                    readonly property var bars: [0, 1, 2, 4]
                    model: ["No", "1", "2", "4"]
                    itemHeight: 30; fontSize: 12
                    currentIndex: Math.max(0, bars.indexOf(styles.m.dropBars))
                    accessibleName: "Compases sin bombo ni bajo antes de que entre B"
                    onActivated: (i) => vl.setMashParam("drop_bars", bars[i])
                    HoverHandler { id: dropHover }
                    ToolTipLite { text: "Compases sin bombo ni bajo justo antes de que entre B, como en muchos mashups de DJ"; show: dropHover.hovered }
                }
            }
            Labeled {
                visible: (!styles.seq || styles.m.seqMode === "same") && !styles.three && !styles.trans
                text: "Tempo"
                Segmented {
                    model: ["El de la base", "El de la voz"]
                    itemHeight: 30; fontSize: 12
                    currentIndex: styles.m.tempoFrom === "a" ? 1 : 0
                    onActivated: (i) => vl.setMashParam("tempo", i === 1 ? "a" : "b")
                    HoverHandler { id: tempoHover }
                    ToolTipLite { text: "El de la base: solo se ajusta la voz (suena mejor). El de la voz: se ajusta la base entera"; show: tempoHover.hovered }
                }
            }
            Labeled {
                visible: styles.base2
                text: "Sin graves antes de la 1.ª voz"
                Segmented {
                    objectName: "drop1"
                    readonly property var bars: [0, 1, 2, 4]
                    model: ["No", "1", "2", "4"]
                    itemHeight: 30; fontSize: 12
                    currentIndex: Math.max(0, bars.indexOf(styles.m.drop1Bars))
                    accessibleName: "Compases sin bombo ni bajo antes de la primera voz"
                    onActivated: (i) => vl.setMashParam("drop1_bars", bars[i])
                }
            }
            Repeater {
                model: styles.base2 ? styles.voiceLetters : []
                Labeled {
                    id: toneItem
                    required property var modelData
                    required property int index
                    text: "Tono de la voz " + modelData
                    Stepper {
                        value: (toneItem.index === 0 ? styles.m.shift : styles.m.shift2) || 0; from: -6; to: 6; suffix: "st"
                        accessibleName: "Tono de la voz " + toneItem.modelData + " en semitonos"
                        onMoved: (v) => vl.setMashParam(toneItem.index === 0 ? "shift" : "shift2", v === 0 ? null : v)
                    }
                }
            }
            Labeled {
                visible: !styles.three && !styles.trans
                text: "Tono de la voz"
                Stepper {
                    value: styles.m.shift || 0; from: -6; to: 6; suffix: "st"
                    accessibleName: "Tono de la voz en semitonos"
                    onMoved: (v) => vl.setMashParam("shift", v === 0 ? null : v)
                }
            }
        }

        Row {
            id: cards
            visible: !styles.ext && !styles.mash
            opacity: styles.ext ? 0 : 1
            Behavior on opacity { NumberAnimation { duration: 140 } }
            anchors.top: styleHead.bottom; anchors.topMargin: 12
            width: parent.width
            spacing: 10
            Repeater {
                model: styles.livePresets
                Rectangle {
                    id: card
                    required property var modelData
                    readonly property bool on: (win.cur.base || win.cur.preset) === modelData.name
                    width: (cards.width - (styles.livePresets.length - 1) * cards.spacing) / Math.max(styles.livePresets.length, 1)
                    height: styles.slim ? 46 : 76
                    radius: styles.slim ? 14 : 18
                    color: on ? Qt.rgba(1, 1, 1, 0.22) : Qt.rgba(1, 1, 1, cardMa.containsMouse ? 0.12 : 0.07)
                    border.width: on ? 1.5 : 1
                    border.color: on ? Qt.rgba(1, 1, 1, 0.55) : Qt.rgba(1, 1, 1, 0.12)
                    Behavior on color { ColorAnimation { duration: 160 } }
                    scale: cardMa.pressed ? 0.97 : 1
                    Behavior on scale { NumberAnimation { duration: 120 } }
                    Rectangle {
                        anchors.fill: parent; radius: parent.radius
                        gradient: Gradient {
                            GradientStop { position: 0.0; color: Qt.rgba(1, 1, 1, 0.10) }
                            GradientStop { position: 0.5; color: Qt.rgba(1, 1, 1, 0.0) }
                        }
                    }
                    Icon {
                        x: 14; y: styles.slim ? (parent.height - height) / 2 : 13
                        name: card.modelData.icon; size: styles.slim ? 16 : 18
                        color: card.on ? "white" : Qt.rgba(1, 1, 1, 0.8)
                    }
                    Column {
                        x: styles.slim ? 40 : 14; width: parent.width - x - 12
                        y: styles.slim ? (parent.height - height) / 2 : 36
                        spacing: 1
                        Text { width: parent.width; text: card.modelData.label; color: "white"; font.pixelSize: 14; font.weight: Font.Bold; elide: Text.ElideRight }
                        Text { id: descTxt; visible: !styles.slim; width: parent.width; text: card.modelData.desc; color: Qt.rgba(1, 1, 1, 0.7); font.pixelSize: 11; elide: Text.ElideRight }
                    }
                    MouseArea { id: cardMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: vl.setPreset(card.modelData.name) }
                    ToolTipLite { text: card.modelData.desc; show: cardMa.containsMouse && (styles.slim || descTxt.truncated) }
                }
            }
        }
    }

    // onda + reproducción
    Glass {
        id: waveCard
        backdrop: backdrop
        visible: win.hasSong
        anchors.left: mainArea.left; anchors.right: mainArea.right
        anchors.top: styles.visible ? styles.bottom : hero.bottom
        anchors.topMargin: styles.visible ? (win.compact ? 12 : 16) : (win.compact ? 18 : 26)
        anchors.bottom: exportBar.top; anchors.bottomMargin: 16
        radius: 28

        WaveView {
            id: wave
            objectName: "wave"
            visible: win.ready && vl.duration > 0
            anchors.left: parent.left; anchors.right: parent.right
            anchors.top: parent.top; anchors.bottom: gridBar.visible ? gridBar.top : transport.top
            anchors.margins: 20; anchors.bottomMargin: 10
            sections: vl.sections
            cues: vl.cues
            duration: Math.max(vl.duration, 0.001)
            position: vl.position
            version: vl.waveVersion
            playing: vl.playing
            barLen: vl.barLen
            original: vl.original
            songKey: win.cur.path || ""
            onSeek: (t) => vl.seek(t)
            trimStart: vl.trimStart
            trimEnd: vl.trimEnd
            trimmed: vl.trimmed
            trimBars: vl.trimBars
            onStartAt: (t) => vl.setTrimStart(t)
            onEndAt: (t) => vl.setTrimEnd(t)
            onClearTrim: vl.clearTrim()
            // los bordes de las partes se arrastran (también en la vista de pistas)
            edges: vl.partEdges
            onDragPart: (id, d) => { if (!vl.dragPart(id, d)) clearDrag() }
            // Editar rejilla (R)
            gridEdit: vl.gridEdit
            gridInfo: vl.gridEdit ? vl.gridInfo : ({})
            onGridShift: (dt, grabbed) => vl.gridShift(dt, grabbed)
            onGridStretch: (f, t) => vl.gridStretch(f, t)
            onGridDownbeat: (t) => vl.gridSetDownbeat(t)
            // con la vista de pistas, la onda sigue debajo (lleva el zoom, el cursor y el
            // imán del Inicio y el Fin)
            opacity: lanes.visible ? 0 : 1
            enabled: !lanes.visible
            covered: lanes.visible
        }

        // la versión como pistas (estilo FL Studio): V cambia de vista
        LanesView {
            id: lanes
            objectName: "lanes"
            visible: wave.visible && vl.lanesView && !vl.original
            anchors.fill: wave
            wv: wave
            lanes: vl.lanes
            stems: vl.lanesStems
            version: vl.waveVersion
            compact: win.compact
            onSeek: (t) => vl.seek(t)
            onStemsToggled: (on) => vl.setLanesStems(on)
            edges: vl.partEdges
            onDragPart: (id, d) => { if (!vl.dragPart(id, d)) clearDrag() }
        }

        // preparando la canción / montando la versión
        Column {
            visible: !wave.visible
            anchors.centerIn: parent
            spacing: 14
            width: Math.min(parent.width - 80, 420)
            readonly property bool failed: win.cur.status === "error" || (win.ready && !!win.cur.renderError)
            Spinner { anchors.horizontalCenter: parent.horizontalCenter; size: 28; visible: !parent.failed }
            Icon { anchors.horizontalCenter: parent.horizontalCenter; name: "warn"; size: 30; color: "#ffb340"; visible: parent.failed }
            Text {
                width: parent.width; horizontalAlignment: Text.AlignHCenter
                text: win.cur.status === "error" ? "No se pudo procesar esta canción"
                    : win.ready && win.cur.renderError ? "No se pudo montar la versión"
                    : win.cur.status === "pendiente" ? "En cola…"
                    : win.ready ? ({ "extended": "Montando la versión extended…", "short": "Montando la versión corta…", "mashup": "Montando el mashup…" }[win.cur.kind] || "Montando la versión live…")
                    : (win.cur.message || "Preparando…")
                color: "white"; font.pixelSize: 16; font.weight: Font.DemiBold
            }
            Text {
                width: parent.width; horizontalAlignment: Text.AlignHCenter
                visible: win.cur.status === "error" || win.cur.status === "analizando" || (win.ready && !!win.cur.renderError)
                text: win.cur.status === "error" ? (win.cur.message || "")
                    : win.ready && win.cur.renderError ? win.cur.renderError + ". Prueba con otro estilo o con otros ajustes."
                    : win.cur.downloading ? "Solo la primera vez: descargo los modelos de IA que separan la voz y los instrumentos y analizan la canción (unos 430 MB). Después funciona sin conexión."
                    : "La primera vez tarda un poco: separo la voz, la batería, el bajo y la melodía."
                wrapMode: Text.WordWrap
                color: Qt.rgba(1, 1, 1, 0.6); font.pixelSize: 12
            }
            GlassButton {
                visible: win.cur.status === "error"
                anchors.horizontalCenter: parent.horizontalCenter
                size: 34; icon: "reset"; text: "Reintentar"
                onClicked: vl.retryCurrent()
            }
            Rectangle {
                visible: win.cur.status === "analizando"
                width: parent.width; height: 6; radius: 3
                color: Qt.rgba(1, 1, 1, 0.14)
                Rectangle {
                    width: parent.width * (win.cur.progress || 0); height: parent.height; radius: 3; color: "white"
                    Behavior on width { NumberAnimation { duration: 300 } }
                }
            }
        }

        // Editar rejilla: BPM, Tap, el «1», clic… (encima de los controles de escuchar)
        GridEditBar {
            id: gridBar
            objectName: "gridBar"
            visible: wave.visible && vl.gridEdit
            anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: transport.top
            anchors.leftMargin: 20; anchors.rightMargin: 20; anchors.bottomMargin: 6
            height: implicitHeight
        }

        RowLayout {
            id: transport
            visible: wave.visible
            anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom
            anchors.margins: 18
            height: 52
            spacing: 14
            GlassButton {
                primary: true
                size: 52; iconSize: 22
                icon: vl.playing ? "pause" : "play"
                tip: "Espacio"
                accessibleName: vl.playing ? "Pausa" : "Escuchar"
                onClicked: vl.togglePlay()
            }
            Text {
                text: vl.timeText
                color: "white"; font.pixelSize: 14; font.weight: Font.DemiBold
                font.features: { "tnum": 1 }
            }
            Text {
                id: hintTxt
                objectName: "transportHint"
                // ocupa el hueco y se pega a la derecha (con un espaciador al lado, el
                // reparto del RowLayout lo cortaba aunque sobrase sitio); corto, y si aun
                // así no cabe, no se ve: entero en «?»
                text: vl.gridEdit ? "Arrastra una línea: mover · ⌥: estirar el tempo · doble clic: el «1» · ← →: 1 ms"
                    : vl.original ? "Estás escuchando la canción original"
                    : wave.zoomed ? "Arrastra o desliza para moverte"
                    : vl.trimmed ? "Arrastra el Inicio o el Fin para moverlos"
                    : lanes.visible ? "Pulsa un clip para escucharlo · clic derecho: Inicio y Fin"
                    : "Pulsa la onda para escuchar · clic derecho: Inicio y Fin"
                color: vl.original ? "#ffd08a" : Qt.rgba(1, 1, 1, 0.62); font.pixelSize: 12
                elide: Text.ElideRight
                horizontalAlignment: Text.AlignRight
                Layout.fillWidth: true
                opacity: truncated && (!vl.original || vl.gridEdit) ? 0 : 1
            }
            GlassButton {
                visible: vl.trimmed && !vl.original
                size: 30; fontSize: 12; iconSize: 14
                icon: "reset"; text: "Quitar recorte"
                tip: "Vuelve a la versión entera (⌘Z también)"
                onClicked: vl.clearTrim()
            }
            Segmented {
                model: ["Onda", "Pistas"]
                itemHeight: 30; fontSize: 12
                currentIndex: vl.lanesView ? 1 : 0
                visible: !vl.gridEdit                // (editando la rejilla: sitio para la barra)
                enabled: !vl.original
                opacity: enabled ? 1 : 0.45
                onActivated: (i) => vl.setLanesView(i === 1)
                HoverHandler { id: viewHover }
                ToolTipLite { text: "Ver la versión como onda o como pistas (V)"; show: viewHover.hovered }
            }
            // Editar rejilla: el mismo botón la abre (Rejilla) y la cierra (Listo)
            GlassButton {
                objectName: "gridBtn"
                visible: win.cur.kind !== "mashup"
                size: 30; fontSize: 12; iconSize: 14
                primary: vl.gridEdit
                icon: vl.gridEdit ? "check" : "wave"; text: vl.gridEdit ? "Listo" : "Rejilla"
                tip: vl.gridEdit ? "Acabar y montar la versión con esta rejilla (Esc o R)"
                                 : "Corregir la rejilla a mano sobre el original (R)"
                onClicked: vl.setGridEdit(!vl.gridEdit)
            }
            ZoomControl {
                label: wave.zoomLabel
                canIn: wave.canZoomIn
                canOut: wave.zoomed
                onZoomIn: wave.zoomIn()
                onZoomOut: wave.zoomOut()
                onFit: wave.fit()
            }
            Segmented {
                id: abSel
                visible: win.cur.kind !== "mashup"
                model: ["Versión", "Original"]
                itemHeight: 30; fontSize: 12
                currentIndex: vl.original ? 1 : 0
                onActivated: (i) => vl.setOriginal(i === 1)
                HoverHandler { id: abHover }
                ToolTipLite { text: "Compara con la canción original en el mismo punto (O)"; show: abHover.hovered }
            }
        }

        // escuchar la mezcla con la siguiente: tapa los controles mientras suena
        Glass {
            id: mixBar
            readonly property var m: vl.mix
            readonly property bool shown: m.state !== "idle"
            readonly property bool ready: m.state === "ready"
            backdrop: backdrop
            z: 5
            anchors.left: parent.left; anchors.right: parent.right
            anchors.leftMargin: 10; anchors.rightMargin: 10
            height: 72
            y: shown ? parent.height - height - 10 : parent.height + 20
            Behavior on y { NumberAnimation { duration: 320; easing.type: Easing.OutCubic } }
            visible: shown || y < parent.height
            radius: 22; tint: 0.13
            clip: false

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 14; anchors.rightMargin: 12
                spacing: 14
                Item {
                    Layout.preferredWidth: 46; Layout.preferredHeight: 46
                    Spinner { anchors.centerIn: parent; size: 22; visible: !mixBar.ready }
                    GlassButton {
                        anchors.centerIn: parent
                        visible: mixBar.ready
                        primary: true
                        size: 46; iconSize: 19
                        icon: mixBar.m.playing ? "pause" : "play"
                        tip: "Espacio"
                        accessibleName: mixBar.m.playing ? "Pausa la mezcla" : "Escuchar la mezcla"
                        onClicked: vl.toggleMix()
                    }
                }
                Item {
                    Layout.preferredWidth: 58; Layout.preferredHeight: 40
                    RoundImage { x: 0; y: 0; width: 38; height: 38; radius: 8; source: mixBar.m.coverA || ""; sourceSize: Qt.size(76, 76) }
                    RoundImage { x: 20; y: 2; width: 38; height: 38; radius: 8; source: mixBar.m.coverB || ""; sourceSize: Qt.size(76, 76) }
                }
                Column {
                    Layout.fillWidth: true
                    spacing: 5
                    Text {
                        width: parent.width
                        text: (mixBar.m.from || "") + "  →  " + (mixBar.m.to || "")
                        color: "white"; font.pixelSize: 13; font.weight: Font.DemiBold
                        elide: Text.ElideMiddle
                    }
                    Row {
                        width: parent.width
                        clip: true
                        spacing: 10
                        Text {
                            visible: !mixBar.ready
                            text: "Preparando la mezcla…"
                            color: Qt.rgba(1, 1, 1, 0.6); font.pixelSize: 11
                        }
                        Text {
                            id: bpmTxt
                            visible: mixBar.ready
                            text: mixBar.m.bpm || ""
                            color: Qt.rgba(1, 1, 1, 0.7); font.pixelSize: 11
                            HoverHandler { id: bpmHover }
                            ToolTipLite { text: mixBar.m.bpmTip || ""; show: bpmHover.hovered && text !== "" }
                        }
                        Row {
                            visible: mixBar.ready && !!mixBar.m.key
                            spacing: 5
                            Rectangle {
                                width: 7; height: 7; radius: 3.5
                                anchors.verticalCenter: parent.verticalCenter
                                color: mixBar.m.keyLevel === "clash" ? "#ff8a6a" : "#7ee2a8"
                            }
                            Text {
                                text: (mixBar.m.key || "") + "  " + (mixBar.m.keyText || "")
                                color: mixBar.m.keyLevel === "clash" ? "#ffb59e" : Qt.rgba(1, 1, 1, 0.7)
                                font.pixelSize: 11
                            }
                        }
                        Row {
                            visible: mixBar.ready && !!mixBar.m.tempoNote
                            spacing: 5
                            Icon { name: "warn"; size: 12; color: "#ffb340"; anchors.verticalCenter: parent.verticalCenter }
                            Text { text: mixBar.m.tempoNote || ""; color: "#ffd08a"; font.pixelSize: 11 }
                        }
                    }
                }
                // la mezcla: A arriba, B abajo; la raya naranja es el cambio de graves
                Item {
                    id: mixLine
                    Layout.preferredWidth: Math.min(230, mixBar.width * 0.24)
                    Layout.preferredHeight: 34
                    opacity: mixBar.ready ? 1 : 0.3
                    readonly property real dur: Math.max(mixBar.m.duration || 1, 0.001)
                    Rectangle {
                        y: 7; height: 7; radius: 3.5
                        width: parent.width * (mixBar.m.outFrac || 0.75)
                        gradient: Gradient {
                            orientation: Gradient.Horizontal
                            GradientStop { position: 0.0; color: Qt.rgba(1, 1, 1, 0.75) }
                            GradientStop { position: Math.min((mixBar.m.swapFrac || 0.5) / Math.max(mixBar.m.outFrac || 0.75, 0.01), 1); color: Qt.rgba(1, 1, 1, 0.75) }
                            GradientStop { position: 1.0; color: Qt.rgba(1, 1, 1, 0.08) }
                        }
                    }
                    Rectangle {
                        x: parent.width * (mixBar.m.inFrac || 0.25)
                        y: 20; height: 7; radius: 3.5
                        width: parent.width - x
                        gradient: Gradient {
                            orientation: Gradient.Horizontal
                            GradientStop { position: 0.0; color: Qt.rgba(0.55, 0.36, 0.96, 0.25) }
                            GradientStop { position: Math.min(((mixBar.m.swapFrac || 0.5) - (mixBar.m.inFrac || 0.25)) / Math.max(1 - (mixBar.m.inFrac || 0.25), 0.01), 1); color: "#a78bfa" }
                            GradientStop { position: 1.0; color: "#a78bfa" }
                        }
                    }
                    Rectangle {
                        x: parent.width * (mixBar.m.swapFrac || 0.5) - 1
                        y: 3; width: 2; height: 28; radius: 1
                        color: "#f5a524"
                    }
                    Rectangle {
                        visible: mixBar.ready
                        x: Math.min(vl.mixPosition / mixLine.dur, 1) * (parent.width - 2)
                        y: 0; width: 2; height: parent.height; radius: 1
                        color: "white"
                    }
                    MouseArea {
                        id: lineMa
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: mixBar.ready ? Qt.PointingHandCursor : Qt.ArrowCursor
                        onClicked: (ev) => vl.seekMix(ev.x / width)
                    }
                    ToolTipLite { text: "Arriba la canción, abajo la siguiente. Naranja: cambio de graves"; show: lineMa.containsMouse }
                }
                GlassButton {
                    icon: "close"; size: 30; iconSize: 13
                    tip: "Cerrar (Esc)"
                    onClicked: vl.stopMix()
                }
            }
        }
    }

    // barra de exportar
    Glass {
        id: exportBar
        backdrop: backdrop
        visible: win.hasSong
        anchors.left: mainArea.left; anchors.right: mainArea.right
        anchors.bottom: parent.bottom; anchors.bottomMargin: 10
        height: 66
        radius: 33

        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 12; anchors.rightMargin: 10
            spacing: 12
            Rectangle {
                Layout.preferredHeight: 42
                Layout.preferredWidth: 230
                radius: 21
                color: Qt.rgba(1, 1, 1, folderMa.containsMouse ? 0.14 : 0.07)
                Row {
                    id: folderRow
                    anchors.verticalCenter: parent.verticalCenter
                    x: 14; spacing: 9
                    width: parent.width - 28
                    Icon { name: "folder"; size: 18; anchors.verticalCenter: parent.verticalCenter }
                    Column {
                        anchors.verticalCenter: parent.verticalCenter
                        width: parent.width - 27
                        Text { text: "Guardar en"; color: Qt.rgba(1, 1, 1, 0.62); font.pixelSize: 10 }
                        Text { width: parent.width; text: vl.output.dirShort; color: "white"; font.pixelSize: 12; font.weight: Font.DemiBold; elide: Text.ElideMiddle }
                    }
                }
                MouseArea { id: folderMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: vl.chooseFolder() }
            }
            Segmented {
                model: vl.output.formats
                currentIndex: vl.output.fmt
                itemHeight: 34
                onActivated: (i) => vl.setOutput("fmt", i)
            }
            Item { Layout.fillWidth: true }
            Row {
                visible: vl.busy
                spacing: 8
                Spinner { size: 16; anchors.verticalCenter: parent.verticalCenter }
                Text { text: vl.busyText || "Exportando…"; color: "white"; font.pixelSize: 13; font.features: { "tnum": 1 }; anchors.verticalCenter: parent.verticalCenter }
                // parar la cola: la que se está guardando termina (no queda a medias)
                GlassButton {
                    objectName: "cancelExport"
                    visible: !vl.busyText.startsWith("Cancelando")
                    anchors.verticalCenter: parent.verticalCenter
                    icon: "close"; size: 26; iconSize: 11
                    tip: "Cancelar: termina la que se está guardando y no exporta las demás"
                    accessibleName: "Cancelar la exportación"
                    onClicked: vl.cancelExport()
                }
            }
            GlassButton {
                accent: true
                enabled: win.ready && !vl.busy
                size: 46; fontSize: 15; iconSize: 18
                icon: "share"; text: "Exportar"
                tip: "⌘E"
                accessibleName: "Exportar"
                onClicked: vl.exportCurrent()
            }
        }
    }

    // ------------------------------------------------------------------ ajustes
    MouseArea {
        anchors.fill: parent
        visible: sheet.open
        z: 60
        onClicked: sheet.open = false
    }
    SettingsSheet {
        id: sheet
        objectName: "sheet"
        backdrop: backdrop
        z: 61
        width: 390
        height: parent.height - 20
        y: 10
        x: open ? parent.width - width - 10 : parent.width + 40
        Behavior on x { NumberAnimation { duration: 340; easing.type: Easing.OutCubic } }
        // cerrada, fuera de la ventana: sin pintarla (su cristal se repintaba en cada
        // fotograma aunque no se viera)
        visible: open || x < parent.width
    }

    // ------------------------------------------------------------------ aviso
    // Arriba, en la franja de los botones de la ventana: abajo tapaba la barra de escuchar
    // (zoom, Onda | Pistas…) mientras se leía. Sin llegar a la carátula ni a «?» y
    // «Ajustes»; los largos (una ruta…), en dos renglones
    Glass {
        id: toastBox
        objectName: "toast"
        property bool shown: false
        backdrop: backdrop
        z: 80
        anchors.horizontalCenter: mainArea.horizontalCenter
        y: shown ? 6 : -height - 24
        Behavior on y { NumberAnimation { duration: 380; easing.type: Easing.OutBack } }
        visible: shown || y > -height - 20          // escondida: sin pintar su cristal
        width: Math.min(toastText.implicitWidth + 40, mainArea.width - 2 * (Math.max(win.coverSize, 160) + 12))
        height: Math.max(34, toastText.height + 16)
        radius: height / 2
        tint: 0.14
        Text {
            id: toastText
            anchors.centerIn: parent
            width: Math.min(implicitWidth, parent.width - 40)
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight
            color: "white"; font.pixelSize: 13; font.weight: Font.DemiBold
        }
        Timer { id: toastTimer; interval: 3800; onTriggered: toastBox.shown = false }
    }

    // ------------------------------------------------------------------ atajos («?»)
    ShortcutsSheet {
        id: help
        objectName: "help"
        backdrop: backdrop
        anchors.fill: parent
        z: 85
    }

    // ------------------------------------------------------------------ ¿reemplazar?
    Item {
        id: overwrite
        objectName: "overwrite"
        property bool shown: false
        property int count: 0
        anchors.fill: parent
        z: 90
        visible: opacity > 0
        opacity: shown ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: 180 } }
        Rectangle { anchors.fill: parent; color: Qt.rgba(0, 0, 0, 0.35) }
        MouseArea { anchors.fill: parent }
        Glass {
            backdrop: backdrop
            anchors.centerIn: parent
            width: 440; height: 196
            radius: 28; tint: 0.12
            scale: overwrite.shown ? 1 : 0.94
            Behavior on scale { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }
            Column {
                x: 26; y: 24; width: parent.width - 52
                spacing: 8
                Text { text: overwrite.count === 1 ? "Ya existe ese archivo" : "Ya existen " + overwrite.count + " archivos"; color: "white"; font.pixelSize: 18; font.weight: Font.Bold }
                Text { width: parent.width; wrapMode: Text.WordWrap; text: (overwrite.count === 1 ? "En la carpeta de salida ya hay una versión con el mismo nombre."
                                                                                 : "En la carpeta de salida ya hay versiones con esos nombres.") + " ¿Qué hago?"; color: Qt.rgba(1, 1, 1, 0.7); font.pixelSize: 13 }
            }
            Row {
                anchors.right: parent.right; anchors.rightMargin: 22
                anchors.bottom: parent.bottom; anchors.bottomMargin: 22
                spacing: 10
                GlassButton { text: "Cancelar"; size: 36; onClicked: { overwrite.shown = false; vl.confirmOverwrite(0) } }
                GlassButton { text: "Guardar copia"; size: 36; onClicked: { overwrite.shown = false; vl.confirmOverwrite(2) } }
                GlassButton { text: "Reemplazar"; accent: true; size: 36; onClicked: { overwrite.shown = false; vl.confirmOverwrite(1) } }
            }
        }
    }

    // ------------------------------------------------------------------ ¿salir exportando?
    Item {
        id: quitAsk
        objectName: "quitAsk"
        property bool shown: false
        anchors.fill: parent
        z: 91
        visible: opacity > 0
        opacity: shown ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: 180 } }
        Connections {                // si termina mientras se pregunta, se sale
            target: vl
            function onBusyChanged() { if (quitAsk.shown && !vl.busy) { win.quitAnyway = true; Qt.quit() } }
        }
        Rectangle { anchors.fill: parent; color: Qt.rgba(0, 0, 0, 0.35) }
        MouseArea { anchors.fill: parent }
        Glass {
            backdrop: backdrop
            anchors.centerIn: parent
            width: 440; height: 196
            radius: 28; tint: 0.12
            scale: quitAsk.shown ? 1 : 0.94
            Behavior on scale { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }
            Column {
                x: 26; y: 24; width: parent.width - 52
                spacing: 8
                Text { text: "Se está exportando"; color: "white"; font.pixelSize: 18; font.weight: Font.Bold }
                Text { width: parent.width; wrapMode: Text.WordWrap; text: "Si sales ahora, la versión que se está guardando se queda a medias. Si esperas, la app se cierra sola al terminar."; color: Qt.rgba(1, 1, 1, 0.7); font.pixelSize: 13 }
            }
            Row {
                anchors.right: parent.right; anchors.rightMargin: 22
                anchors.bottom: parent.bottom; anchors.bottomMargin: 22
                spacing: 10
                GlassButton { text: "No salir"; size: 36; onClicked: quitAsk.shown = false }
                GlassButton { text: "Salir ya"; accent: true; size: 36; onClicked: { win.quitAnyway = true; Qt.quit() } }
            }
        }
    }

    // ------------------------------------------------------------------ soltar archivos
    DropArea {
        id: drop
        anchors.fill: parent
        z: 95
        onDropped: (d) => { if (d.hasUrls) vl.addUrls(d.urls) }
    }
    Item {
        anchors.fill: parent
        z: 96
        visible: opacity > 0
        opacity: drop.containsDrag ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: 160 } }
        Rectangle { anchors.fill: parent; color: Qt.rgba(0.05, 0.03, 0.12, 0.45) }
        Rectangle {
            anchors.fill: parent; anchors.margins: 16; radius: 28
            color: "transparent"
            border.width: 2; border.color: Qt.rgba(1, 1, 1, 0.6)
        }
        Glass {
            backdrop: backdrop
            anchors.centerIn: parent
            width: 340; height: 120; radius: 30; tint: 0.14
            Column {
                anchors.centerIn: parent; spacing: 8
                Icon { anchors.horizontalCenter: parent.horizontalCenter; name: "plus"; size: 28 }
                Text { text: "Suelta para añadir"; color: "white"; font.pixelSize: 18; font.weight: Font.Bold }
            }
        }
    }
}
