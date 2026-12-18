// Panel de ajustes (se abre desde la derecha). Todo lo que no hace falta tocar a diario.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Glass {
    id: sheet
    property bool open: false
    readonly property var p: vl.params
    readonly property bool has: p.intro_bars !== undefined
    readonly property bool ext: p.kind === "extended"       // versión extended
    readonly property bool short: p.kind === "short"        // versión corta
    readonly property bool jump: short && p.short_style === "jump"   // la corta con salto
    readonly property bool beat: ext || short         // no live (intro y final de DJ)
    readonly property bool hype: !beat && !!p.hype_intro    // Hype Intro: ritmo y la canción entera
    readonly property bool live: !beat && !hype             // live mashup (intro melódica y a capela)
    readonly property bool hasOutro: (p.outro_bars || 0) > 0
    readonly property var lens: ["short", "normal", "long"]
    readonly property var rh: vl.rhythm
    readonly property var out: vl.output
    readonly property var w: vl.watch
    radius: 28
    tint: 0.10

    component Group: Text {
        Layout.topMargin: 14
        color: Qt.rgba(1, 1, 1, 0.66)
        font.pixelSize: 11; font.weight: Font.Bold; font.letterSpacing: 1.0
        font.capitalization: Font.AllUppercase
    }
    component SubTitle: Text {
        color: "white"; font.pixelSize: 14; font.weight: Font.Bold
    }
    component ListenButton: GlassButton {
        Layout.alignment: Qt.AlignLeft
        icon: "play"; size: 30; fontSize: 12; iconSize: 12
    }
    component Card: Rectangle {
        default property alias body: col.data
        Layout.fillWidth: true
        implicitHeight: col.implicitHeight + 24
        radius: 16
        color: Qt.rgba(1, 1, 1, 0.06)
        border.color: Qt.rgba(1, 1, 1, 0.09)
        ColumnLayout { id: col; x: 14; y: 12; width: parent.width - 28; spacing: 12 }
    }

    RowLayout {
        id: head
        x: 20; y: 16; width: parent.width - 40
        Text { text: "Ajustes"; color: "white"; font.pixelSize: 20; font.weight: Font.Bold; Layout.fillWidth: true }
        GlassButton { icon: "close"; size: 30; iconSize: 14; tip: "Cerrar (Esc)"; accessibleName: "Cerrar los ajustes"; onClicked: sheet.open = false }
    }

    Flickable {
        id: fl
        anchors.top: head.bottom; anchors.topMargin: 6
        anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom
        anchors.margins: 6
        contentHeight: body.implicitHeight + 30
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded; width: 8 }

        ColumnLayout {
            id: body
            x: 14; width: fl.width - 28
            spacing: 8

            Text {
                visible: !sheet.has
                Layout.fillWidth: true; Layout.topMargin: 20
                text: vl.cur.kind === "mashup" ? "El mashup se ajusta en la ventana, debajo del título. Aquí, cómo se exporta."
                                               : "Elige una canción ya analizada para ajustarla."
                color: Qt.rgba(1, 1, 1, 0.6); wrapMode: Text.WordWrap; font.pixelSize: 13
            }

            Group { text: "Estructura"; visible: sheet.has }
            Card {
                visible: sheet.has
                SettingRow {
                    visible: sheet.live
                    label: "La voz entra"
                    Segmented {
                        model: ["Al cantar", "Estribillo"]
                        currentIndex: sheet.p.vocal_start === "hook" ? 1 : 0
                        onActivated: (i) => vl.setParam("vocal_start", i === 1 ? "hook" : "voice")
                    }
                }
                SettingRow {
                    visible: !sheet.hype && (sheet.beat || sheet.p.vocal_start !== "hook")
                    label: "Empieza a cantar"; hint: sheet.beat ? "La canción empieza aquí, tras la intro" : "Compás de la canción original"
                    Stepper { value: sheet.p.start_bar || 1; from: 1; to: sheet.p.max_bar || 999; onMoved: (v) => vl.setParam("start_bar", v) }
                }
                SettingRow {
                    label: sheet.hype ? "Intro de ritmo"
                         : sheet.beat ? "Intro con ritmo" : "Intro melódica"
                    hint: sheet.hype ? "Batería y bajo del estribillo: 8 compases, o 4 para entrar antes"
                        : sheet.ext ? "Con 0 se queda la intro original"
                        : sheet.short ? "Con 0 empieza directamente cantando" : ""
                    Stepper { value: sheet.p.intro_bars || 0; step: 4; to: 32; suffix: "comp."; onMoved: (v) => vl.setParam("intro_bars", v) }
                }
                SettingRow {
                    visible: sheet.hype && (sheet.p.intro_bars || 0) > 0
                    label: "Ritmo de la intro debajo de la voz"
                    hint: "Sigue más bajo hasta que entra el ritmo de la canción"
                    Toggle { checked: (sheet.p.drums_out || 0) > 0; onToggled: (on) => vl.setParam("drums_out", on ? 2 : 0) }
                }
                SettingRow {
                    visible: sheet.live
                    label: "Voz + melodía"
                    Stepper { value: sheet.p.acapella_bars || 0; step: 4; to: 32; suffix: "comp."; onMoved: (v) => vl.setParam("acapella_bars", v) }
                }
                SettingRow {
                    visible: sheet.live
                    label: "Bajo en la 2.ª mitad"
                    Toggle { checked: !!sheet.p.bass_second_half; onToggled: (on) => vl.setParam("bass_second_half", on) }
                }
                SettingRow {
                    visible: sheet.jump
                    label: "Estribillos"; hint: "Con 1, de la 1.ª estrofa salta al último"
                    Segmented {
                        model: ["1", "2", "3"]
                        currentIndex: Math.max(0, (sheet.p.choruses || 2) - 1)
                        onActivated: (i) => vl.setParam("choruses", i + 1)
                    }
                }
                ListenButton {
                    visible: sheet.jump
                    text: "Escuchar el salto"; onClicked: vl.preview("cut")
                }
                SettingRow {
                    visible: sheet.hype
                    label: "Final"; hint: sheet.hasOutro ? "Acaba con sus últimos compases cantados, a capela" : "Acaba como la canción"
                    Segmented {
                        objectName: "hypeEnd"
                        model: ["El de la canción", "A capela"]
                        currentIndex: sheet.hasOutro ? 1 : 0
                        onActivated: (i) => vl.setParams(i === 1 ? { outro_bars: 8, ending: "echo", beat_stop: true } : { outro_bars: 0 })
                    }
                }
                SettingRow {
                    visible: sheet.hype
                    label: "Repetir el estribillo"
                    hint: !sheet.p.hype_extend ? "Alarga la canción como las Hype Intro extendidas"
                        : sheet.p.repeat_bars === 0 ? "Arrastrado a 0 compases: no se repite nada"
                        : (vl.repeatInfo || "El 1.er estribillo suena dos veces seguidas")
                    Toggle {
                        objectName: "hypeExtend"
                        checked: !!sheet.p.hype_extend
                        onToggled: (on) => vl.setParams(on ? { hype_extend: true, repeat_bars: null, repeat_at: null } : { hype_extend: false })
                    }
                }
                SettingRow {
                    visible: !sheet.hype || sheet.hasOutro
                    label: sheet.beat ? "Final instrumental" : "Final a capela"
                    hint: sheet.ext ? "Con 0 (lo de serie), el tema hasta su propio final"
                        : sheet.short ? "Con 0 acaba con el tema" : ""
                    Stepper { value: sheet.p.outro_bars || 0; step: 4; to: 32; suffix: "comp."; onMoved: (v) => vl.setParam("outro_bars", v) }
                }
                SettingRow {
                    visible: sheet.live && sheet.hasOutro
                    label: "Cortar el tema"
                    hint: sheet.p.body_cut && sheet.p.body_end !== null && sheet.p.body_end !== undefined
                          ? "Corta en el compás " + (sheet.p.body_end + 1) + " de la canción (elige otra vez para que lo busque solo)"
                        : !sheet.p.body_cut ? "El tema entero antes del final"
                        : ({ "short": "Unos 30 compases de tema, como los Complet (≈2 min)",
                             "normal": "Hacia la mitad de la canción, como las pools",
                             "long": "Unos 48 compases, como los «Intro + Acapella Out»" })[sheet.p.body_len] || ""
                    Segmented {
                        objectName: "bodyLen"
                        model: ["No", "Corto", "Normal", "Largo"]
                        currentIndex: sheet.p.body_cut ? 1 + Math.max(0, sheet.lens.indexOf(sheet.p.body_len || "normal")) : 0
                        onActivated: (i) => vl.setBodyLen(i === 0 ? "" : sheet.lens[i - 1])
                    }
                }
                SettingRow {
                    visible: sheet.live && sheet.hasOutro
                    label: "El final sale de"
                    Picker {
                        options: sheet.p.body_cut ? vl.choices.outro_source_cut : vl.choices.outro_source
                        current: sheet.p.outro_source || ""
                        onPicked: (k) => vl.setParam("outro_source", k)
                    }
                }
                SettingRow {
                    visible: sheet.hasOutro && !sheet.short
                             && (sheet.ext || sheet.hype || sheet.p.outro_source === "last"
                                 || (!sheet.p.body_cut && sheet.p.outro_source !== "hook"))
                    label: "Termina de cantar"; hint: "Compás de la canción original"
                    Stepper { value: sheet.p.end_bar || 0; from: 1; to: sheet.p.max_bar || 999; onMoved: (v) => vl.setParam("end_bar", v) }
                }
                SettingRow {
                    visible: !sheet.beat && (sheet.p.outro_bars || 0) > 0
                    label: "Melodía bajo el final"
                    Toggle { checked: !!sheet.p.outro_melody; onToggled: (on) => vl.setParam("outro_melody", on) }
                }
                SettingRow {
                    visible: !sheet.beat
                    label: "Igualar el volumen"; hint: "Sube la intro y las partes a capela al nivel de un live mashup"
                    Toggle { checked: sheet.p.balance !== false; onToggled: (on) => vl.setParam("balance", on) }
                }
            }

            Group { text: "Efectos"; visible: sheet.has }
            Card {
                visible: sheet.has
                SubTitle { text: "Intro" }
                SettingRow {
                    visible: sheet.live
                    label: "Batería en la intro"; hint: "Del arranque del tema"
                    Segmented {
                        model: ["No", "2.ª mitad", "Toda"]
                        currentIndex: Math.max(0, ["none", "half", "all"].indexOf(sheet.p.intro_drums || "none"))
                        onActivated: (i) => vl.setParam("intro_drums", ["none", "half", "all"][i])
                    }
                }
                SettingRow {
                    visible: sheet.live && !!sheet.p.intro_drums && sheet.p.intro_drums !== "none"
                    label: "Bajo en la intro"; hint: "Con la batería, también el bajo"
                    Toggle { checked: !!sheet.p.intro_bass; onToggled: (on) => vl.setParam("intro_bass", on) }
                }
                SettingRow {
                    visible: sheet.live && !!sheet.p.intro_drums && sheet.p.intro_drums !== "none"
                    label: "Al entrar la voz, la batería"; hint: "Como en las Hype Intro: sigue y se apaga con un filtro"
                    Segmented {
                        model: ["Se corta", "1 comp.", "2 comp."]
                        currentIndex: Math.max(0, [0, 1, 2].indexOf(sheet.p.drums_out || 0))
                        onActivated: (i) => vl.setParam("drums_out", [0, 1, 2][i])
                    }
                }
                SettingRow {
                    visible: sheet.live && (sheet.p.acapella_bars || 0) > 1
                    label: "La voz entra sola"; hint: "Sin melodía ni bajo los primeros compases"
                    Segmented {
                        model: ["No", "1 comp.", "2 comp."]
                        currentIndex: Math.max(0, [0, 1, 2].indexOf(sheet.p.voice_alone || 0))
                        onActivated: (i) => vl.setParam("voice_alone", [0, 1, 2][i])
                    }
                }
                SettingRow {
                    visible: sheet.live
                    label: "Melodía filtrada que se abre"; hint: "Empieza apagada y se abre hasta que entra la voz"
                    Toggle { checked: !!sheet.p.intro_filter; onToggled: (on) => vl.setParam("intro_filter", on) }
                }
                ListenButton { text: "Escuchar la intro"; onClicked: vl.preview("intro") }
            }
            Card {
                visible: sheet.has
                SubTitle { text: sheet.hype ? "Cuando entra la canción" : sheet.beat ? "Cuando entra la voz" : "Cuando entra el tema" }
                SettingRow {
                    label: "Preparación"
                    Picker { options: vl.choices.build; current: sheet.p.build || "none"; onPicked: (k) => vl.setParam("build", k) }
                }
                SettingRow {
                    visible: !!sheet.p.build && sheet.p.build !== "none"
                    label: "Dura"
                    Segmented {
                        model: ["1 comp.", "2 comp.", "4 comp."]
                        currentIndex: [1, 2, 4].indexOf(sheet.p.build_bars || 2)
                        onActivated: (i) => vl.setParam("build_bars", [1, 2, 4][i])
                    }
                }
                SettingRow {
                    label: "Silencio justo antes"; hint: "El último pulso, para que el tema entre con más fuerza"
                    Toggle { checked: !!sheet.p.gap; onToggled: (on) => vl.setParam("gap", on) }
                }
                SettingRow {
                    label: "Golpe al entrar"; hint: "Un impacto grave con platillo en el «1»"
                    Toggle { checked: !!sheet.p.impact; onToggled: (on) => vl.setParam("impact", on) }
                }
                SettingRow {
                    visible: (!!sheet.p.build && sheet.p.build !== "none" && sheet.p.build !== "filter") || !!sheet.p.impact
                    label: "Volumen de los efectos"
                    GlassSlider { width: 130; value: sheet.p.fx_level !== undefined ? sheet.p.fx_level : 0.7; onMoved: (v) => vl.setParam("fx_level", v) }
                }
                ListenButton { text: sheet.hype ? "Escuchar la entrada de la canción" : sheet.beat ? "Escuchar la entrada de la voz" : "Escuchar la entrada del tema"; onClicked: vl.preview("drop") }
            }
            Card {
                visible: sheet.has && (sheet.p.outro_bars || 0) > 0
                SubTitle { text: "Final" }
                SettingRow {
                    visible: !sheet.beat
                    label: "Cómo acaba"
                    Picker { options: vl.choices.ending; current: sheet.p.ending || ""; onPicked: (k) => vl.setParam("ending", k) }
                }
                SettingRow {
                    visible: !sheet.beat
                    label: "Ambiente en la voz"; hint: "Reverb y eco en el final a capela"
                    GlassSlider { width: 130; value: sheet.p.vocal_space || 0; onMoved: (v) => vl.setParam("vocal_space", v) }
                }
                SettingRow {
                    visible: !sheet.beat
                    label: "Parada del ritmo con eco"; hint: "Al empezar el final, el ritmo para en el «1» y deja eco; la voz sigue"
                    Toggle { checked: !!sheet.p.beat_stop; onToggled: (on) => vl.setParam("beat_stop", on) }
                }
                ListenButton { text: "Escuchar el final"; onClicked: vl.preview("end") }
            }
            Card {
                visible: sheet.has && !sheet.beat
                SettingRow {
                    label: "Limpiar la voz"; hint: "Quita graves y restos de instrumentos entre frases"
                    Toggle { checked: !!sheet.p.clean_vocals; onToggled: (on) => vl.setParam("clean_vocals", on) }
                }
            }

            Group { text: "Tempo y tono"; visible: sheet.has }
            Card {
                visible: sheet.has
                TempoKeyPanel { Layout.fillWidth: true }
            }

            Group { text: "Ritmo y compás"; visible: sheet.has }
            Card {
                visible: sheet.has
                SettingRow {
                    label: "BPM del original"; hint: "Para corregir la rejilla"
                    Row {
                        spacing: 6
                        Rectangle {
                            width: 72; height: 30; radius: 15
                            color: Qt.rgba(0, 0, 0, 0.2); border.color: Qt.rgba(1, 1, 1, 0.16)
                            TextInput {
                                id: bpmIn
                                anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 10
                                verticalAlignment: Text.AlignVCenter; horizontalAlignment: Text.AlignHCenter
                                text: sheet.rh.bpm !== undefined ? sheet.rh.bpm : ""
                                color: "white"; font.pixelSize: 13; font.weight: Font.DemiBold
                                selectByMouse: true
                                validator: DoubleValidator { bottom: 40; top: 250; decimals: 2 }
                                onEditingFinished: vl.setBpm(parseFloat(text.replace(",", ".")))
                            }
                        }
                        GlassButton { text: "÷2"; size: 30; onClicked: vl.scaleBpm(0.5) }
                        GlassButton { text: "×2"; size: 30; onClicked: vl.scaleBpm(2.0) }
                    }
                }
                SettingRow {
                    label: "El «1» del compás"; hint: "Mueve el inicio del compás un pulso"
                    Row {
                        spacing: 6
                        GlassButton { icon: "chevL"; size: 30; iconSize: 15; tip: "Un pulso antes"; onClicked: vl.nudge(-1) }
                        GlassButton { icon: "chevR"; size: 30; iconSize: 15; tip: "Un pulso después"; onClicked: vl.nudge(1) }
                    }
                }
                GlassButton {
                    Layout.fillWidth: true
                    icon: "wave"; text: "Editar la rejilla a mano (R)"
                    size: 32; fontSize: 12
                    onClicked: { sheet.open = false; vl.setGridEdit(true) }
                }
                GlassButton {
                    Layout.fillWidth: true
                    icon: "target"; text: "Marcar el «1» donde suena ahora (G)"
                    size: 32; fontSize: 12
                    onClicked: vl.markOne()
                }
                SettingRow {
                    visible: (sheet.rh.options || []).length > 1
                    label: "Rejilla"
                    Segmented {
                        model: (sheet.rh.options || []).map(o => o.label)
                        currentIndex: Math.max(0, (sheet.rh.options || []).findIndex(o => o.key === sheet.rh.source))
                        onActivated: (i) => vl.setGridSource(sheet.rh.options[i].key)
                    }
                }
                Text {
                    Layout.fillWidth: true
                    text: sheet.rh.info || ""
                    color: Qt.rgba(1, 1, 1, 0.6); font.pixelSize: 11; wrapMode: Text.WordWrap
                }
            }

            Group { text: "Al exportar" }
            Card {
                SettingRow {
                    label: "Volumen"; hint: "El Extended y la Corta quedan al volumen del original"
                    Segmented {
                        model: sheet.out.lufsOptions
                        currentIndex: sheet.out.lufs
                        onActivated: (i) => vl.setOutput("lufs", i)
                    }
                }
                SettingRow {
                    label: "BPM en el nombre"
                    Toggle { checked: sheet.out.bpmName; onToggled: (on) => vl.setOutput("bpmName", on) }
                }
                SettingRow {
                    label: "Tonalidad en el nombre"
                    hint: !sheet.out.keyName ? "Apagado: solo los Live con la tonalidad del archivo" : vl.cur.keyFromFile ? "La que trae el archivo" : "La detección es aproximada"
                    Toggle { checked: sheet.out.keyName; onToggled: (on) => vl.setOutput("keyName", on) }
                }
                SettingRow {
                    label: "También la versión Extended"; hint: "Al exportar un live mashup"
                    Toggle { checked: !!sheet.out.alsoExt; onToggled: (on) => vl.setOutput("alsoExt", on) }
                }
                SettingRow {
                    label: "También a capela e instrumental"; hint: "La canción entera solo con la voz y sin ella"
                    Toggle { checked: !!sheet.out.extras; onToggled: (on) => vl.setOutput("extras", on) }
                }
                SettingRow {
                    label: "También los stems"; hint: "Voz, batería, bajo y melodía de la canción entera, en su carpeta"
                    Toggle { checked: !!sheet.out.stems; onToggled: (on) => vl.setOutput("stems", on) }
                }
                SettingRow {
                    label: "Archivo para rekordbox"; hint: "Con los cues y la rejilla (XML)"
                    Toggle { checked: sheet.out.xml; onToggled: (on) => vl.setOutput("xml", on) }
                }
                GlassButton {
                    Layout.fillWidth: true
                    icon: "folder"; text: "Abrir la carpeta de salida"
                    size: 32; fontSize: 12
                    onClicked: vl.revealOutput()
                }
            }

            Group { text: "Carpeta vigilada" }
            Card {
                SettingRow {
                    label: "Exportar solas las nuevas"
                    hint: "Lo que llegue a la carpeta se prepara y se exporta sin tocar nada"
                    Toggle {
                        id: watchToggle
                        checked: !!sheet.w.on
                        onToggled: (on) => vl.setWatch(on)
                    }
                }
                SettingRow {
                    label: "Carpeta"
                    hint: sheet.w.dir ? sheet.w.dirShort : "Ninguna"
                    GlassButton {
                        text: sheet.w.dir ? "Cambiar" : "Elegir…"
                        icon: "folder"; size: 30; fontSize: 12; iconSize: 14
                        onClicked: vl.chooseWatchFolder()
                    }
                }
                Text {
                    visible: !!sheet.w.on
                    Layout.fillWidth: true
                    text: "Con el estilo «" + sheet.w.style + "», en " + sheet.w.fmt + ", a " + sheet.w.outShort
                          + ". Lo que ya estaba en la carpeta no se toca."
                    color: Qt.rgba(1, 1, 1, 0.6); font.pixelSize: 11; wrapMode: Text.WordWrap
                }
            }
        }
    }
}
