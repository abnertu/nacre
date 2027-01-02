// Asks each question of the environment in the real panel, in place of shell.qml:
// a layer surface needs a compositor. It answers each request with real clicks
// and keys. Then it prints the messages.
import QtQuick
import QtTest
import Quickshell

ShellRoot {
    id: shell

    readonly property var footer: panel.view.footerItem
    readonly property string sign: footer?.active ? footer.status : ""
    property var questions: JSON.parse(Quickshell.env("QUESTIONS"))

    onSignChanged: console.log(`SIGN ${sign || (conversation.busy ? "hidden" : "ended")};`)

    // The steps after a request opens, one for each `pause`.
    property var steps: []

    function button(item, label) {
        if (item.text === label && item.tone !== undefined)
            return item;

        for (const child of item.children) {
            const found = button(child, label);
            if (found)
                return found;
        }

        return null;
    }

    function click(label) {
        event.mouseClick(button(panel, label), 10, 10, Qt.LeftButton, Qt.NoModifier, -1);
    }

    function press(key) {
        event.keyClick(key, Qt.NoModifier, -1);
    }

    // Each step that must decide nothing comes before the one that decides.
    function decide(task) {
        const allow = () => click("Allow once");
        // At once, and soon after: where the conversation was a moment before.
        allow();
        press(Qt.Key_Tab);
        press(Qt.Key_Space);
        press(Qt.Key_End);
        early.restart();
        if (task === "Report")
            steps = [allow];
        else if (task === "Reopen")
            steps = [() => panel.shown = false, () => {
                    panel.shown = true;
                    allow();
                }, () => click("Reject")];
        else if (task === "Vanish")
            // The server closes the connection soon after.
            steps = [() => panel.shown = false];
        else
            // The arguments do not fit. The focus is on Allow.
            steps = [() => {
                    allow();
                    press(Qt.Key_Space);
                    press(Qt.Key_PageDown);
                    allow();
                    press(Qt.Key_End);
                    press(Qt.Key_Home);
                    console.log("SCROLLED");
                    press(Qt.Key_Space);
                }];
        pause.restart();
    }

    TestEvent {
        id: event
    }

    Timer {
        id: up

        interval: 100
        onTriggered: shell.press(Qt.Key_PageUp)
    }

    Timer {
        id: early

        interval: 400
        onTriggered: {
            shell.click("Allow once");
            shell.press(Qt.Key_Space);
        }
    }

    Timer {
        id: pause

        interval: 900
        onTriggered: {
            shell.steps.shift()();
            if (shell.steps.length > 0)
                restart();
        }
    }

    function next() {
        if (conversation.busy)
            return;

        if (questions.length > 0) {
            const question = questions.shift();
            if (question === "work, closed")
                panel.shown = false;

            panel.draft = question;
            panel.send();
            if (question === "work, read above")
                up.start();

            return;
        }

        const messages = [];
        for (let index = 0; index < conversation.messages.count; index++) {
            const entry = conversation.messages.get(index);
            messages.push([entry.kind, entry.text, entry.state]);
        }

        console.log(`RESULT ${JSON.stringify({
            messages,
            draft: panel.draft,
            height: panel.view.contentHeight,
            end: panel.view.atYEnd
        })}`);
        Qt.quit();
    }

    Theme {
        id: style

        noctalia: "noctalia"
    }

    Conversation {
        id: conversation

        path: Quickshell.env("SOCKET")
        onApprovalChanged: {
            if (approval === null)
                console.log("DECIDED");

            if (approval !== null)
                Qt.callLater(() => shell.decide(JSON.parse(approval.input).task));
        }
    }

    Window {
        visible: true
        width: 760
        height: 720

        Panel {
            id: panel

            anchors.fill: parent
            theme: style
            conversation: conversation
        }
    }

    Mark {
        conversation: conversation
        shown: panel.shown
        noctalia: "noctalia"
    }

    Timer {
        interval: 50
        repeat: true
        running: true
        onTriggered: shell.next()
    }
}
