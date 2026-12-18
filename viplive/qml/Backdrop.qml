// Fondo: la carátula muy desenfocada y manchas de sus colores que se mueven despacio
// y laten un poco con la música.
import QtQuick
import QtQuick.Effects
import QtQuick.Shapes

Item {
    id: r
    property var colors: ["#7c3aed", "#2563eb", "#db2777"]
    property string cover: ""
    property real level: 0
    property real veil: 0                // carátula clara: un velo oscuro (covers.veil)
    clip: true

    Rectangle { anchors.fill: parent; color: "#0c0b12" }

    Image {
        anchors.fill: parent
        source: r.cover
        sourceSize: Qt.size(40, 40)
        fillMode: Image.PreserveAspectCrop
        smooth: true
        opacity: r.cover ? 0.55 : 0
        Behavior on opacity { NumberAnimation { duration: 600 } }
        layer.enabled: true
        layer.effect: MultiEffect { blurEnabled: true; blur: 1.0; blurMax: 64; saturation: 0.25 }
    }

    Item {
        id: blobs
        objectName: "blobs"
        anchors.fill: parent

        Repeater {
            model: 3
            Shape {
                id: blob
                required property int index
                property real s: [1.05, 0.9, 0.85][index]
                property color c: r.colors[index % r.colors.length]
                Behavior on c { ColorAnimation { duration: 900 } }
                width: r.width * s; height: width
                opacity: [0.85, 0.75, 0.7][index]
                scale: 1 + r.level * [0.10, 0.07, 0.12][index]
                Behavior on scale { NumberAnimation { duration: 90 } }
                property real px: [0.0, 0.5, 0.25][index]
                property real py: [-0.1, 0.3, 0.55][index]
                x: r.width * px - width * 0.35
                y: r.height * py - height * 0.35
                preferredRendererType: Shape.CurveRenderer
                ShapePath {
                    strokeColor: "transparent"
                    fillGradient: RadialGradient {
                        centerX: blob.width / 2; centerY: blob.height / 2
                        centerRadius: blob.width / 2
                        focalX: centerX; focalY: centerY
                        GradientStop { position: 0.0; color: blob.c }
                        GradientStop { position: 0.45; color: Qt.rgba(blob.c.r, blob.c.g, blob.c.b, 0.45) }
                        GradientStop { position: 1.0; color: Qt.rgba(blob.c.r, blob.c.g, blob.c.b, 0.0) }
                    }
                    PathRectangle { x: 0; y: 0; width: blob.width; height: blob.height }
                }
                SequentialAnimation on px {
                    loops: Animation.Infinite
                    NumberAnimation { to: [0.3, 0.2, 0.55][blob.index]; duration: [23000, 29000, 26000][blob.index]; easing.type: Easing.InOutSine }
                    NumberAnimation { to: [0.0, 0.5, 0.25][blob.index]; duration: [23000, 29000, 26000][blob.index]; easing.type: Easing.InOutSine }
                }
                SequentialAnimation on py {
                    loops: Animation.Infinite
                    NumberAnimation { to: [0.3, -0.05, 0.25][blob.index]; duration: [31000, 24000, 27000][blob.index]; easing.type: Easing.InOutSine }
                    NumberAnimation { to: [-0.1, 0.3, 0.55][blob.index]; duration: [31000, 24000, 27000][blob.index]; easing.type: Easing.InOutSine }
                }
            }
        }
    }

    // con carátulas claras, más oscuro: los textos blancos siguen pasando de 4,5:1
    Rectangle {
        anchors.fill: parent
        color: "black"
        opacity: r.veil
        Behavior on opacity { NumberAnimation { duration: 600 } }
    }

    // oscurecer un poco para que el texto se lea bien
    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0.0; color: Qt.rgba(0, 0, 0, 0.30) }
            GradientStop { position: 1.0; color: Qt.rgba(0, 0, 0, 0.50) }
        }
    }
}
