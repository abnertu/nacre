# pyright: standard
"""Public operations against temporary homes and fake native/Nix commands."""

import contextlib
import functools
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from host_engine import write_executable
from testing import load_module, running

INPUTS = json.loads(os.environ["TEST_INPUTS"])
PROCPS_BIN = Path(INPUTS["procps"])
EXTERNAL_FIRST = Path(INPUTS["externalFirst"])
EXTERNAL_SECOND = Path(INPUTS["externalSecond"])
sync_path = Path(INPUTS["sync"])
sys.path.insert(0, str(sync_path.parent))
sync = load_module("sync", sync_path)


class Fixture(unittest.TestCase):
    """Temporary homes and fake native and Nix commands."""

    def setUp(self):
        self.root = root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.repo, self.config, self.state = [
            root / n for n in ("repo", "config", "state")
        ]
        self.target = self.repo / "homes/test/noctalia/config.toml"
        self.target.parent.mkdir(parents=True)
        self.target.write_text('[theme]\nmode="dark"\n')
        self.config.mkdir()
        self.state.mkdir()
        self.settings = self.state / "settings.toml"
        self.control = root / "control"
        self.commands = []
        self.defaults = root / "defaults.toml"
        self.defaults.write_text("")
        self.selected = self.target
        self.reported_root = self.repo
        self.reported_origin = None
        self.built_mismatch = False
        self.change_snapshot_after_build = False
        self.tracked = True
        self.exported: dict = {"theme": {"mode": "light"}}
        self.fail_build = self.fail_switch = self.running = self.mismatch = False
        self.built = None
        self.mutate_after_build = False
        self.validation_warning = False
        self.validation_output = None
        self.instance = sync.Sync(
            self.repo,
            "test",
            "test@host",
            self.config,
            self.state,
            self.control,
            self.run_fake,
            plugins=["forma/assistant", "forma/taskbar"],
        )
        self.instance.stopped = self.stopped
        self.instance.show = self.run_fake

    def stopped(self):
        sync.require(not self.running, "Exit Noctalia")

    def run_fake(self, argv, env=None, cwd=None):
        self.commands.append(argv)
        if argv[0] == "git":
            if "rev-parse" in argv:
                return str(self.repo).encode()

            sync.require(self.tracked, "snapshot is not tracked")

            return b"tracked"

        if Path(argv[0]).name == "noctalia":
            if len(argv) > 2 and argv[2] == "validate":
                candidate = sync.parse(Path(argv[3]).read_bytes())
                enabled = candidate.get("plugins", {}).get("enabled", [])
                used = set(candidate.get("plugin_settings", {})) | {
                    widget["type"].partition(":")[0]
                    for widget in candidate.get("widget", {}).values()
                    if "/" in widget["type"]
                }
                is_unknown = used - set(enabled)
                is_bad = self.validation_warning or is_unknown
                fallback = b"WARN fixture" if is_bad else b"valid"

                return self.validation_output or fallback

            return sync.encode(self.exported)

        if Path(argv[0]).name == "nix":
            return self.run_fake_nix(argv)

        if Path(argv[0]).name == "activate":
            self.assertTrue(Path(argv[0]).exists())
            self.assertEqual(argv[1:], ["--driver-version", "0"])
            sync.require(not self.fail_switch, "fake activation failure")
            self.exported = (
                {}
                if self.mismatch
                else sync.merge(
                    self.built,
                    sync.parse(sync.read(self.settings)),
                )
            )

            return b""

        raise AssertionError("Unexpected command")

    def run_fake_nix(self, argv):
        if argv[1] == "eval":
            return json.dumps(
                {
                    "enabled": True,
                    "baseline": str(self.defaults),
                    "snapshot": str(self.reported_origin or self.selected)
                    if self.selected
                    else None,
                    "snapshotFile": str(self.selected) if self.selected else None,
                }
            ).encode()

        if argv[1:3] == ["flake", "metadata"]:
            return json.dumps({"path": str(self.reported_root)}).encode()

        if argv[1] == "path-info":
            # The fake NixOS build lists the deployment's closure in a file.
            return (Path(argv[-1]) / "closure").read_bytes()

        if argv[1] == "build":
            sync.require(not self.fail_build, "fake build failure")
            self.built = sync.merge(
                sync.parse(self.defaults.read_bytes()),
                sync.parse(sync.read(self.selected)) if self.selected else {},
            )
            if self.built_mismatch:
                self.built["theme"] = {"mode": "light"}

            output = Path(argv[argv.index("--out-link") + 1])
            output.mkdir()
            (output / "activate").write_text("fixture")
            built = output / "home-files/.config/noctalia/config.toml"
            built.parent.mkdir(parents=True)
            built.write_bytes(sync.encode(self.built))
            if self.change_snapshot_after_build:
                self.selected = self.repo / "redirected.toml"
                self.selected.write_bytes(self.target.read_bytes())

            if self.mutate_after_build:
                (self.repo / "flake.nix").write_text("different composition")
                (self.repo / "flake.lock").write_text("different lock")

            return b""

        raise AssertionError("Unexpected Nix command")


class SyncTests(Fixture):
    def test_capture_uses_materialized_file_from_a_lazy_flake_source(self):
        self.reported_root = self.repo.parent / "lazy-flake-source"
        self.reported_origin = self.reported_root / self.target.relative_to(self.repo)
        self.exported = {"theme": {"mode": "dark"}}
        self.assertTrue(self.instance.check())
        self.exported["theme"]["mode"] = "light"
        self.instance.capture()
        self.assertEqual(
            sync.parse(self.target.read_bytes()), {"theme": {"mode": "light"}}
        )

    def test_capture_writes_only_differences_to_selected_tracked_file(self):
        alternate = self.repo / "preferences.toml"
        alternate.write_text("")
        self.selected = alternate
        self.defaults.write_text(
            '[theme]\nmode="dark"\n[bar.default]\nposition="top"\n'
        )
        self.exported = {
            "theme": {"mode": "dark"},
            "bar": {"default": {"position": "bottom"}},
        }
        self.assertFalse(self.instance.check())
        self.tracked = False
        with self.assertRaisesRegex(RuntimeError, "tracked"):
            self.instance.capture()

        self.tracked = True
        self.instance.capture()
        self.assertEqual(
            sync.parse(alternate.read_bytes()),
            {"bar": {"default": {"position": "bottom"}}},
        )
        self.assertEqual(self.target.read_text(), '[theme]\nmode="dark"\n')
        self.assertTrue(self.instance.check())
        self.exported["bar"]["default"]["position"] = "top"
        self.instance.capture()
        self.assertEqual(sync.parse(alternate.read_bytes()), {})
        self.assertTrue(self.instance.check())

    def test_capture_check_exits_3_only_on_drift(self):
        command = ["noctalia-config", "capture", "--check", "--user=test"]
        command += ["--home-configuration=test@host", "--platform=arch"]
        for live, status in (("light", 3), ("dark", 0)):
            self.exported = {"theme": {"mode": live}}
            with (
                self.subTest(live),
                mock.patch.object(sync, "Sync", return_value=self.instance),
                mock.patch.object(sys, "argv", command),
            ):
                self.assertEqual(sync.main(), status)

    def test_check_takes_the_selection_of_its_own_home_from_the_caller(self):
        selection = json.loads(self.run_fake_nix(["nix", "eval"]))
        roots = {
            "NOCTALIA_CONFIG_HOME": str(self.config),
            "NOCTALIA_STATE_HOME": str(self.state),
            "XDG_STATE_HOME": str(self.control),
        }
        for home, evaluations in (("test@host", 0), ("other@host", 1)):
            self.commands.clear()
            command = ["noctalia-config", "capture", "--check", "--user=test"]
            command += ["--home-configuration=test@host", "--platform=arch"]
            command += [f"--repo={self.repo}", "--selection"]
            command += [json.dumps(selection | {"home": home})]
            with (
                self.subTest(home),
                mock.patch.dict(os.environ, roots),
                mock.patch.object(
                    sync, "Sync", functools.partial(sync.Sync, run=self.run_fake)
                ),
                mock.patch.object(sys, "argv", command),
            ):
                self.assertEqual(sync.main(), sync.UNCAPTURED)
                self.assertEqual(
                    sum(argv[1] == "eval" for argv in self.commands), evaluations
                )

    def declared_templates(self):
        """What Noctalia exports for the templates that Forma declares."""
        return {
            "nix-config-session-lock": {
                "input_path": "/nix/store/fixture-theme.template",
                "output_path": "$XDG_STATE_HOME/nix-config/session-lock-theme",
            },
            "nix-config-overview": {
                "input_path": "/nix/store/fixture-overview.template",
                "output_path": "$XDG_STATE_HOME/nix-config/overview-theme.json",
            },
        }

    def test_check_accepts_the_templates_that_follow_the_theme(self):
        self.exported = {
            "theme": {
                "mode": "dark",
                "templates": {"user": self.declared_templates()},
            }
        }
        self.assertTrue(self.instance.check())

        # Each choice of a person in the same section still counts.
        for change in (
            {"mode": "light"},
            {"source": "wallpaper"},
            {"wallpaper_scheme": "m3-vibrant"},
            {"source": "builtin", "builtin": "Nord"},
            {"templates": {"user": {"mine": {"enabled": True}}}},
            {"templates": {"user": {"nix-config-session-lock": {"enabled": False}}}},
        ):
            with self.subTest(change):
                before = self.exported
                self.exported = sync.merge(before, {"theme": change})
                self.assertFalse(self.instance.check())
                self.exported = before

        self.exported["bar"] = {"position": "left"}
        self.assertFalse(self.instance.check())

    def test_capture_takes_the_settings_of_the_taskbar_and_of_no_other_plugin(self):
        self.exported["plugin_settings"] = {
            "forma/taskbar": {"pinned": ["thunar"]},
            "other/plugin": {"api_token": "synthetic-private-marker"},
        }
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.instance.capture()

        self.assertRegex(output.getvalue(), "Excluded sections .*: plugin_settings;")
        self.assertEqual(
            sync.parse(self.target.read_bytes())["plugin_settings"],
            {"forma/taskbar": {"pinned": ["thunar"]}},
        )
        self.assertTrue(self.instance.check())

    def test_capture_takes_a_widget_of_an_installed_plugin_only(self):
        widget = {"widget": {"ask": {"type": "forma/assistant:button"}}}
        self.exported |= widget
        self.instance.capture()
        self.assertEqual(
            sync.parse(self.target.read_bytes())["widget"], widget["widget"]
        )

        before = self.target.read_bytes()
        self.exported["widget"]["ask"]["type"] = "forma/absent:button"
        with self.assertRaises(RuntimeError):
            self.instance.capture()

        self.assertEqual(self.target.read_bytes(), before)

    def test_capture_leaves_out_the_templates_that_follow_the_theme(self):
        self.exported = {
            "theme": {
                "mode": "light",
                "templates": {
                    "user": sync.merge(
                        self.declared_templates(),
                        {
                            "nix-config-session-lock": {"enabled": False},
                            "mine": {"enabled": True},
                        },
                    )
                },
            }
        }
        self.instance.capture()
        self.assertEqual(
            sync.parse(self.target.read_bytes()),
            {
                "theme": {
                    "mode": "light",
                    "templates": {
                        "user": {
                            "nix-config-session-lock": {"enabled": False},
                            "mine": {"enabled": True},
                        }
                    },
                }
            },
        )

    def test_a_snapshot_with_an_old_template_needs_a_new_capture(self):
        old = {"nix-config-session-lock": {"input_path": "/nix/store/old.template"}}
        self.target.write_bytes(
            sync.encode({"theme": {"mode": "dark", "templates": {"user": old}}})
        )
        self.exported = {
            "theme": {
                "mode": "dark",
                "templates": {"user": self.declared_templates()},
            }
        }
        self.assertFalse(self.instance.check())
        self.instance.capture()
        self.assertEqual(
            sync.parse(self.target.read_bytes()), {"theme": {"mode": "dark"}}
        )
        self.assertTrue(self.instance.check())

    def test_baseline_only_check_reports_drift_and_capture_requires_selection(self):
        self.selected = None
        self.defaults.write_text('[theme]\nmode="dark"\n')
        self.assertFalse(self.instance.check())
        with self.assertRaisesRegex(RuntimeError, "selected"):
            self.instance.capture()

        self.exported = {"theme": {"mode": "dark"}}
        self.assertTrue(self.instance.check())
        self.assertEqual(self.target.read_text(), '[theme]\nmode="dark"\n')

    def test_replace_keeps_gui_siblings_of_bundled_values(self):
        self.selected = None
        self.defaults.write_text('[bar.default]\nposition="top"\n')
        self.settings.write_text('[bar.default]\nposition="bottom"\nthickness=42\n')
        with self.assertRaisesRegex(RuntimeError, "override conflicts"):
            self.instance.deploy(dry_run=True)

        self.instance.deploy(replace=True)
        self.assertEqual(
            sync.parse(self.settings.read_bytes()),
            {"bar": {"default": {"thickness": 42}}},
        )
        self.assertEqual(
            self.exported["bar"]["default"], {"position": "top", "thickness": 42}
        )

    def test_built_preferences_mismatch_stops_before_any_override_change(self):
        original = '[theme]\nmode="light"\n'
        self.settings.write_text(original)
        self.built_mismatch = True
        with self.assertRaisesRegex(RuntimeError, "Built Noctalia preferences"):
            self.instance.deploy(replace=True)

        self.assertEqual(self.settings.read_text(), original)
        self.assertFalse(self.instance.pending.exists())

    def test_selected_snapshot_change_during_build_stops_activation(self):
        self.change_snapshot_after_build = True
        with self.assertRaisesRegex(RuntimeError, "preferences changed during build"):
            self.instance.deploy()

        self.assertFalse(
            any(Path(argv[0]).name == "activate" for argv in self.commands)
        )

    def test_external_snapshot_redirect_with_identical_contents_stops_activation(self):
        self.selected = EXTERNAL_FIRST
        original = self.instance.show

        def redirect(arguments):
            result = original(arguments)
            if arguments[:2] == ["/usr/bin/nix", "build"]:
                self.selected = EXTERNAL_SECOND

            return result

        self.instance.show = redirect
        with self.assertRaisesRegex(RuntimeError, "preferences changed during build"):
            self.instance.deploy()

        self.assertFalse(
            any(Path(argv[0]).name == "activate" for argv in self.commands)
        )

    def test_gui_edit_during_post_build_evaluation_is_preserved(self):
        self.settings.write_text('[theme]\nmode="light"\n')
        updated = '[theme]\nmode="light"\n[weather]\ncity="newer fixture"\n'
        original = self.instance.run

        def edit(arguments):
            if self.built is not None and arguments[:2] == ["/usr/bin/nix", "eval"]:
                self.settings.write_text(updated)

            return original(arguments)

        self.instance.run = edit
        with self.assertRaisesRegex(RuntimeError, "GUI settings changed"):
            self.instance.deploy(replace=True)

        self.assertEqual(self.settings.read_text(), updated)
        self.assertFalse(self.instance.pending.exists())
        self.assertFalse(tuple(self.control.glob("settings-*.toml")))

    def test_gui_edit_as_shell_stops_is_preserved(self):
        self.settings.write_text('[theme]\nmode="light"\n')
        updated = '[theme]\nmode="light"\n[weather]\ncity="newer fixture"\n'
        stopped = self.instance.stopped

        def finish_writing():
            stopped()
            self.settings.write_text(updated)

        self.instance.stopped = finish_writing
        with self.assertRaisesRegex(RuntimeError, "GUI settings changed"):
            self.instance.deploy(replace=True)

        self.assertEqual(self.settings.read_text(), updated)
        self.assertFalse(self.instance.pending.exists())
        self.assertFalse(tuple(self.control.glob("settings-*.toml")))

    def test_capture_filters_policy_and_review_sections(self):
        self.exported.update(
            {
                "storage": {"key_file": "/private/key"},
                "calendar": {"accounts": [{"password": "fixture"}]},
                "shell": {"command": "private fixture"},
                "future": {},
            }
        )
        self.instance.capture()
        self.assertEqual(
            sync.parse(self.target.read_bytes()), {"theme": {"mode": "light"}}
        )
        self.assertFalse(
            any(argv[:2] == ["/usr/bin/nix", "run"] for argv in self.commands)
        )

    def test_capture_omits_empty_review_keys_from_live_export(self):
        self.exported = {"theme": {"mode": "light", "hook": [], "password": ""}}
        self.instance.capture()
        self.assertEqual(
            sync.parse(self.target.read_bytes()), {"theme": {"mode": "light"}}
        )
        self.assertTrue(self.instance.check())

    def test_capture_includes_desktop_widgets(self):
        self.exported.update(
            {
                "desktop_widgets": {
                    "schema_version": 2,
                    "widget_order": ["desktop-widget-1"],
                    "widget": {
                        "desktop-widget-1": {
                            "type": "clock",
                            "settings": {"clock_style": "digital"},
                        }
                    },
                }
            }
        )
        self.instance.capture()
        captured = sync.parse(self.target.read_bytes())
        self.assertIn("desktop_widgets", captured)
        self.assertEqual(captured["desktop_widgets"]["schema_version"], 2)

    def test_wallpaper_is_reviewed_and_deployed_without_touching_other_state(self):
        wallpaper = {
            "enabled": True,
            "fill_mode": "crop",
            "default": {
                "path": "/home/test/Pictures/Wallpapers/Noctalia/moonlight.png"
            },
        }
        self.exported["wallpaper"] = wallpaper
        self.instance.capture()
        self.assertEqual(sync.parse(self.target.read_bytes())["wallpaper"], wallpaper)
        self.settings.write_text(
            '[wallpaper.default]\npath="/tmp/old.png"\n[weather]\ncity="fixture"\n'
        )
        with self.assertRaisesRegex(RuntimeError, "override conflicts"):
            self.instance.deploy()

        self.instance.deploy(replace=True)
        self.assertEqual(
            sync.parse(self.settings.read_bytes()), {"weather": {"city": "fixture"}}
        )
        self.assertEqual(self.exported["wallpaper"], wallpaper)

    def test_wallpaper_commands_are_excluded_from_capture(self):
        self.exported["wallpaper"] = {
            "default": {"path": "/tmp/moonlight.png"},
            "action": "exec fixture",
        }
        self.instance.capture()
        self.assertNotIn("wallpaper", sync.parse(self.target.read_bytes()))

    def test_capture_filters_desktop_widgets_with_review_keys(self):
        self.exported.update(
            {
                "desktop_widgets": {
                    "widget": {
                        "custom": {
                            "type": "custom",
                            "settings": {"command": "sh /tmp/run.sh"},
                        }
                    }
                }
            }
        )
        self.instance.capture()
        captured = sync.parse(self.target.read_bytes())
        self.assertNotIn("desktop_widgets", captured)

    def test_capture_repeat_is_idempotent(self):
        self.instance.capture()
        before = self.target.stat()
        self.instance.capture()
        self.assertEqual(before.st_mtime_ns, self.target.stat().st_mtime_ns)
        self.assertEqual(before.st_ino, self.target.stat().st_ino)

    def test_check_reports_uncaptured_sections_without_writing(self):
        before = self.target.read_bytes()
        self.exported["storage"] = {"key_file": "/private/key"}
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertFalse(self.instance.check())

        self.assertIn("in: theme;", output.getvalue())
        self.assertNotIn("light", output.getvalue())
        self.assertNotIn("storage", output.getvalue())
        self.assertEqual(before, self.target.read_bytes())
        self.instance.capture()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(self.instance.check())

    def test_dry_runs_never_write_or_build(self):
        before = self.target.read_bytes()
        self.instance.capture(dry_run=True)
        self.instance.deploy(dry_run=True)
        self.assertEqual(before, self.target.read_bytes())
        self.assertFalse(self.control.exists())
        self.assertFalse(
            any(argv[:2] == ["/usr/bin/nix", "build"] for argv in self.commands)
        )

    def test_conflict_refuses_before_build(self):
        self.settings.write_text('[theme]\nmode="light"\n')
        with self.assertRaisesRegex(RuntimeError, "override conflicts"):
            self.instance.deploy()

        self.assertFalse(self.control.exists())

    def test_replace_preserves_unowned_settings_and_backup(self):
        original = '[theme]\nmode="light"\n[weather]\ncity="fixture"\n'
        self.settings.write_text(original)
        self.instance.deploy(replace=True)
        self.assertEqual(
            sync.parse(self.settings.read_bytes()), {"weather": {"city": "fixture"}}
        )
        backups = list(self.control.glob("settings-*.toml"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_text(), original)
        self.assertEqual(backups[0].stat().st_mode & 0o777, 0o600)
        self.assertFalse(self.instance.pending.exists())
        self.instance.deploy(replace=True)
        self.assertEqual(len(list(self.control.glob("settings-*.toml"))), 1)

    def test_running_shell_blocks_override_changes(self):
        self.settings.write_text('[theme]\nmode="light"\n')
        original = self.settings.read_bytes()
        self.running = True
        with self.assertRaisesRegex(RuntimeError, "Exit Noctalia"):
            self.instance.deploy(replace=True)

        self.assertEqual(original, self.settings.read_bytes())

    def test_build_failure_does_not_touch_overrides(self):
        self.settings.write_text('[theme]\nmode="light"\n')
        original = self.settings.read_bytes()
        self.fail_build = True
        with self.assertRaisesRegex(RuntimeError, "build failure"):
            self.instance.deploy(replace=True)

        self.assertEqual(original, self.settings.read_bytes())
        self.assertFalse(self.instance.pending.exists())

    def test_activation_failure_restores_override(self):
        self.settings.write_text('[theme]\nmode="light"\n')
        original = self.settings.read_bytes()
        self.fail_switch = True
        with self.assertRaisesRegex(RuntimeError, "activation failure"):
            self.instance.deploy(replace=True)

        self.assertEqual(original, self.settings.read_bytes())
        self.assertFalse(self.instance.pending.exists())

    def test_effective_mismatch_is_failure(self):
        self.mismatch = True
        with self.assertRaisesRegex(RuntimeError, "Effective preferences"):
            self.instance.deploy()

    def test_interrupt_recover_preserves_concurrent_edits(self):
        self.settings.write_text('[theme]\nmode="light"\n')
        original = self.settings.read_bytes()
        run = self.instance.show

        def interrupt(argv):
            if Path(argv[0]).name == "activate":
                raise KeyboardInterrupt()

            return run(argv)

        self.instance.show = interrupt
        with self.assertRaises(KeyboardInterrupt):
            self.instance.deploy(replace=True)

        self.assertTrue(self.instance.pending.exists())
        after = self.settings.read_bytes()
        self.settings.write_text('[theme]\nmode="changed"\n')
        with self.assertRaisesRegex(RuntimeError, "changed after interruption"):
            self.instance.deploy(recover=True)

        self.settings.write_bytes(after)
        self.instance.deploy(recover=True)
        self.assertEqual(original, self.settings.read_bytes())

    def test_symlinks_and_unmanaged_targets_are_rejected(self):
        (self.config / "config.toml").write_text("# unowned")
        with self.assertRaisesRegex(RuntimeError, "Home Manager link"):
            self.instance.deploy()

        self.target.unlink()
        self.target.symlink_to(self.config / "config.toml")
        with self.assertRaisesRegex(RuntimeError, "symlink"):
            self.instance.capture()

    def test_validation_warnings_leave_repository_unchanged(self):
        self.validation_warning = True
        original = self.target.read_bytes()
        with self.assertRaisesRegex(RuntimeError, "warnings"):
            self.instance.capture()

        self.assertEqual(original, self.target.read_bytes())

    def test_warning_reports_only_known_section_and_local_review_command(self):
        self.validation_output = (
            b'WARN  widget.private-label: unrecognized widget type "private-value"\n'
            b"WARN  private-section: private-value\n"
            b"Config is valid (2 warning(s))\n"
        )
        original = self.target.read_bytes()
        with self.assertRaises(RuntimeError) as error:
            self.instance.capture()

        message = str(error.exception)
        self.assertIn("sections: widget", message)
        self.assertIn("/usr/bin/noctalia config validate", message)
        self.assertNotIn("private-", message)
        self.assertEqual(original, self.target.read_bytes())

    def test_other_toml_ownership_is_not_overwritten(self):
        (self.config / "theme.toml").write_text('[theme]\nmode="light"\n')
        with self.assertRaisesRegex(RuntimeError, "Another TOML"):
            self.instance.deploy(replace=True)

    def test_deploy_accepts_the_file_of_the_session_lock(self):
        (self.config / "nix-config-session-lock.toml").write_bytes(
            sync.encode({"theme": {"templates": {"user": self.declared_templates()}}})
        )
        self.instance.deploy(replace=True)
        self.assertEqual(self.exported, {"theme": {"mode": "dark"}})

    def test_activation_uses_built_artifact_after_other_source_changes(self):
        self.mutate_after_build = True
        self.instance.deploy()
        self.assertEqual(self.exported, self.built)
        builds = [c for c in self.commands if c[:2] == ["/usr/bin/nix", "build"]]
        self.assertEqual(len(builds), 1)
        self.assertIn("test@host", builds[0][-1])
        self.assertFalse(any(c[:2] == ["/usr/bin/nix", "run"] for c in self.commands))
        self.assertFalse(Path(builds[0][builds[0].index("--out-link") + 1]).exists())

    def test_input_overrides_reach_the_home_build(self):
        self.instance.overrides = ["--override-input", "forma", "path:/src/forma"]
        self.instance.deploy()
        (build,) = [c for c in self.commands if c[:2] == ["/usr/bin/nix", "build"]]
        position = build.index("--override-input")
        self.assertEqual(build[position : position + 3], self.instance.overrides)

    def test_capture_redacts_unknown_section_names(self):
        self.exported["private-account-name"] = {}
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.instance.capture()

        self.assertNotIn("private-account-name", output.getvalue())
        self.assertIn("1 unsupported sections", output.getvalue())

    def test_activation_timeout_preserves_receipt_and_releases_lock(self):
        self.settings.write_text('[theme]\nmode="light"\n')
        original = self.settings.read_bytes()
        show = self.instance.show

        def timeout(argv):
            if Path(argv[0]).name == "activate":
                raise sync.CommandTimeout("fixture timeout")

            return show(argv)

        self.instance.show = timeout
        with self.assertRaises(sync.CommandTimeout):
            self.instance.deploy(replace=True)

        self.assertTrue(self.instance.pending.exists())
        self.instance.deploy(recover=True)
        self.assertEqual(self.settings.read_bytes(), original)

    def test_execute_timeout_kills_children_and_redacts(self):
        child = self.settings.with_name("child")
        script = 'sleep 60 & echo "$!" >"$0"; echo private; wait'
        with (
            mock.patch.dict(sync.COMMAND_TIMEOUTS, {"query": 2}),
            self.assertRaises(sync.CommandTimeout) as raised,
        ):
            sync.execute(["sh", "-c", script, str(child)])

        self.assertNotIn("private", str(raised.exception))
        # The kernel ends the child soon after the signal; it would sleep longer.
        deadline = time.monotonic() + 20
        while running(child.read_text().strip()):
            self.assertLess(time.monotonic(), deadline, "the child still runs")
            time.sleep(0.02)

    def test_receipt_never_contains_override_values(self):
        self.settings.write_text('[theme]\nmode="light"\n')
        run = self.instance.show

        def interrupt(argv):
            if Path(argv[0]).name == "activate":
                raise KeyboardInterrupt()

            return run(argv)

        self.instance.show = interrupt
        with self.assertRaises(KeyboardInterrupt):
            self.instance.deploy(replace=True)

        receipt = json.loads(self.instance.pending.read_text())
        self.assertNotIn("light", json.dumps(receipt))


class StoppedTests(unittest.TestCase):
    """The running check against real processes and the real pgrep."""

    def test_wrapped_noctalia_counts_as_running(self):
        # A Nix wrapper runs .noctalia-wrapped with argv[0] set to the
        # program path, so the process name is not "noctalia".
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            program = root / ".noctalia-wrapped"
            bash = shutil.which("bash")
            assert bash is not None
            program.symlink_to(bash)
            process = subprocess.Popen(
                [
                    "bash",
                    "-c",
                    f'exec -a {root}/bin/noctalia "$0" -c "sleep 30; :"',
                    str(program),
                ]
            )
            self.addCleanup(process.wait)
            self.addCleanup(process.kill)
            # Before its exec, the process still has the name of the shell.
            arguments = Path("/proc", str(process.pid), "cmdline")
            deadline = time.monotonic() + 20
            while not arguments.read_text().startswith(f"{root}/bin/noctalia"):
                self.assertLess(time.monotonic(), deadline)
                time.sleep(0.02)

            instance = sync.Sync(
                root, "test", "test@host", root, root, root, system_bin=PROCPS_BIN
            )
            with self.assertRaises(RuntimeError):
                instance.stopped()


# The fake `nix` of the NixOS deploy: `build` links the home and the
# deployment as `nix build --out-link` does for two installables. The
# deployment program applies the built home and records how it ran: its
# session id and its stdout.
FAKE_ARCH_NIX = r"""#!BASH
set -euo pipefail
printf '%s\n' "$@" >"$FAKE_ROOT/build-arguments"
echo build-out; echo build-err >&2
link=
while (($#)); do
  case $1 in
    --out-link) link=$2; shift 2 ;;
    *) shift ;;
  esac
done
mkdir -p "$link/home-files/.config/noctalia"
cp "$FAKE_ROOT/built.toml" "$link/home-files/.config/noctalia/config.toml"
cp "$FAKE_ROOT/activate" "$link/activate"
"""


class ArchTerminalTests(Fixture):
    """deploy on Arch: the home build and the activation run on the terminal
    with the deployment timeout."""

    def setUp(self):
        super().setUp()
        self.fake = self.root / "fake"
        bin_dir = self.fake / "bin"
        bin_dir.mkdir(parents=True)
        bash = shutil.which("bash")
        assert bash is not None
        write_executable(bin_dir / "nix", FAKE_ARCH_NIX.replace("BASH", bash, 1))
        self.bash = bash
        self.activate("printf 'activate-out %s\\n' \"$*\"; echo activate-err >&2")
        self.instance.system_bin = bin_dir
        self.instance.show = sync.shown
        (self.fake / "built.toml").write_bytes(self.target.read_bytes())
        self.exported = sync.parse(self.target.read_bytes())
        environment = mock.patch.dict("os.environ", {"FAKE_ROOT": str(self.fake)})
        environment.start()
        self.addCleanup(environment.stop)

    def activate(self, body):
        write_executable(self.fake / "activate", f"#!{self.bash}\n{body}\n")

    def terminal(self, call):
        """Run `call` with fds 1 and 2 on a file; return what reached them."""
        with tempfile.TemporaryFile() as capture:
            saved = [sync.os.dup(1), sync.os.dup(2)]
            sys.stdout.flush()
            sys.stderr.flush()
            sync.os.dup2(capture.fileno(), 1)
            sync.os.dup2(capture.fileno(), 2)
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    call()
            finally:
                sync.os.dup2(saved[0], 1)
                sync.os.dup2(saved[1], 2)
                for fd in saved:
                    sync.os.close(fd)

            capture.seek(0)

            return capture.read().decode()

    def test_verbose_reaches_the_build_and_the_activation_output(self):
        self.instance.verbose = True
        output = self.terminal(self.instance.deploy)
        arguments = (self.fake / "build-arguments").read_text().split()
        self.assertIn("--verbose", arguments)
        self.assertIn("--print-build-logs", arguments)
        for line in ("build-out", "build-err", "activate-err"):
            self.assertIn(line, output)

        self.assertIn("activate-out --driver-version 0 --verbose", output)

    def test_activation_timeout_kills_its_process_group(self):
        self.settings.write_text('[theme]\nmode="light"\n')
        original = self.settings.read_bytes()
        self.activate(f"sleep 30 & echo $! >{self.fake / 'child'}; wait")
        with (
            mock.patch.dict(sync.COMMAND_TIMEOUTS, {"deployment": 1}),
            self.assertRaisesRegex(sync.CommandTimeout, "timed out"),
        ):
            self.terminal(lambda: self.instance.deploy(replace=True))

        child = int((self.fake / "child").read_text())
        deadline = time.monotonic() + 5
        while running(child):
            self.assertLess(time.monotonic(), deadline, f"child {child} survived")
            time.sleep(0.05)

        self.assertTrue(self.instance.pending.exists())
        self.instance.deploy(recover=True)
        self.assertEqual(self.settings.read_bytes(), original)


FAKE_NIX = r"""#!BASH
set -euo pipefail
[[ $1 == build ]] || exit 9
read -ra stat </proc/$$/stat
printf '%s %s\n' "${stat[5]}" "$(readlink /proc/$$/fd/1)" >"$FAKE_ROOT/built"
printf '%s\n' "$@" >"$FAKE_ROOT/build-arguments"
shift
link= installables=()
while (($#)); do
  case $1 in
    --out-link) link=$2; shift 2 ;;
    --override-input) shift 3 ;;
    --*) shift ;;
    *) installables+=("$1"); shift ;;
  esac
done
printf '%s\n' "${installables[@]}" >"$FAKE_ROOT/installables"
[[ ! -e $FAKE_ROOT/fail-build ]] || exit 1
home=$link deployment=$link-1
mkdir -p "$home/home-files/.config/noctalia" "$deployment/bin"
cp "$FAKE_ROOT/built.toml" "$home/home-files/.config/noctalia/config.toml"
printf fixture >"$home/activate"
if [[ -e $FAKE_ROOT/foreign-home ]]; then
  printf '/nix/store/other-home\n' >"$deployment/closure"
else
  printf '%s\n' "$(readlink -f "$home")" >"$deployment/closure"
fi
program=$deployment/bin/fixture-workstation
{
  printf '#!%s\n' "$BASH"
  printf 'read -ra stat </proc/$$/stat\n'
  printf 'printf "%%s %%s %%s\\n" "${stat[5]}" "$(readlink /proc/$$/fd/1)" "${1:--}" >%q\n' "$FAKE_ROOT/switched"
  printf '[[ ! -e %q ]] || exit 1\n' "$FAKE_ROOT/fail-switch"
  printf 'cp %q %q\n' "$home/home-files/.config/noctalia/config.toml" "$FAKE_ROOT/effective.toml"
  printf '[[ ! -e %q ]] || printf "[theme]\\nmode = \\"light\\"\\n" >%q\n' "$FAKE_ROOT/wrong-effective" "$FAKE_ROOT/effective.toml"
} >"$program"
chmod +x "$program"
"""


class NixosDeployTests(Fixture):
    """deploy on NixOS: one build of the home and the system, then a switch of
    the built system on the operator's terminal."""

    def setUp(self):
        super().setUp()
        self.fake = self.root / "fake"
        bin_dir = self.fake / "bin"
        bin_dir.mkdir(parents=True)
        bash = shutil.which("bash")
        assert bash is not None
        write_executable(bin_dir / "nix", FAKE_NIX.replace("BASH", bash, 1))
        self.instance = sync.Sync(
            self.repo,
            "test",
            "test@host",
            self.config,
            self.state,
            self.control,
            self.run_fake,
            system_bin=bin_dir,
            platform="nixos",
        )
        self.instance.stopped = self.stopped
        # Every command that runs on the terminal, in order.
        self.attached = []

        def attach(argv):
            self.attached.append(argv)
            return sync.attached(argv)

        self.instance.attach = attach
        environment = mock.patch.dict("os.environ", {"FAKE_ROOT": str(self.fake)})
        environment.start()
        self.addCleanup(environment.stop)
        (self.fake / "built.toml").write_bytes(
            sync.encode(
                sync.merge(
                    sync.parse(self.defaults.read_bytes()),
                    sync.parse(self.target.read_bytes()),
                )
            )
        )

    def run_fake(self, argv, env=None, cwd=None):
        effective = self.fake / "effective.toml"
        if argv[1:3] == ["config", "export"] and effective.exists():
            self.exported = sync.merge(
                sync.parse(effective.read_bytes()),
                sync.parse(sync.read(self.settings)),
            )

        return super().run_fake(argv, env, cwd)

    def switched(self):
        marker = self.fake / "switched"
        return marker.read_text().split() if marker.exists() else None

    def test_switch_runs_the_built_system_on_the_terminal(self):
        self.instance.overrides = ["--override-input", "forma", "path:/src/forma"]
        self.instance.deploy()
        self.assertEqual(
            (self.fake / "installables").read_text().split(),
            [
                f'{self.repo}#homeConfigurations."test@host".activationPackage',
                f"{self.repo}#deployment",
            ],
        )
        terminal = [sync.os.getsid(0), sync.os.readlink("/proc/self/fd/1")]
        session, stdout = (self.fake / "built").read_text().split()
        self.assertEqual([int(session), stdout], terminal)
        switched = self.switched()
        assert switched is not None
        self.assertEqual([int(switched[0]), switched[1]], terminal)
        # One evaluation, then the built program; no home-only activation.
        build, switch = self.attached
        self.assertEqual(build[1], "build")
        self.assertEqual(
            Path(switch[0]).parent.parent, self.instance.system(Path(build[3]))
        )
        self.assertFalse(any(Path(c[0]).name == "activate" for c in self.commands))
        self.assertFalse(any(c[1:2] in (["run"], ["build"]) for c in self.commands))
        self.assertEqual(
            self.exported, sync.parse((self.fake / "built.toml").read_bytes())
        )

    def test_verbose_reaches_the_build_and_the_switch(self):
        self.instance.verbose = True
        self.instance.deploy()
        arguments = (self.fake / "build-arguments").read_text().split()
        self.assertIn("--verbose", arguments)
        self.assertIn("--print-build-logs", arguments)
        switched = self.switched()
        assert switched is not None
        self.assertEqual(switched[2], "--verbose")

    def test_switch_report_names_the_switched_deployment(self):
        report = self.root / "report"
        self.instance.switch_report = report
        (self.fake / "wrong-effective").touch()
        # The report follows the switch, not the verification after it.
        with self.assertRaisesRegex(RuntimeError, "Effective preferences"):
            self.instance.deploy()

        build = self.attached[0]
        self.assertEqual(
            report.read_text(),
            str(self.instance.system(Path(build[3])).resolve()),
        )

    def test_switch_report_stays_empty_without_a_switch(self):
        report = self.root / "report"
        self.instance.switch_report = report
        for case in ("dry-run", "fail-build", "fail-switch"):
            with self.subTest(case):
                if case == "dry-run":
                    with contextlib.redirect_stdout(io.StringIO()):
                        self.instance.deploy(dry_run=True)
                else:
                    (self.fake / case).touch()
                    with self.assertRaises(RuntimeError):
                        self.instance.deploy()

                    (self.fake / case).unlink()

                self.assertFalse(report.exists())

    def test_foreign_home_in_the_system_stops_before_overrides(self):
        self.settings.write_text('[theme]\nmode="light"\n')
        original = self.settings.read_bytes()
        (self.fake / "foreign-home").touch()
        with self.assertRaisesRegex(RuntimeError, "does not hold the built home"):
            self.instance.deploy(replace=True)

        self.assertEqual(original, self.settings.read_bytes())
        self.assertIsNone(self.switched())

    def test_failed_switch_restores_overrides(self):
        self.settings.write_text('[theme]\nmode="light"\n')
        original = self.settings.read_bytes()
        (self.fake / "fail-switch").touch()
        with self.assertRaisesRegex(RuntimeError, "System switch failed"):
            self.instance.deploy(replace=True)

        self.assertEqual(original, self.settings.read_bytes())
        self.assertFalse(self.instance.pending.exists())

    def test_failed_build_leaves_overrides(self):
        self.settings.write_text('[theme]\nmode="light"\n')
        original = self.settings.read_bytes()
        (self.fake / "fail-build").touch()
        with self.assertRaisesRegex(RuntimeError, "System build failed"):
            self.instance.deploy(replace=True)

        self.assertEqual(original, self.settings.read_bytes())
        self.assertIsNone(self.switched())

    def test_dry_run_names_the_system_switch(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.instance.deploy(dry_run=True)

        self.assertIn("forma plan", output.getvalue())
        self.assertFalse((self.fake / "installables").exists())


if __name__ == "__main__":
    unittest.main()
