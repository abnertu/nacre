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
  # speech.py with a stand-in for the recognizer: the microphone opens only with a
  # model. The arguments are speech.py and settings with a model.
  speech = pkgs.writeText "speech-with-a-stand-in.py" ''
    import json, runpy, sys, types

    program, settings = sys.argv[1:]
    runtime = types.ModuleType("sherpa_onnx")
    runtime.OfflineRecognizer = type("Recognizer", (), {"from_fixture": lambda num_threads: None})
    sys.modules["sherpa_onnx"] = runtime
    sys.argv = [program, settings]
    runpy.run_path(program, run_name="__main__")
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
      # The VM has no sound device, and `pw-record` ends without a source.
      services.pipewire.extraConfig.pipewire."90-microphone"."context.objects" = [
        {
          factory = "adapter";
          args = {
            "factory.name" = "support.null-audio-sink";
            "node.name" = "fixture-microphone";
            "media.class" = "Audio/Source/Virtual";
            "audio.position" = [ "MONO" ];
            "object.linger" = true;
          };
        }
      ];
      virtualisation.memorySize = 4096;
      virtualisation.cores = 4;
      virtualisation.diskSize = 4096;
      # The default VGA has no KMS driver that Hyprland can use.
      virtualisation.qemu.options = [ "-vga none -device virtio-gpu-pci" ];
    };
  testScript = ''
    import json
    import shlex
    import time
    from typing import Any


    def user(command):
        return machine.succeed(f"su - fixture -c '${session} {command}'")

    def hold(down, *keys):
        # `sendkey` cannot hold V alone: it waits its time after each event, so V
        # goes down only that time after SUPER.
        arguments: Any = {
            "events": [
                {"type": "key", "data": {"down": down, "key": {"type": "qcode", "data": key}}}
                for key in keys
            ]
        }
        assert machine.qmp_client is not None
        machine.qmp_client.send("input-send-event", arguments)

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

    with subtest("SUPER+V opens the assistant and starts its speech program"):
        machine.wait_until_succeeds("su - fixture -c '${session} hyprctl globalshortcuts' | grep -q assistant-talk", timeout=60)
        machine.fail("su - fixture -c '${session} systemctl --user is-active assistant-speech.service'")
        # The machine has no model, so the microphone stays closed.
        machine.send_key("meta_l-v")
        machine.wait_until_succeeds("su - fixture -c '${session} hyprctl -j layers' | grep -q nix-config-assistant", timeout=10)
        # The account itself may not read this journal.
        machine.wait_until_succeeds("journalctl _SYSTEMD_USER_UNIT=assistant-speech.service | grep -q 'error: no-model'", timeout=30)
        machine.fail("pgrep -x pw-record")

    with subtest("SUPER+V holds the microphone open until its release"):
        start = machine.succeed("systemctl --user --machine=fixture@ show -P ExecStart assistant-speech.service | sed 's/.*argv\\[\\]=//; s/ ;.*//'").split()
        settings = json.loads(machine.succeed(f"cat {start[-1]}"))
        settings["model"] = {"kind": "fixture", "files": {}, "options": {}}
        unit = f"[Service]\nExecStart=\nExecStart={start[0]} -I -B ${speech} {start[-2]} /run/speech.json\n"
        directory = "/run/systemd/user/assistant-speech.service.d"
        machine.succeed(
            f"mkdir -p {directory}",
            f"echo {shlex.quote(unit)} > {directory}/stand-in.conf",
            f"echo {shlex.quote(json.dumps(settings))} > /run/speech.json",
            "systemctl --user --machine=fixture@ daemon-reload",
            "systemctl --user --machine=fixture@ stop assistant-speech.service",
        )
        try:
            hold(True, "meta_l", "v")
            machine.wait_until_succeeds("pgrep -x pw-record", timeout=20)
            time.sleep(2)
            machine.succeed("pgrep -x pw-record")
            hold(False, "v", "meta_l")
            # Well before the limit of 28 s, which also closes the microphone.
            machine.wait_until_fails("pgrep -x pw-record", timeout=10)
            machine.wait_until_succeeds("journalctl _SYSTEMD_USER_UNIT=assistant-speech.service | grep -q 'recorded '", timeout=10)
        except Exception:
            print(machine.execute("journalctl _SYSTEMD_USER_UNIT=assistant-speech.service + USER_UNIT=assistant-speech.service")[1])
            raise

        machine.send_key("meta_l-c")
        machine.wait_until_fails("su - fixture -c '${session} hyprctl -j layers' | grep -q nix-config-assistant", timeout=10)

    with subtest("SUPER+C opens the assistant"):
        # A key before Quickshell has registered its shortcut does nothing.
        machine.wait_until_succeeds("su - fixture -c '${session} hyprctl globalshortcuts' | grep -q 'nix-config:assistant '", timeout=60)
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
