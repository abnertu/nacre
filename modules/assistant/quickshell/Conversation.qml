// The state of the conversation: the connection, the messages and the open turn.
import QtQuick
import Quickshell
import Quickshell.Io
import "Acp.js" as Acp
import "Texts.js" as Texts

Scope {
    id: conversation

    // The socket of the assistant.
    required property string path

    // { kind, key, text, state }. `kind` is question, reply, tool, note or error.
    readonly property ListModel messages: ListModel {}
    property bool busy: false
    // The open turn waits for the end of a cancel.
    property bool cancels: false
    property real started: 0
    // { title, input, deadline } with `input` as text, or null without an open request.
    property var approval: null
    // The next text answers a question of the assistant.
    property bool awaitsInput: false
    property var acp: null

    // The unit runs as long as the session, so old messages go.
    readonly property int kept: 200
    // Characters of one reply. With 200000, a reply of short list lines needs
    // about 500 MiB.
    readonly property int replyLimit: 50000
    property bool earlier: false
    property string decision: ""

    // A question that did not leave the panel.
    signal returned(string text)

    function ask(text) {
        if (busy)
            return;

        busy = true;
        started = Date.now();
        decision = "";
        add("question", "", text, "");
        acp.ask(text);
    }

    function cancel() {
        cancels = busy;
        acp.cancel();
    }

    // `kind` is "allow_once" or "reject_once".
    function answer(kind) {
        decision = kind;
        acp.answer(kind);
    }

    function add(kind, key, text, state) {
        messages.append({
            kind,
            key,
            text,
            state
        });
        if (messages.count > kept)
            messages.remove(0);
    }

    function extend(key, text) {
        const index = find("reply", key);
        const shown = index < 0 ? "" : messages.get(index).text;
        const room = replyLimit - shown.length;
        // The turn has its note already.
        if (room <= 0)
            return;

        if (index < 0)
            add("reply", key, text.slice(0, room), "");
        else
            messages.setProperty(index, "text", shown + text.slice(0, room));

        if (text.length >= room)
            add("note", "", Texts.say("cut", {
                count: replyLimit
            }), "");
    }

    // The entry of this turn with the key, or -1.
    function find(kind, key) {
        for (let index = messages.count - 1; index >= 0; index--) {
            const entry = messages.get(index);
            if (entry.kind === "question")
                return -1;

            if (entry.kind === kind && entry.key === key)
                return index;
        }

        return -1;
    }

    function take(name, data) {
        switch (name) {
        case "session":
            // The assistant knows nothing of the messages above.
            if (earlier)
                messages.insert(messages.count - 1, {
                    kind: "note",
                    key: "",
                    text: Texts.say("newConversation"),
                    state: ""
                });

            earlier = true;
            break;
        case "text":
            extend(data.id, data.text);
            break;
        case "tool":
            {
                const index = find("tool", data.id);
                if (index < 0)
                    add("tool", data.id, data.title, data.status);
                else if (data.status !== "")
                    messages.setProperty(index, "state", data.status);

                break;
            }
        case "permission":
            approval = {
                title: data.title,
                input: data.input,
                deadline: data.seconds > 0 ? Date.now() + data.seconds * 1000 : 0
            };
            break;
        case "settled":
            approval = null;
            break;
        case "awaitsInput":
            awaitsInput = data.value;
            break;
        case "finished":
            finish(data);
            break;
        case "error":
            add("error", "", data.text, "");
            break;
        case "log":
            console.warn("assistant:", data.text);
        }
    }

    function finish(data) {
        busy = false;
        cancels = false;
        // A call without a result ended with the turn.
        for (let index = messages.count - 1; index >= 0 && messages.get(index).kind !== "question"; index--) {
            if (["pending", "in_progress"].includes(messages.get(index).state))
                messages.setProperty(index, "state", "stopped");
        }

        if (data.state === "error")
            add("error", "", data.text, "");
        else if (data.state === "cancelled")
            add("note", "", Texts.say(decision === "reject_once" ? "rejected" : "cancelled"), "");
        else if (data.state === "max_turn_requests")
            add("note", "", Texts.say("stoppedAtLimit"), "");

        if (!data.sent)
            returned(data.question);
    }

    Component.onCompleted: acp = Acp.client({
        connect: () => {
            socket.connected = true;
        },
        disconnect: () => {
            socket.connected = false;
        },
        write: line => {
            socket.write(line);
            socket.flush();
        },
        wait: milliseconds => {
            limit.stop();
            limit.interval = milliseconds;
            if (milliseconds > 0)
                limit.start();
        },
        say: Texts.say,
        event: take
    })

    Timer {
        id: limit

        onTriggered: conversation.acp.expired()
    }

    // The parser for lines holds a line without an end, of any size. So this one
    // takes the bytes, and Acp.js counts them.
    StdioCollector {
        id: collector

        waitForEnd: false
        onDataChanged: {
            const chunk = new Uint8Array(data);
            // The socket keeps all bytes for a collector. Another parser without
            // a marker takes them out.
            socket.parser = drain;
            socket.parser = collector;
            conversation.acp.receive(chunk);
        }
    }

    SplitParser {
        id: drain

        splitMarker: ""
    }

    Socket {
        id: socket

        path: conversation.path
        parser: collector
        onConnectionStateChanged: connected ? conversation.acp.connected() : conversation.acp.lost()
        // A socket that is missing or that refuses changes no state.
        onError: conversation.acp.lost()
    }
}
