// The content of the panel: the messages, a request and the text field.
pragma ComponentBehavior: Bound

import QtQuick
import "Texts.js" as Texts

Rectangle {
    id: panel

    required property var theme
    required property Conversation conversation
    required property Speech speech
    // Whether another process draws the cloud.
    required property bool overlaid

    // Whether the window is open.
    property bool shown: true
    property real now: Date.now()
    property string link: ""
    property alias draft: field.text
    readonly property alias view: list
    // The open turn answers a spoken question.
    property bool spoken: false
    // What the cloud shows: "listens", "thinks" or "".
    readonly property string voice: {
        if (speech.phase === "listens")
            return "listens";

        return speech.phase === "writes" || spoken && conversation.busy && conversation.approval === null ? "thinks" : "";
    }
    // The cloud takes the place of the sign that the assistant works.
    readonly property bool showsWork: voice === ""
    // Whether the field holds nothing, also no text that the input method composes.
    readonly property bool blank: field.text.trim() === "" && field.preeditText === ""
    // The place of the cloud from the top of the panel.
    readonly property real cloudTop: status.y + cloud.y

    signal closed
    signal linkActivated(string url)

    function focusField() {
        field.forceActiveFocus();
    }

    function send() {
        if (conversation.busy || field.text.trim() === "")
            return;

        const text = field.text;
        field.clear();
        speech.notice = "";
        conversation.ask(text);
    }

    // A text that the user does not expect to leave at once waits in the field.
    function take(text, end) {
        if (shown && end === "release" && !conversation.busy && blank) {
            field.clear();
            spoken = true;
            conversation.ask(text);

            return;
        }

        // Chinese takes no space between two sentences.
        const space = /[!-~]$/.test(field.text) || (/\S$/.test(field.text) && /^[!-~]/.test(text)) ? " " : "";
        field.insert(field.length, space + text);
        // A move of the cursor would end the work of the input method.
        if (field.preeditText === "")
            field.cursorPosition = field.length;

        speech.notice = Texts.say(end === "limit" ? "limitReached" : "inField");
    }

    function scroll(part) {
        const last = Math.max(list.originY, list.originY + list.contentHeight - list.height);
        list.contentY = Math.max(list.originY, Math.min(last, list.contentY + part * list.height));
        list.follow = list.atYEnd;
    }

    // While a request is open, the keys that scroll belong to its arguments.
    function scrollRequest(event) {
        return conversation.approval !== null && (event.modifiers & ~Qt.KeypadModifier) === 0 && request.scroll(event.key);
    }

    radius: 16 * theme.radius
    color: theme.colors.surface
    border.width: theme.border
    border.color: theme.colors.outline

    Keys.onPressed: event => {
        if (event.key === Qt.Key_Escape) {
            if (speech.phase !== "")
                speech.drop();
            else if (conversation.busy && !conversation.cancels)
                conversation.cancel();
            else
                closed();

            event.accepted = true;
        } else if (scrollRequest(event)) {
            event.accepted = true;
        } else if (event.key === Qt.Key_PageUp || event.key === Qt.Key_PageDown) {
            scroll(event.key === Qt.Key_PageUp ? -0.8 : 0.8);
            event.accepted = true;
        }
    }

    onShownChanged: {
        if (!shown)
            speech.closed();
    }

    Connections {
        target: panel.speech

        function onWritten(text, end) {
            panel.take(text, end);
        }
    }

    Connections {
        target: panel.conversation

        function onBusyChanged() {
            if (!panel.conversation.busy)
                panel.spoken = false;
        }

        function onReturned(text) {
            if (field.text === "")
                field.text = text;
        }

        function onApprovalChanged() {
            panel.now = Date.now();
            // The buttons are gone, and with them their focus.
            if (panel.conversation.approval === null)
                panel.focusField();
        }
    }

    Timer {
        interval: 1000
        repeat: true
        triggeredOnStart: true
        running: panel.conversation.busy && panel.shown
        onTriggered: panel.now = Date.now()
    }

    ListView {
        id: list

        // The end of the conversation stays in view until a person scrolls up.
        property bool follow: true

        anchors {
            top: parent.top
            left: parent.left
            right: parent.right
            bottom: status.top
            margins: 16
            bottomMargin: 8
        }
        clip: true
        spacing: 12
        boundsBehavior: Flickable.StopAtBounds
        // A reply can be higher than the view.
        cacheBuffer: 2000
        model: panel.conversation.messages
        delegate: Message {
            width: list.width - 10
            theme: panel.theme
            onLinkHovered: url => panel.link = url
            onLinkActivated: url => panel.linkActivated(url)
        }
        footer: Working {
            width: list.width - 10
            theme: panel.theme
            conversation: panel.conversation
            shown: panel.shown && panel.showsWork
            now: panel.now
        }
        onCountChanged: {
            if (count > 0 && model.get(count - 1).kind === "question")
                follow = true;
        }
        onMovementEnded: follow = atYEnd
        onContentHeightChanged: Qt.callLater(stay)
        onHeightChanged: Qt.callLater(stay)

        function stay() {
            if (follow)
                positionViewAtEnd();
        }

        ScrollMark {
            parent: list
            theme: panel.theme
            view: list
        }
    }

    Text {
        anchors.centerIn: list
        visible: list.count === 0
        textFormat: Text.PlainText
        font.pixelSize: 15
        color: panel.theme.colors.on_surface_variant
        text: Texts.say("empty")
    }

    Column {
        id: status

        anchors {
            left: parent.left
            right: parent.right
            bottom: parent.bottom
            margins: 16
        }
        spacing: 8

        Approval {
            id: request

            width: parent.width
            shown: panel.shown
            theme: panel.theme
            request: panel.conversation.approval
            now: panel.now
            onDecided: kind => panel.conversation.answer(kind)
        }

        Row {
            visible: panel.conversation.awaitsInput
            spacing: 10

            Text {
                anchors.verticalCenter: parent.verticalCenter
                textFormat: Text.PlainText
                font.pixelSize: 12
                color: panel.theme.colors.secondary
                text: Texts.say("answers")
            }

            ActionButton {
                theme: panel.theme
                tone: "secondary"
                implicitHeight: 26
                text: Texts.say("dropQuestion")
                onPressed: {
                    panel.conversation.cancel();
                    panel.focusField();
                }
            }
        }

        Cloud {
            id: cloud

            width: parent.width
            theme: panel.theme
            voice: panel.voice
            loudness: panel.speech.loudness
            microphone: panel.speech.microphone
            overlaid: panel.overlaid
        }

        Text {
            width: parent.width
            visible: text !== ""
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            font.pixelSize: 12
            color: panel.theme.colors.secondary
            text: panel.speech.notice
        }

        Rectangle {
            width: parent.width
            height: Math.min(140, field.height) + 20
            radius: 10 * panel.theme.radius
            color: panel.theme.colors.surface_variant
            border.width: panel.theme.strong(1)
            border.color: field.activeFocus ? panel.theme.colors.primary : panel.theme.colors.outline

            Flickable {
                id: entry

                x: 10
                y: 10
                width: parent.width - 20
                height: parent.height - 20
                contentHeight: field.height
                clip: true
                boundsBehavior: Flickable.StopAtBounds

                TextEdit {
                    id: field

                    width: entry.width
                    focus: true
                    activeFocusOnTab: true
                    selectByMouse: true
                    textFormat: TextEdit.PlainText
                    wrapMode: TextEdit.Wrap
                    font.pixelSize: 15
                    color: panel.theme.colors.on_surface
                    selectionColor: panel.theme.colors.primary
                    selectedTextColor: panel.theme.colors.on_primary
                    onCursorRectangleChanged: {
                        if (cursorRectangle.y < entry.contentY)
                            entry.contentY = cursorRectangle.y;
                        else if (cursorRectangle.y + cursorRectangle.height > entry.contentY + entry.height)
                            entry.contentY = cursorRectangle.y + cursorRectangle.height - entry.height;
                    }
                    Keys.onPressed: event => {
                        const isEnter = event.key === Qt.Key_Return || event.key === Qt.Key_Enter;
                        if (isEnter && !(event.modifiers & Qt.ShiftModifier)) {
                            panel.send();
                            event.accepted = true;
                        } else if (panel.scrollRequest(event)) {
                            event.accepted = true;
                        } else if (event.key === Qt.Key_Tab || event.key === Qt.Key_Backtab) {
                            nextItemInFocusChain(event.key === Qt.Key_Tab).forceActiveFocus();
                            event.accepted = true;
                        }
                    }
                }
            }
        }

        // A label of a link can name another address than the link opens.
        Text {
            width: parent.width
            textFormat: Text.PlainText
            elide: Text.ElideMiddle
            font.pixelSize: 11
            color: panel.theme.colors.on_surface_variant
            text: {
                if (panel.link !== "")
                    return panel.link;

                if (panel.voice === "listens" && panel.blank && !panel.conversation.busy)
                    return Texts.say("releaseSends");

                if (panel.speech.phase !== "")
                    return Texts.say("escapeDrops");

                return Texts.say(panel.conversation.busy && !panel.conversation.cancels ? "cancelKey" : "keys");
            }
        }
    }
}
