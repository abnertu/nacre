// The key of speech, and the connection to the speech program. The program holds
// the microphone, so a lost connection closes it.
import QtQuick
import Quickshell
import Quickshell.Io
import "Texts.js" as Texts

Scope {
    id: speech

    // The socket of the program, or "" without speech.
    required property string path
    required property Conversation conversation

    // "listens" while the key is down, "writes" until the text is there, or "".
    property string phase: ""
    property bool microphone: false
    // The RMS of the last block, 0 to 1.
    property real loudness: 0
    // Why the key did nothing, or what came instead of a text.
    property string notice: ""
    property string pending: ""
    // A request for approval ended the recording, not the user.
    property bool interrupted: false

    // `end` is "release", or "limit" or "request" when the user did not end the
    // recording and so does not expect the text to leave.
    signal written(string text, string end)

    function pressed() {
        if (path === "" || phase === "listens")
            return;

        if (phase === "writes") {
            notice = Texts.say("lastWords");
        } else if (conversation.approval !== null) {
            notice = Texts.say("requestFirst");
        } else if (conversation.busy) {
            notice = Texts.say("replyFirst");
        } else {
            notice = "";
            phase = "listens";
            interrupted = false;
            wait(10);
            send("listen");
            socket.connected = true;
        }
    }

    function released() {
        if (phase !== "listens")
            return;

        phase = "writes";
        wait(60);
        send("stop");
    }

    // End without a text.
    function drop() {
        if (phase === "")
            return;

        send("drop");
        end("");
    }

    function closed() {
        notice = "";
        if (phase === "listens")
            drop();
    }

    function send(action) {
        pending += `${JSON.stringify({
            do: action
        })}\n`;
        flush();
    }

    function flush() {
        if (!socket.connected || pending === "")
            return;

        socket.write(pending);
        socket.flush();
        pending = "";
    }

    function end(reason) {
        phase = "";
        microphone = false;
        loudness = 0;
        pending = "";
        notice = reason;
        limit.stop();
        socket.connected = false;
    }

    // The text for a key of the speech program.
    function reason(key) {
        return Texts.say(`speech-${key}` in Texts.texts ? `speech-${key}` : "speech-failed");
    }

    function lost() {
        if (phase !== "")
            end(Texts.say("speechGone"));
    }

    function wait(seconds) {
        limit.interval = seconds * 1000;
        limit.restart();
    }

    function take(line) {
        let message;
        try {
            message = JSON.parse(line);
        } catch (error) {
            return;
        }

        if (phase === "")
            return;

        switch (message?.is) {
        case "mic":
            microphone = message.on === true;
            if (microphone) {
                // Longer than the program itself lets a recording last.
                if (phase === "listens")
                    wait(35);
            } else if (phase === "listens") {
                // The time limit, and the key is still down.
                phase = "writes";
                wait(60);
            }

            break;
        case "level":
            loudness = Number(message.value) || 0;
            break;
        case "text":
            notice = "";
            // First the signal: the cloud goes on when the text becomes a question.
            written(String(message.text), message.stopped === true ? "limit" : interrupted ? "request" : "release");
            end(notice);
            break;
        case "nothing":
            end(reason(message.why));
            break;
        case "error":
            end(reason(message.code));
        }
    }

    // While a request is open, the microphone stays closed.
    Connections {
        target: speech.conversation

        function onApprovalChanged() {
            if (speech.conversation.approval === null || speech.phase !== "listens")
                return;

            speech.interrupted = true;
            speech.released();
        }
    }

    Timer {
        id: limit

        onTriggered: speech.end(Texts.say("speechHangs"))
    }

    Socket {
        id: socket

        path: speech.path
        parser: SplitParser {
            onRead: line => speech.take(line)
        }
        onConnectionStateChanged: connected ? speech.flush() : speech.lost()
        onError: speech.lost()
    }
}
