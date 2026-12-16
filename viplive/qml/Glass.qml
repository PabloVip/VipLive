// Panel de cristal (estilo «Liquid Glass»): desenfoca lo que hay detrás, lo aclara un
// poco y le pone un borde de luz.
import QtQuick
import QtQuick.Effects

Item {
    id: g
    property Item backdrop
    property real radius: 24
    property real tint: 0.07
    property real blurAmount: 1.0
    property bool shadow: true
    property real rim: 1.0
    readonly property int m: 40
    default property alias content: inner.data

    RectangularShadow {
        anchors.fill: parent
        visible: g.shadow
        radius: g.radius
        blur: 44
        offset.y: 14
        color: Qt.rgba(0, 0, 0, 0.32)
    }

    Item {
        id: clipper
        anchors.fill: parent
        visible: g.backdrop !== null
        layer.enabled: true
        layer.effect: MultiEffect {
            maskEnabled: true
            maskSource: mask
            maskThresholdMin: 0.5
            maskSpreadAtMin: 1.0
        }
        ShaderEffectSource {
            id: src
            x: -g.m; y: -g.m
            width: g.width + 2 * g.m; height: g.height + 2 * g.m
            sourceItem: g.backdrop
            visible: false
            live: true
            textureSize: Qt.size(Math.max(1, width / 2), Math.max(1, height / 2))
            sourceRect: {
                // dependencias para que se recalcule al moverse o redimensionarse
                g.x; g.y; g.width; g.height; g.backdrop ? g.backdrop.width + g.backdrop.height : 0;
                g.parent ? g.parent.width + g.parent.height + g.parent.x : 0;
                if (!g.backdrop) return Qt.rect(0, 0, 1, 1)
                var p = g.mapToItem(g.backdrop, -g.m, -g.m)
                return Qt.rect(p.x, p.y, g.width + 2 * g.m, g.height + 2 * g.m)
            }
        }
        MultiEffect {
            x: src.x; y: src.y; width: src.width; height: src.height
            source: src
            blurEnabled: true
            blur: g.blurAmount
            blurMax: 48
            saturation: 0.35
            brightness: 0.03
        }
    }
    Item {
        id: mask
        anchors.fill: parent
        visible: false
        layer.enabled: true
        Rectangle { anchors.fill: parent; radius: g.radius; color: "black" }
    }

    // velo claro y brillo arriba
    Rectangle {
        anchors.fill: parent; radius: g.radius
        color: Qt.rgba(1, 1, 1, g.tint)
    }
    Rectangle {
        anchors.fill: parent; radius: g.radius
        gradient: Gradient {
            GradientStop { position: 0.0; color: Qt.rgba(1, 1, 1, 0.10) }
            GradientStop { position: 0.4; color: Qt.rgba(1, 1, 1, 0.0) }
        }
    }
    // borde de luz: más brillante arriba, como el cristal de Apple
    Item {
        anchors.fill: parent
        opacity: g.rim
        layer.enabled: true
        layer.effect: MultiEffect { maskEnabled: true; maskSource: ring }
        Rectangle {
            anchors.fill: parent
            gradient: Gradient {
                GradientStop { position: 0.0; color: Qt.rgba(1, 1, 1, 0.55) }
                GradientStop { position: 0.45; color: Qt.rgba(1, 1, 1, 0.10) }
                GradientStop { position: 1.0; color: Qt.rgba(1, 1, 1, 0.22) }
            }
        }
    }
    Item {
        id: ring
        anchors.fill: parent
        visible: false
        layer.enabled: true
        Rectangle {
            anchors.fill: parent; radius: g.radius
            color: "transparent"; border.width: 1.2; border.color: "black"
        }
    }

    Item { id: inner; anchors.fill: parent }
}
