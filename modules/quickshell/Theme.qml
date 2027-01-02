// The colors and the style values of the overview and of the assistant. They follow Noctalia, without
// its settings and state files, because those can hold keys.
import QtQuick
import Quickshell
import Quickshell.Io

Scope {
    id: theme

    required property string noctalia

    // The colors without a theme file.
    readonly property var bundled: ({
            surface: "#1a1b26",
            surface_variant: "#24283b",
            on_surface: "#c0caf5",
            on_surface_variant: "#a9b1d6",
            primary: "#7aa2f7",
            on_primary: "#16161e",
            secondary: "#bb9af7",
            error: "#f7768e",
            outline: "#565f89"
        })
    // A file that cannot be read, or that lacks a color, changes nothing.
    property var colors: bundled
    readonly property real radius: radiusValue.value
    readonly property real border: borderValue.value
    readonly property real scale: scaleValue.value
    readonly property var styles: [radiusValue, borderValue, scaleValue]

    // The border of a pick or a target stays when Noctalia draws no borders.
    function strong(width) {
        return width - 1 + Math.max(1, border);
    }

    // The space that keeps a square corner inside a round one of `corner`.
    function inset(corner) {
        return Math.max(strong(3), corner * (1 - Math.SQRT1_2)) + 1;
    }

    function tint(name, alpha) {
        return Qt.alpha(colors[name], alpha);
    }

    // Noctalia can start after this process. So each open asks again for a value
    // that the last read did not get, and no open waits for the answer.
    function retry() {
        styles.filter(style => !style.known).forEach(style => style.read());
    }

    function take(text) {
        let next;
        try {
            next = JSON.parse(text);
        } catch (error) {
            return;
        }

        if (Object.keys(bundled).every(name => /^#[0-9a-f]{6}$/i.test(next?.[name])))
            colors = next;
    }

    component StyleValue: Scope {
        id: style

        required property string key
        property real value: 1
        property bool known: false

        function read() {
            process.running = true;
        }

        Process {
            id: process

            command: [theme.noctalia, "msg", "config-get", style.key]
            stdout: StdioCollector {
                id: output
            }
            stderr: StdioCollector {
                id: errors
            }
            onExited: code => {
                const number = parseFloat(output.text);
                // An unset key looks as the shell does with its default.
                const unset = errors.text.includes("path not found");
                style.known = unset || (code === 0 && number >= 0);
                if (style.known)
                    style.value = unset ? 1 : number;
            }
        }
    }

    StyleValue {
        id: radiusValue

        key: "shell.corner_radius_scale"
    }

    StyleValue {
        id: borderValue

        key: "shell.panel.border_width"
    }

    StyleValue {
        id: scaleValue

        key: "accessibility.ui_scale"
    }

    FileView {
        path: `${Quickshell.env("XDG_STATE_HOME") || `${Quickshell.env("HOME")}/.local/state`}/nix-config/overview-theme.json`
        watchChanges: true
        // The file is missing until Noctalia starts for the first time.
        printErrors: false
        onLoaded: theme.take(text())
        onFileChanged: {
            reload();
            theme.styles.forEach(style => style.read());
        }
    }

    Component.onCompleted: retry()
}
