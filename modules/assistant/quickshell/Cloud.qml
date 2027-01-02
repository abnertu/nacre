// The place of the cloud in the panel, with the sign of the microphone. The sign
// belongs to the panel, so it shows also when no cloud can be drawn.
import QtQuick
import "Texts.js" as Texts

Item {
    id: cloud

    required property var theme
    // "listens", "thinks" or "".
    required property string voice
    required property real loudness
    // Whether the microphone is open, as the speech program says.
    required property bool microphone
    // Whether another process draws the cloud over this place.
    required property bool overlaid
    readonly property bool listens: microphone || voice === "listens"

    visible: microphone || voice !== ""
    implicitHeight: 236

    Loader {
        anchors {
            fill: parent
            bottomMargin: 20
        }
        active: !cloud.overlaid

        sourceComponent: SoftCloud {
            colors: cloud.theme.colors
            motion: Motion {
                voice: cloud.voice
                loudness: cloud.loudness
            }
        }
    }

    Row {
        anchors {
            horizontalCenter: parent.horizontalCenter
            bottom: parent.bottom
        }
        spacing: 7

        Rectangle {
            anchors.verticalCenter: parent.verticalCenter
            visible: cloud.listens
            width: 7
            height: 7
            radius: 3.5
            color: cloud.theme.colors.error
        }

        Text {
            textFormat: Text.PlainText
            font.pixelSize: 12
            color: cloud.theme.colors.on_surface_variant
            text: Texts.say(cloud.microphone ? "microphoneOn" : cloud.listens ? "microphoneOpens" : "thinks")
        }
    }
}
