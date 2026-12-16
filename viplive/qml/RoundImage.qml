// Imagen con esquinas redondeadas (carátulas).
import QtQuick
import QtQuick.Effects

Item {
    id: r
    property alias source: img.source
    property alias sourceSize: img.sourceSize
    property real radius: 10
    Item {
        anchors.fill: parent
        layer.enabled: true
        layer.effect: MultiEffect { maskEnabled: true; maskSource: mask; maskThresholdMin: 0.5; maskSpreadAtMin: 1.0 }
        Rectangle { anchors.fill: parent; color: Qt.rgba(1, 1, 1, 0.08) }
        Image { id: img; anchors.fill: parent; fillMode: Image.PreserveAspectCrop; asynchronous: false }
    }
    Item {
        id: mask
        anchors.fill: parent
        visible: false
        layer.enabled: true
        Rectangle { anchors.fill: parent; radius: r.radius; color: "black" }
    }
}
