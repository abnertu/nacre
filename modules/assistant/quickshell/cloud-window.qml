// The window of the cloud, a process of its own on the default renderer. It lies
// over the panel and takes no click and no key. CloudProcess.qml starts it and
// sends its state. It ends with the connection.
import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland

ShellRoot {
    id: shell

    property var state: null

    Socket {
        path: Quickshell.env("CLOUD_SOCKET")
        connected: true
        parser: SplitParser {
            onRead: line => shell.state = JSON.parse(line)
        }
        onConnectionStateChanged: {
            if (!connected)
                Qt.quit();
        }
        onError: Qt.quit()
    }

    Motion {
        id: motion

        voice: shell.state?.voice ?? ""
        loudness: shell.state?.loudness ?? 0
    }

    PanelWindow {
        visible: shell.state !== null
        screen: Quickshell.screens.find(screen => screen.name === shell.state?.screen) ?? null
        color: "transparent"
        exclusionMode: ExclusionMode.Ignore
        anchors.top: true
        implicitWidth: 400
        implicitHeight: 216
        mask: Region {}
        WlrLayershell.margins.top: shell.state?.top ?? 0
        WlrLayershell.namespace: "nix-config-assistant-cloud"
        WlrLayershell.layer: WlrLayer.Overlay
        WlrLayershell.keyboardFocus: WlrKeyboardFocus.None

        ShaderCloud {
            anchors.fill: parent
            colors: shell.state?.colors ?? ({
                    primary: "transparent",
                    secondary: "transparent",
                    surface: "transparent"
                })
            motion: motion
        }
    }
}
