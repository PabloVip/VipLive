// «?»: los atajos de teclado y los gestos que no se ven a simple vista (Inicio y Fin,
// vista de pistas, clic derecho en la lista…).
import QtQuick
import QtQuick.Layouts

Item {
    id: sc
    property bool shown: false
    property Item backdrop
    visible: opacity > 0
    opacity: shown ? 1 : 0
    Behavior on opacity { NumberAnimation { duration: 180 } }

    readonly property var groups: [
        { title: "Escuchar", keys: [
            ["Espacio", "Escuchar / pausa"],
            ["↑  ↓", "Canción anterior / siguiente"],
            ["O", "Versión ↔ original"],
            ["M", "Escuchar la mezcla con la siguiente"],
            ["+  −  0", "Acercar, alejar, ver la canción entera"] ] },
        { title: "Versión", keys: [
            ["1 – 6", "Estilos de live mashup"],
            ["D", "Variante del estilo: Clásico corto / normal / largo, Hype Intro…"],
            ["X", "Live Mashup → Extended → Corta"],
            ["V", "Onda ↔ pistas"],
            ["G", "El «1» del compás en el bombo más cercano"],
            ["⌘Z  ⇧⌘Z", "Deshacer / rehacer"] ] },
        { title: "Inicio y Fin (recortar)", keys: [
            ["I  F", "Inicio / Fin donde está el cursor"],
            ["⌥ clic", "Inicio ahí  (⌥⇧ clic: Fin)"],
            ["Arrastrar", "Mover las marcas, con imán al compás"],
            ["⇧ arrastrar", "De 4 en 4 compases"],
            ["Clic derecho", "En la onda: empezar o acabar aquí"] ] },
        { title: "Editar rejilla (sobre el original)", keys: [
            ["R", "Editar la rejilla / acabar (también Esc o Listo)"],
            ["Arrastrar", "Una línea: mover toda la rejilla, sin imán"],
            ["⌥ arrastrar", "Estirar el tempo: el ancla dorada se queda quieta"],
            ["Doble clic", "En una línea: ese pulso es el «1»"],
            ["←  →", "Mover 1 ms  (⇧: 10 ms)"],
            ["T", "Tap: marcar el tempo al ritmo"] ] },
        { title: "Lista y archivos", keys: [
            ["⌘O", "Añadir canciones"],
            ["⌘E  ⇧⌘E", "Exportar / exportar todas"],
            ["Clic derecho", "En una canción: mashup, mezcla, separar en stems…"],
            ["⌘,", "Ajustes"],
            ["?", "Esta ayuda (Esc la cierra)"] ] }
    ]

    Rectangle { anchors.fill: parent; color: Qt.rgba(0, 0, 0, 0.35) }
    MouseArea { anchors.fill: parent; onClicked: sc.shown = false }

    Glass {
        id: panel
        backdrop: sc.backdrop
        anchors.centerIn: parent
        width: Math.min(sc.width - 60, 700)
        height: Math.min(sc.height - 60, body.implicitHeight + 48)
        radius: 28; tint: 0.12
        scale: sc.shown ? 1 : 0.94
        Behavior on scale { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }
        MouseArea { anchors.fill: parent }          // los clics dentro no lo cierran

        ColumnLayout {
            id: body
            x: 26; y: 22; width: parent.width - 52
            spacing: 14
            RowLayout {
                Layout.fillWidth: true
                Text { text: "Atajos y gestos"; color: "white"; font.pixelSize: 18; font.weight: Font.Bold; Layout.fillWidth: true }
                GlassButton { icon: "close"; size: 28; iconSize: 13; tip: "Cerrar (Esc)"; accessibleName: "Cerrar la ayuda"; onClicked: sc.shown = false }
            }
            GridLayout {
                Layout.fillWidth: true
                columns: panel.width > 600 ? 2 : 1
                columnSpacing: 28; rowSpacing: 16
                Repeater {
                    model: sc.groups
                    ColumnLayout {
                        required property var modelData
                        Layout.fillWidth: true
                        Layout.alignment: Qt.AlignTop
                        Layout.preferredWidth: 1            // columnas iguales
                        spacing: 6
                        Text {
                            text: modelData.title
                            color: Qt.rgba(1, 1, 1, 0.66)
                            font.pixelSize: 11; font.weight: Font.Bold; font.letterSpacing: 1.0
                            font.capitalization: Font.AllUppercase
                        }
                        Repeater {
                            model: modelData.keys
                            RowLayout {
                                required property var modelData
                                Layout.fillWidth: true
                                spacing: 10
                                Rectangle {
                                    Layout.preferredWidth: Math.max(keyTxt.implicitWidth + 14, 26)
                                    Layout.minimumWidth: Layout.preferredWidth
                                    Layout.preferredHeight: 22
                                    Layout.alignment: Qt.AlignTop
                                    radius: 6
                                    color: Qt.rgba(1, 1, 1, 0.12)
                                    border.color: Qt.rgba(1, 1, 1, 0.18)
                                    Text {
                                        id: keyTxt; anchors.centerIn: parent
                                        text: modelData[0]; color: "white"
                                        font.pixelSize: 11; font.weight: Font.DemiBold
                                    }
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: modelData[1]; color: Qt.rgba(1, 1, 1, 0.85)
                                    font.pixelSize: 12; wrapMode: Text.WordWrap
                                    topPadding: 3
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
