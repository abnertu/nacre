# The NixOS desktop: the workstation fixture boots, tty1 autologin starts the
# Hyprland session through UWSM, and the session's services answer. The VM has
# no GPU: virtio-gpu without 3D, so Mesa renders in software.
{ inputs, pkgs }:
let
  mkFlake = import ../../../lib/mk-flake.nix { inherit inputs; };
  desktop = mkFlake { modules = [ ../../../checks/fixtures/nixos-desktop/configuration.nix ]; };
  # Runs a command in the fixture's session, with its Wayland and D-Bus environment.
  session = pkgs.writeShellScript "in-session" ''
    export XDG_RUNTIME_DIR=/run/user/$(id -u)
    export DBUS_SESSION_BUS_ADDRESS=unix:path=$XDG_RUNTIME_DIR/bus
    while IFS= read -r line; do
      case "$line" in
        WAYLAND_DISPLAY=* | HYPRLAND_INSTANCE_SIGNATURE=* | QT_PLUGIN_PATH=*) export "$line" ;;
      esac
    done < <(systemctl --user show-environment)
    exec "$@"
  '';
  # Succeeds when the session's Qt plugin path holds the fcitx5 input context.
  qtInputContext = pkgs.writeShellScript "qt-input-context" ''
    IFS=: read -ra directories <<<"$QT_PLUGIN_PATH"
    for directory in "''${directories[@]}"; do
      [[ -e $directory/platforminputcontexts/libfcitx5platforminputcontextplugin.so ]] && exit 0
    done
    echo "no fcitx5 Qt input context in QT_PLUGIN_PATH=$QT_PLUGIN_PATH" >&2
    exit 1
  '';
in
pkgs.testers.runNixOSTest {
  name = "nixos-desktop";
  node.pkgsReadOnly = false;
  nodes.machine =
    { lib, ... }:
    {
      imports = [ desktop.nixosModules.default ];
      # The test VM turns timesyncd off; Forma's timesyncd settings need it.
      services.timesyncd.enable = lib.mkForce true;
      # The test VM boots its kernel directly; it has no boot loader to install.
      boot.loader.grub.enable = lib.mkForce false;
      virtualisation.memorySize = 4096;
      virtualisation.cores = 4;
      virtualisation.diskSize = 4096;
      # The default VGA has no KMS driver that Hyprland can use.
      virtualisation.qemu.options = [ "-vga none -device virtio-gpu-pci" ];
    };
  testScript = ''
    import json


    def user(command):
        return machine.succeed(f"su - fixture -c '${session} {command}'")

    machine.wait_for_unit("multi-user.target")

    with subtest("tty1 autologin starts Hyprland through UWSM"):
        machine.wait_until_succeeds("loginctl list-sessions --no-legend | grep -E 'fixture +seat0 .* tty1'", timeout=120)
        machine.wait_until_succeeds("su - fixture -c '${session} systemctl --user is-active wayland-wm@hyprland.desktop.service'", timeout=120)
        machine.wait_until_succeeds("su - fixture -c '${session} hyprctl monitors' | grep -q '^Monitor '", timeout=120)
        errors = [e for e in json.loads(user("hyprctl -j configerrors")) if e.strip()]
        assert errors == [], f"Hyprland configuration errors: {errors}"

    with subtest("the session of an account without a password starts unlocked"):
        machine.fail("pgrep -u fixture hyprlock")
        machine.send_key("meta_l-ret")
        machine.wait_until_succeeds("su - fixture -c '${session} hyprctl -j clients' | grep -q ghostty", timeout=60)

    with subtest("Noctalia and the overview run with a valid configuration"):
        # The nixpkgs wrapper keeps argv[0] but renames the process.
        machine.wait_until_succeeds("pgrep -u fixture -f '^/run/current-system/sw/bin/noctalia$'", timeout=60)
        machine.wait_until_succeeds("pgrep -u fixture -f '^/run/current-system/sw/bin/quickshell -c overview$'", timeout=60)
        report = user("noctalia config validate /home/fixture/.config/noctalia/config.toml 2>&1")
        print(report)
        assert "warn" not in report.lower() and "error" not in report.lower(), report

    with subtest("the home installs the taskbar plugin and Noctalia runs it"):
        machine.wait_until_succeeds("su - fixture -c '${session} noctalia msg plugins list' | grep -E '^forma/taskbar .* enabled$'", timeout=60)
        machine.wait_until_succeeds("pgrep -u fixture -f '^/nix/store/.*-scene.py$'", timeout=60)

    with subtest("SUPER+C opens the assistant"):
        # A key before Quickshell has registered its shortcut does nothing.
        machine.wait_until_succeeds("su - fixture -c '${session} hyprctl globalshortcuts' | grep -q assistant", timeout=60)
        machine.send_key("meta_l-c")
        machine.wait_until_succeeds("su - fixture -c '${session} hyprctl -j layers' | grep -q nix-config-assistant", timeout=10)

    with subtest("SUPER+A opens the overview"):
        machine.wait_until_succeeds("su - fixture -c '${session} hyprctl globalshortcuts' | grep -q overview", timeout=60)
        machine.send_key("meta_l-a")
        machine.wait_until_succeeds("su - fixture -c '${session} hyprctl -j layers' | grep -q nix-config-overview", timeout=10)

    with subtest("fontconfig finds the bundled fonts and a machine font"):
        families = user("fc-list : family")
        for family in ("Noto Sans CJK TC", "Hack"):
            assert family in families, f"font family {family} missing: {families}"

    with subtest("interface text uses Inter, and Chinese text a Traditional Chinese font"):
        matches = {
            pattern: user(f"fc-match '{pattern}' family").strip()
            for pattern in ("sans-serif:lang=en", "system-ui:lang=en", "sans-serif:charset=4e2d")
        }
        assert matches == {
            "sans-serif:lang=en": "Inter",
            "system-ui:lang=en": "Inter",
            "sans-serif:charset=4e2d": "Noto Sans CJK TC",
        }, matches

    with subtest("fcitx5 offers chewing and hangul to GTK and Qt clients"):
        # fcitx5-remote reports 0 while no input field has focus; the bus name shows that it runs.
        machine.wait_until_succeeds("su - fixture -c '${session} busctl --user status org.fcitx.Fcitx5'", timeout=60)
        methods = user("busctl --user call org.fcitx.Fcitx5 /controller org.fcitx.Fcitx.Controller1 AvailableInputMethods")
        # hangul comes from a machine package that no catalog entry names.
        for method in ("chewing", "hangul"):
            assert f'"{method}"' in methods, f"input method {method} missing: {methods}"
        addons = user("busctl --user call org.fcitx.Fcitx5 /controller org.fcitx.Fcitx.Controller1 GetAddons")
        print(addons)
        for addon in ("chewing", "dbusfrontend", "waylandim"):
            assert f'"{addon}"' in addons, f"fcitx5 addon {addon} missing: {addons}"
        user("${qtInputContext}")
        machine.succeed("test -e /run/current-system/sw/lib/gtk-3.0/3.0.0/immodules/im-fcitx5.so")

    with subtest("gvfs serves the session"):
        user("${pkgs.glib.bin}/bin/gio info trash:///")

    with subtest("PipeWire, WirePlumber and the portals answer; no unit failed"):
        user("pw-cli info 0")
        machine.wait_until_succeeds("su - fixture -c '${session} systemctl --user is-active wireplumber.service'", timeout=60)
        user("busctl --user call org.freedesktop.portal.Desktop /org/freedesktop/portal/desktop org.freedesktop.DBus.Properties Get ss org.freedesktop.portal.Settings version")
        backend = user("busctl --user call org.freedesktop.impl.portal.desktop.hyprland /org/freedesktop/portal/desktop org.freedesktop.DBus.Introspectable Introspect")
        assert "org.freedesktop.impl.portal.ScreenCast" in backend, backend
        # A unit that starts or restarts can still fail.
        machine.wait_until_succeeds("test -z \"$(systemctl list-jobs --no-legend)\"", timeout=60)
        machine.wait_until_succeeds("test -z \"$(su - fixture -c '${session} systemctl --user list-jobs --no-legend')\"", timeout=60)
        failed = machine.succeed("systemctl --failed --no-legend --plain") + user("systemctl --user --failed --no-legend --plain")
        assert failed.strip() == "", f"failed units:\n{failed}"
  '';
}
