// What the bar button shows while the panel is closed, as one word in a file:
// `waits` while a request for approval is open, and `idle` otherwise. systemd
// removes the directory when the process ends, so no word outlives a crash.
// FileView writes no empty text at its start, so the normal state has a word too.
import QtQuick
import Quickshell
import Quickshell.Io

FileView {
    required property Conversation conversation
    // Whether the window is open.
    required property bool shown
    // The program of the shell.
    required property string noctalia

    readonly property string word: conversation.approval !== null && !shown ? "waits" : "idle"

    path: `${Quickshell.env("XDG_RUNTIME_DIR")}/nix-config-assistant/state`
    preload: false
    // In order, and complete before the widget reads.
    blockWrites: true
    // The word can come before the path while the component loads.
    onWordChanged: {
        if (path !== "")
            setText(word);
    }
    Component.onCompleted: setText(word)
    // The widget watches no file. It also reads the word when it loads, so this
    // call may fail while Noctalia does not run.
    onSaved: Quickshell.execDetached([noctalia, "msg", "plugin", "forma/assistant:button", "all", "changed"])
}
