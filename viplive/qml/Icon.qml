// Iconos de línea (24×24), dibujados como vectores.
import QtQuick
import QtQuick.Shapes

Item {
    id: r
    property string name
    property color color: "white"
    property real size: 18
    property real stroke: 1.8
    width: size; height: size

    readonly property var filledIcons: ["play", "pause"]
    readonly property var paths: ({
        "play": "M8 5.6v12.8a1 1 0 0 0 1.5.86l10.3-6.4a1 1 0 0 0 0-1.72L9.5 4.74A1 1 0 0 0 8 5.6z",
        "pause": "M6.5 5h3.6v14H6.5z M13.9 5h3.6v14h-3.6z",
        "plus": "M12 5v14 M5 12h14",
        "minus": "M5 12h14",
        "sliders": "M4 7h9 M17 7h3 M15 4.5v5 M4 17h3 M11 17h9 M9 14.5v5",
        "folder": "M3 7.5A1.5 1.5 0 0 1 4.5 6H9l2 2h8.5A1.5 1.5 0 0 1 21 9.5v8a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 17.5z",
        "share": "M12 3.5v11 M7.5 8L12 3.5 16.5 8 M5 12.5v6A1.5 1.5 0 0 0 6.5 20h11a1.5 1.5 0 0 0 1.5-1.5v-6",
        "close": "M6.5 6.5l11 11 M17.5 6.5l-11 11",
        "music": "M9 17.5V6.5l11-2.5v11 M9 17.5a2.75 2.75 0 1 1-5.5 0 2.75 2.75 0 0 1 5.5 0z M20 15a2.75 2.75 0 1 1-5.5 0 2.75 2.75 0 0 1 5.5 0z",
        "chevL": "M14.5 6l-6 6 6 6",
        "chevR": "M9.5 6l6 6-6 6",
        "chevD": "M6 9.5l6 6 6-6",
        "bolt": "M13.5 3L5 13.5h6.5L10.5 21 19 10.5h-6.5z",
        "wave": "M4 10v4 M8 7v10 M12 4v16 M16 8v8 M20 10.5v3",
        "star": "M12 3.8l2.5 5.1 5.6.8-4 4 1 5.6L12 16.6l-5.1 2.7 1-5.6-4-4 5.6-.8z",
        "end": "M4 12h11 M11 7.5l4.5 4.5-4.5 4.5 M19.5 5v14",
        "start": "M4.5 5v14 M9 12h11 M16 7.5l4.5 4.5-4.5 4.5",
        "target": "M12 3v4 M12 17v4 M3 12h4 M17 12h4 M15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0z",
        "check": "M5 12.5l4.5 4.5L19 7.5",
        "warn": "M12 4.5l8.5 15h-17z M12 10v4.5 M12 17.2v.3",
        "trash": "M4.5 7h15 M9.5 7V4.5h5V7 M6.5 7l1 13h9l1-13",
        "reset": "M4.5 12a7.5 7.5 0 1 0 2.2-5.3 M4.5 4.5v4h4",
        "mix": "M3 7h3.5c5 0 6 10 11 10H21 M3 17h3.5c5 0 6-10 11-10H21",
        "swap": "M4 8h14 M14.5 4.5 18 8l-3.5 3.5 M20 16H6 M9.5 12.5 6 16l3.5 3.5",
        "help": "M8.8 9a3.2 3.2 0 1 1 4.6 2.9c-.9.45-1.4 1.1-1.4 2.1v.6 M12 18.3v.2",
        "eye": "M2.5 12s3.5-6.5 9.5-6.5 9.5 6.5 9.5 6.5-3.5 6.5-9.5 6.5S2.5 12 2.5 12z M14.75 12a2.75 2.75 0 1 1-5.5 0 2.75 2.75 0 0 1 5.5 0z"
    })

    Shape {
        width: 24; height: 24
        scale: r.size / 24
        transformOrigin: Item.TopLeft
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            readonly property bool filled: r.filledIcons.indexOf(r.name) >= 0
            strokeColor: filled ? "transparent" : r.color
            strokeWidth: r.stroke * 24 / r.size
            fillColor: filled ? r.color : "transparent"
            capStyle: ShapePath.RoundCap
            joinStyle: ShapePath.RoundJoin
            PathSvg { path: r.paths[r.name] || "" }
        }
    }
}
