# pyright: standard
"""Exercise the actual orchestration without host access or privilege."""

import fcntl
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

SOURCE = Path(sys.argv.pop()).resolve()
FAKE = Path(__file__).with_name("native.py")
CORE = ["python", "/fixture/core-adapter", "/fixture/core-manifest"]
SYSTEM = ["python", "/fixture/system-adapter", "/fixture/system-manifest"]


def core_kinds() -> tuple[str, ...]:
    """The record kinds of the core adapter in CORE_SOURCE."""
    path = Path(os.environ["CORE_SOURCE"]) / "receipts.py"
    spec = importlib.util.spec_from_file_location("core_receipts", path)
    assert spec is not None and spec.loader is not None
    receipts = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(receipts)
    return receipts.KINDS


class ArchSwitchTests(unittest.TestCase):
    state: dict[str, Any]

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        for name in ("usr/lib/modules/" + os.uname().release, "run/user/1000", "bin"):
            (self.root / name).mkdir(parents=True)
        (self.root / "etc").mkdir()
        (self.root / "etc/arch-release").touch()
        self.state = {"groups": ["wheel"]}
        self.save()
        for command in [
            "id",
            "sudo",
            "pacman",
            "pacman-conf",
            "yay",
            "systemctl",
            "curl",
            "bsdtar",
            "makepkg",
            "noctalia",
        ]:
            executable = self.root / "bin" / command
            executable.write_text(
                f"#!{sys.executable}\n" + FAKE.read_text().split("\n", 1)[1]
            )
            executable.chmod(0o755)
        self.config = {
            "fsRoot": str(self.root),
            "nativeBin": str(self.root / "bin"),
            "adapterPython": "/fixture/python",
            "adapters": {
                name: {
                    "adapter": f"/fixture/{slug}-adapter",
                    "manifest": f"/fixture/{slug}-manifest",
                }
                for name, slug in (
                    ("core", "core"),
                    ("system", "system"),
                    ("ai", "ai"),
                    ("extension", "extension"),
                )
            },
            "lizardbyteConf": "/fixture/lizardbyte.conf",
            "curl": str(self.root / "bin/curl"),
            "tar": str(self.root / "bin/bsdtar"),
            "expectedUser": "tester",
            "pacman": ["base"],
            "lizardbyte": ["sunshine"],
            "aur": ["extra"],
            "hold": [],
            "patched": [],
            "extensions": [
                {
                    "name": "extension",
                    "label": "fixture-service",
                    "requires": ["ai"],
                    "notReady": "fixture service is not prepared",
                    "purge": False,
                }
            ],
            "userServices": ["openrazer-daemon.service"],
            "snapshot": None,
        }
        self.write_config()

    def write_config(self):
        (self.root / "config.json").write_text(json.dumps(self.config))

    def command(self, *args):
        return [
            sys.executable,
            str(SOURCE),
            "--config",
            str(self.root / "config.json"),
            *args,
        ]

    def save(self):
        (self.root / "state.json").write_text(json.dumps(self.state))

    def invoke(self, *args, code=0):
        result = subprocess.run(
            self.command(*args),
            text=True,
            capture_output=True,
            env={**os.environ, "ARCH_TEST_ROOT": str(self.root)},
        )
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        self.state = json.loads((self.root / "state.json").read_text())
        return result

    def commands(self):
        path = self.root / "commands.jsonl"
        return (
            [json.loads(line) for line in path.read_text().splitlines()]
            if path.exists()
            else []
        )

    def index(self, predicate):
        return next(i for i, call in enumerate(self.commands()) if predicate(call))

    def adapter_phases(self, prefix):
        return [call[3] for call in self.commands() if call[:3] == prefix]

    def test_progress_marks_success_and_core_failure(self):
        result = self.invoke()
        self.assertRegex(
            result.stderr, r"\[done\] \[\d+/\d+\] Finish runtime convergence"
        )
        self.state["fail"] = ["python", "/fixture/core-adapter"]
        self.save()
        result = self.invoke(code=1)
        self.assertRegex(
            result.stderr, r"\[failed\] \[\d+/\d+\] Preflight core and optional modules"
        )
        self.assertNotRegex(
            result.stderr, r"\[done\] \[\d+/\d+\] Preflight core and optional modules"
        )

    def test_routine_runs_every_core_phase_in_order(self):
        self.invoke()
        self.assertEqual(
            self.adapter_phases(CORE),
            ["preflight", "repositories", "converge", "finish"],
        )
        self.assertLess(
            self.index(lambda call: call == [*SYSTEM, "converge"]),
            self.index(lambda call: call == [*CORE, "converge"]),
        )
        self.assertFalse(any(call[0] in ("yay", "curl") for call in self.commands()))

    def test_preflight_failure_precedes_packages_and_writes(self):
        for adapter in ("/fixture/core-adapter", "/fixture/system-adapter"):
            with self.subTest(adapter=adapter):
                (self.root / "commands.jsonl").unlink(missing_ok=True)
                self.state["fail"] = ["python", adapter]
                self.save()
                self.invoke("--update", code=1)
                self.assertEqual(self.adapter_phases(CORE)[1:], [])
                self.assertFalse(
                    any(
                        call[0] == "pacman" and "--sync" in call
                        for call in self.commands()
                    )
                )

    def test_update_orders_packages_between_preflight_and_convergence(self):
        self.invoke("--update")
        upgrade = self.index(
            lambda call: call[0] == "pacman" and "--sysupgrade" in call
        )
        aur = self.index(lambda call: call[:3] == ["yay", "--sync", "--needed"])
        self.assertLess(
            self.index(lambda call: call == [*SYSTEM, "preflight"]), upgrade
        )
        self.assertLess(
            self.index(lambda call: call == [*CORE, "repositories"]), upgrade
        )
        self.assertLess(upgrade, aur)
        self.assertLess(aur, self.index(lambda call: call == [*SYSTEM, "converge"]))
        # Packages are recorded before the transaction and withdrawn after it.
        transaction = self.index(
            lambda call: (
                call[0] == "pacman" and "--sysupgrade" in call and "--noconfirm" in call
            )
        )
        self.assertLess(
            self.index(lambda call: call == [*CORE, "packages"]), transaction
        )
        self.assertLess(
            aur, self.index(lambda call: call == [*CORE, "withdrawpackages"])
        )

    def test_locked_date_refreshes_fully_and_allows_downgrades(self):
        for snapshot, flags in ((None, 1), ("2026-12-01", 2)):
            with self.subTest(snapshot=snapshot):
                self.config["snapshot"] = snapshot
                self.write_config()
                (self.root / "commands.jsonl").unlink(missing_ok=True)
                self.invoke("--update")
                refresh = next(
                    c
                    for c in self.commands()
                    if c[:2] == ["pacman", "--sync"] and "--refresh" in c
                )
                upgrade = next(
                    c
                    for c in self.commands()
                    if c[0] == "pacman" and "--noconfirm" in c and "--sysupgrade" in c
                )
                self.assertEqual(refresh.count("--refresh"), flags)
                self.assertEqual(upgrade.count("--sysupgrade"), flags)

    def test_update_keeps_held_packages_but_installs_missing_ones(self):
        self.config["pacman"] = ["base", "kitty"]
        self.config["hold"] = ["kitty", "extra"]
        self.write_config()
        self.invoke("--update")
        upgrades = [
            call
            for call in self.commands()
            if call[0] == "pacman" and "--sysupgrade" in call
        ]
        self.assertEqual(len(upgrades), 2)  # resolution, then the upgrade
        for call in upgrades:
            self.assertEqual(call[call.index("--ignore") + 1], "kitty,extra")
            self.assertNotIn("kitty", call[call.index("--") :])
            self.assertIn("base", call[call.index("--") :])
        self.assertFalse(
            any(call[:3] == ["yay", "--sync", "--needed"] for call in self.commands())
        )

        (self.root / "commands.jsonl").unlink()
        self.state["missing"] = ["kitty", "extra"]
        self.save()
        self.invoke("--update")
        upgrade = self.commands()[
            self.index(
                lambda call: (
                    call[0] == "pacman"
                    and "--sysupgrade" in call
                    and "--print" not in call
                )
            )
        ]
        self.assertIn("kitty", upgrade[upgrade.index("--") :])
        yay = next(
            call for call in self.commands() if call[0] == "yay" and "--needed" in call
        )
        configuration = yay.index("--makepkgconf")
        del yay[configuration : configuration + 2]
        self.assertEqual(
            yay,
            [
                "yay",
                "--sync",
                "--needed",
                "--noconfirm",
                "--ignore",
                "kitty,extra",
                "--",
                "extra",
            ],
        )

    def declare_patched(self):
        """Declare the patched noctalia over an installed repository build."""
        pkgbuild = self.root / "pkgbuild"
        pkgbuild.mkdir()
        (pkgbuild / "PKGBUILD").write_text(
            "pkgname=noctalia\npkgver=5.6.0\npkgrel=2.1\n"
        )
        (pkgbuild / "makepkg.conf").write_text("PKGEXT='.pkg.tar.zst'\n")
        for entry in pkgbuild.iterdir():
            entry.chmod(0o444)
        self.config["pacman"] = ["base", "noctalia"]
        self.config["patched"] = [
            {
                "name": "noctalia",
                "version": "5.6.0-2.1",
                "marker": "source-1",
                "pkgbuild": str(pkgbuild),
            }
        ]
        self.write_config()
        self.state.update({"noctalia": "noctalia 5.6.0-2", "build_marker": "source-1"})
        self.save()
        home = mock.patch.dict(os.environ, {"HOME": str(self.root / "home")})
        home.start()
        self.addCleanup(home.stop)

    def test_patched_package_builds_after_the_repository_transaction(self):
        self.declare_patched()
        self.invoke("--update")
        calls = self.commands()
        for call in calls:
            if call[0] == "pacman" and "--sysupgrade" in call:
                self.assertIn("noctalia", call[call.index("--ignore") + 1].split(","))
                self.assertNotIn("noctalia", call[call.index("--") :])
        build = self.index(lambda call: call[0] == "makepkg")
        work = Path(self.state["makepkg_cwd"])
        self.assertEqual(work.parent, self.root / "home/.cache/nacre")
        self.assertEqual(
            calls[build],
            [
                "makepkg",
                "--config",
                str(work / "makepkg.conf"),
                "--check",
                "--cleanbuild",
                "--noconfirm",
            ],
        )
        build_env = self.state["makepkg_env"]
        self.assertEqual(build_env["PKGEXT"], ".pkg.tar.zst")
        # No variable of the caller, such as a Nix profile's PATH, reaches the build.
        self.assertEqual(build_env["PATH"], "/usr/local/sbin:/usr/local/bin:/usr/bin")
        self.assertNotIn("ARCH_TEST_ROOT", build_env)
        install = self.index(lambda call: call[:2] == ["pacman", "--upgrade"])
        self.assertEqual(
            calls[install][-1], str(work / "out/noctalia-5.6.0-2.1-x86_64.pkg.tar.zst")
        )
        self.assertLess(
            self.index(lambda call: call == [*CORE, "patchedwithdraw"]), build
        )
        self.assertLess(
            build, self.index(lambda call: call == [*CORE, "patchedrecord"])
        )
        self.assertLess(
            self.index(lambda call: call == [*CORE, "patchedrecord"]), install
        )
        self.assertLess(
            install,
            self.index(
                lambda call: (
                    call == ["systemctl", "--user", "try-restart", "noctalia.service"]
                )
            ),
        )
        self.assertLess(
            install, self.index(lambda call: call == [*CORE, "withdrawpackages"])
        )
        self.assertFalse(work.exists())
        self.assertEqual(self.state["noctalia"], "noctalia 5.6.0-2.1")

        # A current build with its source marker is left alone.
        (self.root / "commands.jsonl").unlink()
        self.invoke("--update")
        self.assertFalse(any(call[0] == "makepkg" for call in self.commands()))

        # A changed source rebuilds under the same version.
        self.config["patched"][0]["marker"] = "source-2"
        self.write_config()
        self.state["build_marker"] = "source-2"
        self.save()
        self.invoke("--update")
        self.assertTrue(any(call[0] == "makepkg" for call in self.commands()))

    def test_routine_switch_and_plan_report_a_pending_patched_build(self):
        self.declare_patched()
        # A first install lists the package once, as its patched build.
        self.state["missing"] = ["noctalia"]
        del self.state["noctalia"]
        self.save()
        result = self.invoke(code=3)
        self.assertIn("noctalia (patched build)", result.stderr)
        self.assertNotIn("  noctalia\n", result.stderr)
        self.assertFalse(any(call[0] == "makepkg" for call in self.commands()))
        result = self.invoke("--plan")
        self.assertIn("package noctalia (patched build)", result.stdout)

    def test_installed_patched_build_that_does_not_start_is_pending(self):
        self.declare_patched()
        self.state.update(
            {"missing": [], "noctalia": "noctalia 5.6.0-2.1", "noctalia_broken": True}
        )
        marker = self.root / "usr/share/noctalia/nacre-source"
        marker.parent.mkdir(parents=True)
        marker.write_text("source-1\n")
        self.save()
        result = self.invoke(code=3)
        self.assertIn("noctalia (patched build)", result.stderr)
        # The same build passes once it starts.
        self.state["noctalia_broken"] = False
        self.save()
        self.invoke()

    def test_failed_patched_build_installs_nothing(self):
        self.declare_patched()
        self.state["build_failure"] = True
        self.save()
        result = self.invoke("--update", code=1)
        self.assertIn("patched noctalia package did not build", result.stderr)
        self.assertFalse(
            any(call[:2] == ["pacman", "--upgrade"] for call in self.commands())
        )
        self.assertNotIn([*CORE, "patchedrecord"], self.commands())
        self.assertEqual(list((self.root / "home/.cache/nacre").iterdir()), [])

    def test_patched_build_that_does_not_start_gives_the_repository_build_back(self):
        self.declare_patched()
        self.state["noctalia_broken"] = True
        self.save()
        result = self.invoke("--update", code=1)
        self.assertIn("does not start", result.stderr)
        install = self.index(lambda call: call[:2] == ["pacman", "--upgrade"])
        restore = self.index(
            lambda call: call == ["pacman", "--sync", "--noconfirm", "noctalia"]
        )
        self.assertLess(install, restore)
        self.assertEqual(self.state["noctalia"], "noctalia 5.6.0-2")
        self.assertLess(
            restore, self.index(lambda call: call == [*CORE, "patcheddrop"])
        )
        self.assertNotIn([*CORE, "withdrawpackages"], self.commands())

    def transactions(self, download):
        return [
            call
            for call in self.commands()
            if call[0] == "pacman"
            and "--sysupgrade" in call
            and "--print" not in call
            and ("--downloadonly" in call) == download
        ]

    def test_locked_update_downloads_again_from_the_archive_when_a_mirror_fails(self):
        self.config["snapshot"] = "2026-12-01"
        self.write_config()
        self.invoke("--update")
        self.assertEqual(len(self.transactions(download=True)), 1)
        self.assertLess(
            self.index(lambda call: "--downloadonly" in call),
            self.index(
                lambda call: (
                    call[0] == "pacman"
                    and "--sysupgrade" in call
                    and "--noconfirm" in call
                    and "--downloadonly" not in call
                )
            ),
        )

        (self.root / "commands.jsonl").unlink()
        self.state["download_failure"] = True
        self.save()
        result = self.invoke("--update")
        retry = self.transactions(download=True)
        self.assertEqual(len(retry), 2)
        self.assertNotIn("--config", retry[0])
        self.assertIn("--config", retry[1])
        self.assertNotIn("CacheServer", self.state["retry_config"])
        self.assertIn("Server = https://archive.example", self.state["retry_config"])
        self.assertIn("from the archive", result.stdout + result.stderr)
        self.assertEqual(len(self.transactions(download=False)), 1)

        (self.root / "commands.jsonl").unlink()
        self.state["download_failure"] = "always"
        self.save()
        self.invoke("--update", code=1)
        self.assertEqual(len(self.transactions(download=True)), 2)
        self.assertEqual(self.transactions(download=False), [])

    def test_locked_update_installs_aur_dependencies_from_the_archive(self):
        self.state["missing"] = ["extra"]
        self.save()
        self.invoke("--update")
        yay = next(call for call in self.commands() if call[0] == "yay")
        self.assertNotIn("--config", yay)

        self.config["snapshot"] = "2026-12-01"
        self.write_config()
        self.state["missing"] = ["extra"]
        self.save()
        self.invoke("--update")
        self.assertNotIn("CacheServer", self.state["yay_config"])
        self.assertIn("Server = https://archive.example", self.state["yay_config"])

    def test_update_builds_aur_packages_without_debug_packages(self):
        etc = self.root / "etc"
        (etc / "makepkg.conf.d").mkdir(parents=True, exist_ok=True)
        (etc / "makepkg.conf").write_text("OPTIONS=(strip debug)\n")
        (etc / "makepkg.conf.d/local.conf").write_text("OPTIONS+=(lto)\n")
        self.state["missing"] = ["extra"]
        self.save()
        self.invoke("--update")
        config = self.root / "makepkg-config"
        config.write_text(self.state["makepkg_config"])
        options = subprocess.run(
            ["bash", "-c", 'source "$1"; printf "%s\\n" "${OPTIONS[@]}"', "-", config],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.split()
        # The system options stay; the last word on debug turns it off.
        self.assertEqual(options[:3], ["strip", "debug", "lto"])
        self.assertEqual([o for o in options if o.endswith("debug")][-1], "!debug")

    def test_failed_transaction_and_unlocked_update_are_not_retried(self):
        self.invoke("--update")
        self.assertEqual(self.transactions(download=True), [])
        (self.root / "commands.jsonl").unlink()
        self.config["snapshot"] = "2026-12-01"
        self.write_config()
        self.state["upgrade_failure"] = True
        self.save()
        self.invoke("--update", code=1)
        self.assertEqual(len(self.transactions(download=False)), 1)

    def test_lizardbyte_package_resolves_only_by_its_exact_name(self):
        self.state["lizardbyte_names"] = ["sunshine-bin"]
        self.save()
        result = self.invoke("--update", code=1)
        self.assertIn("LizardByte package did not resolve: sunshine", result.stderr)

    def test_resolution_simulates_the_upgrade_and_reports_conflicts(self):
        self.invoke("--update")
        calls = self.commands()
        resolve = self.index(lambda call: call[0] == "pacman" and "--print" in call)
        self.assertIn("--sysupgrade", calls[resolve])
        refresh = self.index(lambda call: call[-2:] == ["--sync", "--refresh"])
        self.assertLess(refresh, resolve)
        (self.root / "commands.jsonl").unlink()
        self.state["resolve_conflict"] = True
        self.save()
        result = self.invoke("--update", code=1)
        self.assertIn("breaks dependency required by lib32-glibc", result.stderr)
        self.assertFalse(
            any(
                call[0] in ("pacman", "yay")
                and "--needed" in call
                and "--print" not in call
                for call in self.commands()
            )
        )

    def test_failed_upgrade_stops_before_aur_and_policy(self):
        for key, code in (("upgrade_failure", 1), ("kernel_upgrade", 75)):
            with self.subTest(key=key):
                (self.root / "commands.jsonl").unlink(missing_ok=True)
                self.state[key] = True
                self.save()
                self.invoke("--update", code=code)
                self.assertFalse(
                    any(
                        call[:3] == ["yay", "--sync", "--needed"]
                        for call in self.commands()
                    )
                )
                self.assertNotIn("converge", self.adapter_phases(CORE))
                self.state.pop(key)

    def test_missing_package_stops_before_adapters(self):
        self.state["missing"] = ["base"]
        self.save()
        self.invoke(code=3)
        self.assertTrue(all(call[0] in ("id", "pacman") for call in self.commands()))

    def test_multilib_package_requires_repository_before_update(self):
        self.state["no_multilib"] = True
        self.save()
        self.config["pacman"] = ["base", "lib32-fixture"]
        self.write_config()
        result = self.invoke("--update", code=1)
        self.assertIn("[multilib]", result.stderr)
        self.assertFalse(
            any(call[0] == "pacman" and "--sync" in call for call in self.commands())
        )

    def test_cli_rejects_invalid_modes_before_any_command(self):
        for args in (
            ("--check",),
            ("--update", "--uninstall"),
            ("--plan", "--update"),
            ("--unknown",),
        ):
            with self.subTest(args=args):
                self.invoke(*args, code=2)
        self.assertEqual(self.commands(), [])

    def test_wrong_user_or_missing_admin_group_stops_after_identity(self):
        for key, value in (("user", "other"), ("groups", [])):
            with self.subTest(key=key):
                self.state[key] = value
                self.save()
                self.invoke(code=1)
                self.assertTrue(all(call[0] == "id" for call in self.commands()))
                self.state = {"groups": ["wheel"]}
                self.save()

    def test_lock_prevents_concurrent_deployment(self):
        with (self.root / "run/user/1000/nacre-arch.lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.invoke(code=75)
        self.assertEqual(self.adapter_phases(CORE), [])

    def test_forget_sends_the_record_to_core_under_the_lock(self):
        manifest = self.root / "core-manifest.json"
        manifest.write_text(json.dumps({"user": "tester"}))
        self.config["adapters"]["core"]["manifest"] = str(manifest)
        self.write_config()
        self.invoke("--forget", "file:hosts")
        self.assertEqual(
            self.state["forget_request"], {"user": "tester", "forget": "file:hosts"}
        )
        self.assertEqual(
            [call[3] for call in self.commands() if call[0] == "python"], ["forget"]
        )
        self.assertEqual(self.state["forget_adapter"], "/fixture/core-adapter")
        # switch.py keeps its own copy of the kinds; each core kind must reach core.
        for kind in core_kinds():
            with self.subTest(kind=kind):
                self.invoke("--forget", f"{kind}:fixture")
                self.assertEqual(self.state["forget_adapter"], "/fixture/core-adapter")
        ai = self.root / "ai-manifest.json"
        ai.write_text(json.dumps({"llama": False}))
        self.config["adapters"]["ai"]["manifest"] = str(ai)
        self.write_config()
        self.invoke("--forget", "ai:serve")
        self.assertEqual(self.state["forget_adapter"], "/fixture/ai-adapter")
        system = self.root / "system-manifest.json"
        system.write_text(json.dumps({"files": {}}))
        self.config["adapters"]["system"]["manifest"] = str(system)
        self.write_config()
        self.invoke("--forget", "dropin:journald")
        self.assertEqual(self.state["forget_adapter"], "/fixture/system-adapter")
        self.assertEqual(
            self.state["forget_request"], {"files": {}, "forget": "dropin:journald"}
        )
        self.state["forget_unknown"] = True
        self.save()
        self.invoke("--forget", "file:missing", code=1)
        with (self.root / "run/user/1000/nacre-arch.lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.invoke("--forget", "file:hosts", code=75)
        for args in (["--forget"], ["--forget", "file:hosts", "--uninstall"]):
            with self.subTest(args):
                self.invoke(*args, code=2)

    def test_uninstall_stops_on_a_failed_check_before_any_hook_or_withdrawal(self):
        self.config["extensions"][0]["purge"] = True
        self.write_config()
        for adapter in ("/fixture/core-adapter", "/fixture/system-adapter"):
            with self.subTest(adapter):
                (self.root / "commands.jsonl").unlink(missing_ok=True)
                self.state["fail_phase"] = [adapter, "purgecheck"]
                self.save()
                self.invoke("--uninstall", code=1)
                phases = [call[3] for call in self.commands() if call[0] == "python"]
                self.assertNotIn("purge", phases)
                self.assertNotIn("extensions", phases)

    def test_uninstall_withdraws_ai_then_system_then_core(self):
        self.invoke("--uninstall")
        self.assertEqual(
            [call for call in self.commands() if call[0] == "python"],
            [
                [*CORE, "purgecheck"],
                [*SYSTEM, "purgecheck"],
                [*CORE, "extensions"],
                ["python", "/fixture/ai-adapter", "/fixture/ai-manifest", "purge"],
                [*SYSTEM, "purge"],
                [*CORE, "purge"],
            ],
        )
        self.assertFalse(any(call[0] in ("pacman", "yay") for call in self.commands()))

    def test_plan_reads_without_changing_anything(self):
        self.state["missing"] = ["extra"]
        self.save()
        result = self.invoke("--plan")
        self.assertIn(
            "+ package extra (missing; installed by nacre upgrade system)",
            result.stdout,
        )
        self.assertIn(
            "! nacre switch stops until nacre upgrade system installs 1 missing package",
            result.stdout,
        )
        self.assertIn("~ enable user service openrazer-daemon.service", result.stdout)
        self.assertEqual(self.adapter_phases(CORE), ["plan"])
        self.assertEqual(self.adapter_phases(SYSTEM), ["plan"])
        self.assertFalse(any(call[0] in ("yay", "curl") for call in self.commands()))
        self.assertFalse(
            any(call[0] == "pacman" and "--sync" in call for call in self.commands())
        )
        self.assertNotIn("user_services", self.state)

    def test_plan_fails_on_a_core_conflict(self):
        self.state["fail"] = ["python", "/fixture/core-adapter"]
        self.save()
        self.invoke("--plan", code=1)

    def test_each_converged_extension_prints_one_line(self):
        result = self.invoke()
        self.assertEqual(result.stdout.count("fixture-service converged."), 1)
        self.state["extension_not_ready"] = True
        self.save()
        result = self.invoke()
        self.assertNotIn("fixture-service converged.", result.stdout)

    def test_user_services_are_enabled_once(self):
        self.invoke()
        self.assertEqual(self.state["user_services"], ["openrazer-daemon.service"])
        result = self.invoke()
        self.assertIn(
            "User services converged: 0 files updated, 0 runtime actions", result.stdout
        )
        self.assertEqual(self.state["user_services"], ["openrazer-daemon.service"])


if __name__ == "__main__":
    unittest.main()
