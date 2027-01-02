// The sign at the end of the conversation while the assistant works. It stands
// where the reply comes, and it is as high as one line of a reply, so the reply
// takes its place without a jump.
import QtQuick
import QtQuick.Shapes
import "Reply.js" as Reply
import "Texts.js" as Texts

Item {
    id: working

    required property var theme
    required property Conversation conversation
    // Whether the sign may show. It does not move while it is hidden.
    required property bool shown
    required property real now

    // The name of the tool that runs, or an empty text.
    property string tool: ""
    property bool replied: false
    readonly property bool active: shown && conversation.busy && conversation.approval === null && !replied
    readonly property string status: conversation.cancels ? Texts.say("cancels") : tool === "" ? Texts.say("thinks") : Texts.language === "en" ? Reply.toolName(tool) : Reply.visible(tool)
    // Milliseconds since the motion began. Each part of the sign follows it.
    property real beat: 0
    readonly property int gap: 12

    // What the open turn did last. A note says nothing about that.
    function look() {
        const messages = conversation.messages;
        let index = messages.count - 1;
        while (index > 0 && messages.get(index).kind === "note")
            index--;

        replied = messages.get(index).kind === "reply";
        tool = "";
        // Tools can run side by side, and the first one can outlast the others.
        for (; index >= 0 && messages.get(index).kind !== "question" && tool === ""; index--) {
            if (messages.get(index).state === "in_progress")
                tool = messages.get(index).text;
        }
    }

    // From 0 to 1 and back in one period. `part` moves the start.
    function wave(period, part) {
        return (1 - Math.cos((beat / period + part) * 2 * Math.PI)) / 2;
    }

    function clock(milliseconds) {
        const seconds = Math.max(0, Math.floor(milliseconds / 1000));

        return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
    }

    visible: active
    height: active ? gap + label.implicitHeight : 0

    Connections {
        target: working.conversation.messages

        function onRowsInserted() {
            working.look();
        }

        function onDataChanged() {
            working.look();
        }
    }

    // An animation would draw each frame of the screen, and the software renderer
    // pays for each one. These steps are enough for a motion this slow.
    Timer {
        property real start: 0

        interval: 30
        repeat: true
        running: working.active
        onRunningChanged: {
            start = Date.now();
            working.beat = 0;
        }
        onTriggered: working.beat = Date.now() - start
    }

    component Star: Shape {
        id: star

        property real size

        width: size
        height: size

        ShapePath {
            strokeWidth: -1
            fillColor: working.theme.colors.primary
            startX: star.size / 2
            startY: 0

            PathQuad {
                x: star.size
                y: star.size / 2
                controlX: star.size * 0.58
                controlY: star.size * 0.42
            }

            PathQuad {
                x: star.size / 2
                y: star.size
                controlX: star.size * 0.58
                controlY: star.size * 0.58
            }

            PathQuad {
                x: 0
                y: star.size / 2
                controlX: star.size * 0.42
                controlY: star.size * 0.58
            }

            PathQuad {
                x: star.size / 2
                y: 0
                controlX: star.size * 0.42
                controlY: star.size * 0.42
            }
        }
    }

    Item {
        id: sign

        width: 28
        height: 28
        anchors.verticalCenter: label.verticalCenter

        Star {
            y: 4
            size: 20
            rotation: working.beat * 0.03
            scale: 0.85 + 0.25 * working.wave(2400, 0)
        }

        Star {
            x: 18
            y: 1
            size: 9
            scale: 0.6 + 0.5 * working.wave(2400, 0.35)
        }

        Star {
            x: 18
            y: 18
            size: 9
            scale: 0.6 + 0.5 * working.wave(2400, 0.7)
        }
    }

    Text {
        id: label

        y: working.gap
        anchors.left: sign.right
        anchors.leftMargin: 8
        width: Math.min(implicitWidth, working.width - x - time.width - 10)
        textFormat: Text.PlainText
        elide: Text.ElideRight
        maximumLineCount: 1
        font.pixelSize: 15
        color: working.theme.colors.on_surface
        text: working.status
    }

    // A veil in the color of the panel, with a clear gap that moves. So the light
    // on the text needs no shader and no second text.
    Item {
        anchors.fill: label
        clip: true

        Rectangle {
            id: veil

            readonly property color shade: working.theme.tint("surface", 0.45)
            readonly property real light: 50

            x: (label.width + 2 * light) * (working.beat % 2400 / 2400) - light - width / 2
            width: 2 * label.width + 4 * light
            height: parent.height
            gradient: Gradient {
                orientation: Gradient.Horizontal

                GradientStop {
                    position: 0.5 - veil.light / veil.width
                    color: veil.shade
                }

                GradientStop {
                    position: 0.5
                    color: "transparent"
                }

                GradientStop {
                    position: 0.5 + veil.light / veil.width
                    color: veil.shade
                }
            }
        }
    }

    Text {
        id: time

        anchors.left: label.right
        anchors.leftMargin: 10
        anchors.baseline: label.baseline
        textFormat: Text.PlainText
        font.pixelSize: 12
        color: working.theme.colors.on_surface_variant
        text: working.clock(working.now - working.conversation.started)
    }
}
