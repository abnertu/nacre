// The process that draws the cloud with the graphics card. It lives only while
// the cloud shows: the panel keeps the software renderer, which needs no
// graphics memory. The process gets the whole state as one JSON line for each
// change, and no text.
import QtQuick
import Quickshell
import Quickshell.Io

Scope {
    id: cloud

    // The program that runs cloud-window.qml.
    required property string quickshell
    // Whether the panel shows a cloud that this process draws.
    required property bool shown
    required property string voice
    required property real loudness
    required property var colors
    // The screen of the panel, and the place of the cloud from its top.
    required property string screen
    required property real top

    readonly property string path: `${Quickshell.env("XDG_RUNTIME_DIR")}/nix-config-assistant/cloud`
    readonly property string line: `${JSON.stringify({
        voice: shown ? voice : "",
        loudness,
        colors,
        screen,
        top
    })}\n`
    readonly property bool wanted: shown && voice !== ""

    onWantedChanged: {
        fade.stop();
        if (wanted)
            process.running = true;
        else if (shown)
            fade.start();
        else
            finish();
    }

    onShownChanged: {
        // Nothing may stay over a panel that is gone.
        if (!shown)
            finish();
    }

    function finish() {
        if (!process.running)
            return;

        process.running = false;
        kill.restart();
    }

    Timer {
        id: fade

        interval: 400
        onTriggered: cloud.finish()
    }

    // A renderer that hangs ignores the first signal, and its last frame would
    // stay over the panel.
    Timer {
        id: kill

        interval: 500
        onTriggered: process.signal(9)
    }

    SocketServer {
        active: true
        path: cloud.path
        handler: Socket {
            id: link

            function send() {
                write(cloud.line);
                flush();
            }

            onConnectionStateChanged: {
                if (connected)
                    send();
            }

            property Connections changes: Connections {
                target: cloud

                function onLineChanged() {
                    link.send();
                }
            }
        }
    }

    Process {
        id: process

        onExited: kill.stop()
        command: [cloud.quickshell, "--no-color", "-p", Quickshell.shellPath("cloud-window.qml")]
        // qmllint disable incompatible-type
        environment: ({
                QT_QUICK_BACKEND: null,
                CLOUD_SOCKET: cloud.path
            })
        // qmllint enable incompatible-type
    }
}
