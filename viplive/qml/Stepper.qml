// − valor +  (para compases)
import QtQuick

Row {
    id: st
    property int value: 0
    property int from: 0
    property int to: 64
    property int step: 1
    property string suffix: ""
    signal moved(int v)
    spacing: 6
    GlassButton {
        icon: "chevL"; size: 28; iconSize: 14
        enabled: st.value > st.from
        onClicked: st.moved(Math.max(st.from, st.value - st.step))
    }
    Text {
        width: 74
        horizontalAlignment: Text.AlignHCenter
        anchors.verticalCenter: parent.verticalCenter
        text: st.value + (st.suffix ? " " + st.suffix : "")
        color: "white"
        font.pixelSize: 13
        font.weight: Font.DemiBold
        font.features: { "tnum": 1 }
    }
    GlassButton {
        icon: "chevR"; size: 28; iconSize: 14
        enabled: st.value < st.to
        onClicked: st.moved(Math.min(st.to, st.value + st.step))
    }
}
