// A shortcut that `quickshell ipc call` presses and releases, in place of Hyprland.
import Quickshell
import Quickshell.Io

Scope {
    id: shortcut

    property string appid
    property string name
    property string description

    signal pressed
    signal released

    IpcHandler {
        target: shortcut.name

        function press(): void {
            shortcut.pressed();
        }

        function release(): void {
            shortcut.released();
        }
    }
}
