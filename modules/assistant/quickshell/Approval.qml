// The request to run one tool, with all of its arguments.
import QtQuick
import "Reply.js" as Reply
import "Texts.js" as Texts

Rectangle {
    id: approval

    required property var theme
    required property var request
    // The time now, in milliseconds.
    required property real now
    // Whether a person can see the panel.
    required property bool shown

    // False for the first moment: a click or a key that was on its way to
    // something else decides nothing.
    property bool settled: false
    // Whether the end of the arguments was in view.
    property bool read: false
    readonly property int seconds: request ? Math.max(0, Math.ceil((request.deadline - now) / 1000)) : 0

    // `kind` is "allow_once" or "reject_once".
    signal decided(string kind)

    function begin() {
        settled = false;
        pause.restart();
    }

    function look() {
        if (settled && shown && details.contentY + details.height >= input.height - 1)
            read = true;
    }

    // Scrolls the arguments. Returns whether the key belongs to them: it does not
    // when they fit. In the first moment, the key was for something else.
    function scroll(key) {
        const last = Math.max(0, input.height - details.height);
        const places = {
            [Qt.Key_Home]: 0,
            [Qt.Key_End]: last,
            [Qt.Key_Up]: details.contentY - 30,
            [Qt.Key_Down]: details.contentY + 30,
            [Qt.Key_PageUp]: details.contentY - details.height * 0.8,
            [Qt.Key_PageDown]: details.contentY + details.height * 0.8
        };
        if (last === 0 || !(key in places))
            return false;

        if (!settled)
            return true;

        details.contentY = Math.max(0, Math.min(last, places[key]));

        return true;
    }

    onRequestChanged: {
        read = false;
        details.contentY = 0;
        begin();
    }
    onShownChanged: begin()
    visible: request !== null
    implicitHeight: column.height + 24
    radius: 10 * theme.radius
    color: theme.tint("error", 0.12)
    border.width: theme.strong(1)
    border.color: theme.colors.error

    Timer {
        id: pause

        interval: 700
        onTriggered: {
            approval.settled = true;
            approval.look();
        }
    }

    Column {
        id: column

        x: 12
        y: 12
        width: parent.width - 24
        spacing: 10

        Text {
            width: parent.width
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            font.pixelSize: 15
            font.bold: true
            color: approval.theme.colors.on_surface
            text: approval.request ? Texts.say("run", {
                tool: Reply.visible(approval.request.title)
            }) : ""
        }

        Flickable {
            id: details

            width: parent.width
            height: Math.min(180, input.height)
            contentHeight: input.height
            clip: true
            interactive: approval.settled
            boundsBehavior: Flickable.StopAtBounds
            onContentYChanged: approval.look()

            TextEdit {
                id: input

                width: details.width - 10
                readOnly: true
                selectByMouse: true
                textFormat: TextEdit.PlainText
                wrapMode: TextEdit.WrapAnywhere
                font.family: "monospace"
                font.pixelSize: 13
                color: approval.theme.colors.on_surface
                text: approval.request ? Reply.visible(approval.request.input) : ""
            }
        }

        ScrollMark {
            parent: details
            theme: approval.theme
            view: details
        }

        Row {
            spacing: 10

            ActionButton {
                theme: approval.theme
                ready: approval.settled && approval.read
                text: Texts.say("allow")
                onPressed: approval.decided("allow_once")
            }

            ActionButton {
                theme: approval.theme
                tone: "error"
                ready: approval.settled
                text: Texts.say("reject")
                onPressed: approval.decided("reject_once")
            }

            Text {
                anchors.verticalCenter: parent.verticalCenter
                visible: approval.request !== null && approval.request.deadline > 0
                textFormat: Text.PlainText
                font.pixelSize: 12
                color: approval.theme.colors.on_surface_variant
                text: Texts.say("timeLeft", {
                    time: `${Math.floor(approval.seconds / 60)}:${String(approval.seconds % 60).padStart(2, "0")}`
                })
            }

            Text {
                anchors.verticalCenter: parent.verticalCenter
                visible: approval.settled && !approval.read
                textFormat: Text.PlainText
                font.pixelSize: 12
                color: approval.theme.colors.on_surface
                text: Texts.say("readFirst")
            }
        }
    }
}
