# pyright: standard
"""Assert systemd relationships on generated units, including repeated keys."""

import json
import os
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

INPUTS = json.loads(os.environ["TEST_INPUTS"])
UNITS = Path(INPUTS["units"])


def unit(name):
    values = {}
    for line in (UNITS / (name + ".service")).read_text().splitlines():
        key, separator, value = line.partition("=")
        if separator:
            values.setdefault(key, []).extend(
                value.split()
                if key in {"After", "Before", "Wants", "Requires", "WantedBy", "PartOf"}
                else [value]
            )

    return values


class SessionTests(unittest.TestCase):
    def test_launcher_wait_bounds_slow_calls_and_degrades(self):
        _bash, script, _busctl, _sleep, _seconds = unit("vicinae")["ExecStartPre"][
            0
        ].split()
        with tempfile.TemporaryDirectory() as directory:
            fake = Path(directory) / "busctl"
            # Only a wait that a mode must not reach is longer than the time limit.
            for mode, seconds in (("ready", 600), ("unavailable", 1), ("hung", 1)):
                fake.write_text(
                    f"#!{sys.executable}\n"
                    "import sys, time\n"
                    f"mode = {mode!r}\n"
                    "if mode == 'ready': raise SystemExit(0)\n"
                    "if mode == 'hung':\n"
                    "    timeout = next((float(a.split('=')[1][:-1]) "
                    "for a in sys.argv if a.startswith('--timeout=') "
                    "and a.endswith('s')), 600)\n"
                    "    time.sleep(timeout)\n"
                    "raise SystemExit(1)\n"
                )
                fake.chmod(0o755)
                with self.subTest(mode):
                    subprocess.run(
                        ["bash", script, str(fake), "sleep", str(seconds)],
                        check=True,
                        timeout=30,
                    )

    def test_noctalia_storage_keeps_its_key_out_of_the_home(self):
        storage = UNITS / "../../noctalia/storage.toml"
        self.assertEqual(storage.exists(), INPUTS["storage"])
        self.assertFalse(
            (
                UNITS / "../../.." / ".local/share/noctalia/file-key-v1/master-key"
            ).exists()
        )

    def test_overview_unit_comes_with_its_configuration(self):
        # The unit follows the graphical-session switch; so must its files.
        self.assertTrue((UNITS / "quickshell-overview.service").exists())
        self.assertTrue((UNITS / "../../quickshell/overview/shell.qml").exists())

    def test_assistant_unit_and_its_configuration_follow_the_option(self):
        for path in (
            UNITS / "quickshell-assistant.service",
            UNITS / "../../quickshell/assistant/shell.qml",
            UNITS / "assistant-speech.socket",
            UNITS / "assistant-speech.service",
        ):
            self.assertEqual(path.exists(), INPUTS["plugins"])

    def test_plugins_follow_their_options(self):
        enabled = UNITS / "../../noctalia/nix-config-plugins.toml"
        self.assertEqual(enabled.exists(), INPUTS["plugins"])
        for name, written in (
            ("assistant", "settings.luau"),
            ("taskbar", "paths.luau"),
        ):
            plugin = UNITS / "../../../.local/share/noctalia/plugins" / name
            self.assertEqual(plugin.exists(), INPUTS["plugins"])
            if INPUTS["plugins"]:
                # Home Manager makes each link again at every activation. Noctalia
                # sees that for a link to a file, not for a link to a directory.
                self.assertTrue(plugin.is_symlink())
                self.assertTrue((plugin / written).exists())

        if INPUTS["plugins"]:
            # Noctalia takes the last list of its files, not all of them.
            self.assertEqual(
                tomllib.loads(enabled.read_text())["plugins"]["enabled"],
                ["forma/assistant", "forma/taskbar"],
            )

    def test_noctalia_restarts_for_a_change_of_the_plugin_only(self):
        unit, other, changed, off = (
            Path(path).read_text() for path in INPUTS["noctalia"]
        )
        self.assertEqual(unit, other)
        self.assertEqual(len({unit, changed, off}), 3)

    def test_tray_consumers_and_degraded_launcher(self):
        names = ["tailscale-systray", "vesktop", "vicinae"]
        if INPUTS["openrazer"]:
            names.append("polychromatic-tray")

        for name in names:
            config = unit(name)
            self.assertIn("noctalia.service", config["After"])
            self.assertIn("noctalia.service", config["Wants"])
            self.assertIn("graphical-session.target", config["PartOf"])


if __name__ == "__main__":
    unittest.main()
