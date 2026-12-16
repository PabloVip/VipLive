import QtQuick
import QtQuick.Shapes

Item {
    id: s
    property real size: 18
    property color color: "white"
    width: size; height: size
    Shape {
        anchors.fill: parent
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            strokeColor: s.color; strokeWidth: Math.max(1.6, s.size / 9)
            fillColor: "transparent"; capStyle: ShapePath.RoundCap
            PathAngleArc {
                centerX: s.size / 2; centerY: s.size / 2
                radiusX: s.size / 2 - 2; radiusY: s.size / 2 - 2
                startAngle: 0; sweepAngle: 270
            }
        }
        RotationAnimator on rotation { from: 0; to: 360; duration: 900; loops: Animation.Infinite; running: s.visible }
    }
}
