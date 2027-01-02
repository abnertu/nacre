// One message of the conversation. Each text is untrusted: only Reply.js writes
// rich text.
import QtQuick
import "Reply.js" as Reply

Column {
    id: message

    required property string kind
    required property string text
    // The property `state` of an item names its own states.
    required property var model
    required property var theme

    readonly property bool isQuestion: kind === "question"
    readonly property var marks: ({
            pending: "waits",
            in_progress: "runs",
            completed: "done",
            failed: "failed",
            stopped: "stopped"
        })
    readonly property var blocks: kind === "reply" ? Reply.blocks(text, String(theme.colors.primary)) : [
        {
            code: false,
            text
        }
    ]

    readonly property bool hasLongWord: /\S{2000}/.test(text)

    signal linkActivated(string url)
    signal linkHovered(string url)

    spacing: 6

    // A tool, a note or an error.
    Text {
        visible: ["tool", "note", "error"].includes(message.kind)
        width: parent.width
        textFormat: Text.PlainText
        wrapMode: Text.Wrap
        horizontalAlignment: message.kind === "note" ? Text.AlignHCenter : Text.AlignLeft
        font.pixelSize: 12
        color: message.kind === "error" || message.model.state === "failed" ? message.theme.colors.error : message.theme.colors.on_surface_variant
        text: message.kind === "tool" ? `${Reply.visible(message.text)}  ·  ${message.marks[message.model.state] ?? message.model.state}` : message.text
    }

    Repeater {
        model: message.isQuestion || message.kind === "reply" ? message.blocks : []

        Rectangle {
            id: block

            required property var modelData
            readonly property int inset: modelData.code || message.isQuestion ? 10 : 0

            x: message.isQuestion ? message.width - width : 0
            width: message.isQuestion ? Math.min(message.width * 0.85, content.implicitWidth + 2 * inset) : message.width
            height: content.height + 2 * inset
            radius: 10 * message.theme.radius
            color: message.isQuestion ? message.theme.tint("primary", 0.22) : modelData.code ? message.theme.colors.surface_variant : "transparent"

            TextEdit {
                id: content

                x: block.inset
                y: block.inset
                width: block.width - 2 * block.inset
                readOnly: true
                selectByMouse: true
                textFormat: message.kind === "reply" && !block.modelData.code ? TextEdit.RichText : TextEdit.PlainText
                // The time to wrap one long word grows with its square.
                wrapMode: block.modelData.code || message.hasLongWord ? TextEdit.WrapAnywhere : TextEdit.Wrap
                font.family: block.modelData.code ? "monospace" : Application.font.family
                font.pixelSize: block.modelData.code ? 13 : 15
                color: message.theme.colors.on_surface
                selectionColor: message.theme.colors.primary
                selectedTextColor: message.theme.colors.on_primary
                text: block.modelData.text
                onLinkActivated: url => message.linkActivated(url)
                onLinkHovered: url => message.linkHovered(url)

                HoverHandler {
                    cursorShape: content.hoveredLink ? Qt.PointingHandCursor : Qt.IBeamCursor
                }
            }
        }
    }
}
