// The panel of the assistant. Hyprland opens it through a global shortcut, so no
// process starts between the key and the first frame. A turn goes on while the
// panel is closed.

// The module of GlobalShortcut does not name the module of its base type, so the
// linter finds neither. It reports the base type at a line that does not use it.
// qmllint disable import
import QtQuick
import Quickshell
import Quickshell.Hyprland
import Quickshell.Io
import Quickshell.Wayland
import "Reply.js" as Reply

ShellRoot {
    id: shell

    property bool open: false
    // What Nix decided: the socket and the paths of the programs.
    readonly property var configuration: {
        try {
            return JSON.parse(settingsFile.text());
        } catch (error) {
            return {};
        }
    }

    function show() {
        open = true;
        style.retry();
        panel.focusField();
    }

    function openLink(url) {
        const address = Reply.argument(url);
        if (address === "")
            return;

        open = false;
        // A service of its own: the browser outlives this unit, and does not get
        // the renderer of this process.
        Quickshell.execDetached([configuration.uwsm, "app", "-t", "service", "--", configuration.xdgOpen, address]);
    }

    FileView {
        id: settingsFile

        path: Qt.resolvedUrl("settings.json")
        blockLoading: true
    }

    Theme {
        id: style

        noctalia: shell.configuration.noctalia ?? "noctalia"
    }

    Conversation {
        id: conversation

        path: shell.configuration.socket ?? ""
    }

    Mark {
        conversation: conversation
        shown: shell.open
        noctalia: style.noctalia
    }

    GlobalShortcut { // qmllint disable unresolved-type
        appid: "nix-config"
        name: "assistant"
        description: "Assistant"
        onPressed: shell.open ? shell.open = false : shell.show()
    }

    PanelWindow {
        id: window

        visible: shell.open
        screen: Quickshell.screens.find(screen => screen.name === Hyprland.focusedMonitor?.name) ?? null
        color: "transparent"
        exclusionMode: ExclusionMode.Ignore
        implicitWidth: Math.min(760, (screen?.width ?? 760) - 40)
        implicitHeight: Math.min(720, (screen?.height ?? 720) - 120)
        WlrLayershell.namespace: "nix-config-assistant"
        WlrLayershell.layer: WlrLayer.Overlay
        WlrLayershell.keyboardFocus: WlrKeyboardFocus.Exclusive

        Panel {
            id: panel

            anchors.fill: parent
            theme: style
            conversation: conversation
            shown: shell.open
            onClosed: shell.open = false
            onLinkActivated: url => shell.openLink(url)
        }
    }
}
