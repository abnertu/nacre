# pyright: standard
"""Exercise the actual orchestration without host access or privilege."""

import fcntl
import hashlib
import importlib.util
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

SOURCE = Path(sys.argv.pop()).resolve()
# The download program, which renders the makepkg agent lines.
DOWNLOAD = Path(os.environ["MAKEPKG_DOWNLOAD"]).resolve()
FAKE = Path(__file__).with_name("native.py")
# The source that the fake download host serves, and the bytes that one
# slow connection delivers before its speed limit aborts it.
HOST_SOURCE = bytes(range(256)) * 40
HOST_CHUNK = 1024
# A fake download program under <root>/usr/bin. It records each call in
# <root>/requests.jsonl and acts as the host that <root>/host.json describes.
FAKE_HOST = """
import json, os, signal, sys, time
from pathlib import Path

root = Path(sys.argv[0]).parents[2]
host = json.loads((root / "host.json").read_text())
if host.get("action") == "wait":
    # The test interrupts once the request is recorded: die by the signal.
    signal.signal(signal.SIGINT, signal.SIG_DFL)
args = sys.argv[1:]
log = root / "requests.jsonl"
number = len(log.read_text().splitlines()) if log.exists() else 0
resume = any(a == "-C" and b == "-" for a, b in zip(args, args[1:]))
out = Path(args[args.index("-o") + 1]) if "-o" in args else None
offset = out.stat().st_size if resume and out and out.exists() else 0
limited = "--speed-limit" in args
with log.open("a") as record:
    record.write(json.dumps({"program": Path(sys.argv[0]).name, "args": args,
                             "offset": offset, "limited": limited}) + "\\n")
if host.get("action") == "kill":
    os.kill(os.getpid(), signal.SIGTERM)
if host.get("action") == "wait":
    time.sleep(60)
if out is None:
    sys.exit(0)
if str(number) in host.get("fail", {}):
    sys.exit(host["fail"][str(number)])
if offset and not host.get("ranges", True):
    sys.exit(33)
content = bytes(range(256)) * 40
slow = host.get("slow", [])
with out.open("r+b" if offset else "wb") as target:
    target.seek(offset)
    target.truncate()
    if limited and (slow == "all" or number in slow):
        target.write(content[offset : offset + 1024])
        sys.exit(28)
    target.write(content[offset:])
"""
CORE = ["python", "/fixture/core-adapter", "/fixture/core-manifest"]
SYSTEM = ["python", "/fixture/system-adapter", "/fixture/system-manifest"]
AI = ["python", "/fixture/ai-adapter", "/fixture/ai-manifest"]


def core_kinds() -> tuple[str, ...]:
    """The record kinds of the core adapter in CORE_SOURCE."""
    path = Path(os.environ["CORE_SOURCE"]) / "receipts.py"
    spec = importlib.util.spec_from_file_location("core_receipts", path)
    assert spec is not None and spec.loader is not None
    receipts = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(receipts)
    return receipts.KINDS


def lock_entry(base, commit, version="1.0-1", hold=False):
    """An aur.lock entry as the deployment embeds it."""
    return {
        "base": base,
        "commit": commit,
        "version": version,
        "maintainer": None,
        "hold": hold,
    }


def aur_commit(base, version, names=None, depends=()):
    """An AUR commit for the fake git: its .SRCINFO text and pkgnames."""
    pkgver, pkgrel = version.split("-")
    names = names or [base]
    srcinfo = f"pkgbase = {base}\n\tpkgver = {pkgver}\n\tpkgrel = {pkgrel}\n"
    srcinfo += "".join(f"\tmakedepends = {name}\n" for name in depends)
    srcinfo += "".join(f"\npkgname = {name}\n" for name in names)
    return {"srcinfo": srcinfo, "names": names, "version": version}


def sha256(content):
    """The sha256 checksum of `content`, as a .SRCINFO writes it."""
    return hashlib.sha256(content).hexdigest()


def render_agents(root, program):
    """Render the makepkg agent lines of `program` into the fake `root`."""
    lines = root / "makepkg-agents.conf"
    lines.write_text(
        subprocess.run(
            [sys.executable, "-I", str(program), "--render", sys.executable],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    )
    return lines


def load_switch():
    """Load SOURCE as a module, for the parts that no fake command reaches."""
    spec = importlib.util.spec_from_file_location("arch_switch", SOURCE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SudoRefreshTests(unittest.TestCase):
    def setUp(self):
        self.switch = load_switch()
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def hold(self):
        """A process that outlives the test unless the cleanup kills it."""
        process = subprocess.Popen(["sleep", "60"])
        self.addCleanup(process.wait)
        self.addCleanup(os.kill, process.pid, signal.SIGKILL)
        return process

    def test_renewal_that_cannot_be_killed_is_a_refusal(self):
        # sudo runs with real uid 0, so a kill from the user can fail.
        denied = mock.patch.object(
            subprocess.Popen, "kill", side_effect=PermissionError(1, "denied")
        )
        limit = mock.patch.object(self.switch, "SUDO_RENEW_LIMIT", 0.1)
        with denied, limit:
            self.assertFalse(self.switch.renewed(self.hold()))
            refresh = self.switch.SudoRefresh("/unused", 3600)
            refresh.running = self.hold()
            refresh.stop()

    def test_failed_renewal_lets_a_later_validation_restart_the_refresh(self):
        renewals = self.root / "renewals"
        sudo = self.root / "sudo"
        # Each renewal is recorded and refused, so each start renews once.
        sudo.write_text(f"#!/bin/sh\necho renewal >> {renewals}\nexit 1\n")
        sudo.chmod(0o755)
        errors = []
        hook = mock.patch.object(threading, "excepthook", errors.append)
        with hook:
            refresh = self.switch.SudoRefresh(str(self.root / "absent"), 0.01)
            refresh.start()
            end = time.monotonic() + 5
            while refresh.stopping is not None and time.monotonic() < end:
                time.sleep(0.01)
            refresh.sudo = str(sudo)
            refresh.start()
            end = time.monotonic() + 5
            while not renewals.exists() and time.monotonic() < end:
                time.sleep(0.01)
            refresh.stop()
        self.assertEqual(errors, [])
        self.assertEqual(
            renewals.read_text().splitlines() if renewals.exists() else [], ["renewal"]
        )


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
            "git",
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
            "groups": [
                {
                    "name": "ai",
                    "label": "AI",
                    "declared": True,
                    "notReady": "fixture model is not prepared",
                }
            ],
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
            "aurLock": {"extra": lock_entry("extra", "c" * 40)},
            "makepkgAgents": str(render_agents(self.root, DOWNLOAD)),
            # Another name than the deployed one: the build reads it here.
            "makepkgDropin": "50-fixture-download.conf",
            # No refresh of the sudo timestamp runs unless a test asks.
            "sudoRefresh": 3600,
        }
        self.write_config()
        self.state["aur"] = {"c" * 40: aur_commit("extra", "1.0-1")}
        self.save()

    def queue(self, *names):
        """Let the fake core adapter mark these AUR builds."""
        self.state["aur_queue"] = list(names)
        self.save()
        home = mock.patch.dict(
            os.environ,
            {
                "HOME": str(self.root / "home"),
                "XDG_CACHE_HOME": str(self.root / "home/.cache"),
            },
        )
        home.start()
        self.addCleanup(home.stop)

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
        # A pending AUR build waits for an update.
        marker = self.root / "var/lib/nix-config/arch/aurbuild-extra.pending"
        marker.parent.mkdir(parents=True)
        marker.touch()
        self.invoke()
        self.assertFalse(
            any(
                call[0] in ("git", "makepkg")
                or call[:2] in (["pacman", "--upgrade"], ["pacman", "--sync"])
                for call in self.commands()
            )
        )
        self.assertEqual(
            self.adapter_phases(CORE),
            ["preflight", "repositories", "converge", "finish"],
        )
        self.assertLess(
            self.index(lambda call: call == [*SYSTEM, "converge"]),
            self.index(lambda call: call == [*CORE, "converge"]),
        )
        self.assertFalse(any(call[0] == "curl" for call in self.commands()))

    def test_preflight_failure_precedes_packages_and_writes(self):
        for name in ("core", "system", "ai"):
            adapter = f"/fixture/{name}-adapter"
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
        self.queue("extra")
        self.invoke("--update")
        upgrade = self.index(
            lambda call: (
                call[0] == "pacman" and "--sysupgrade" in call and "--noconfirm" in call
            )
        )
        order = [
            self.index(lambda call: call == [*SYSTEM, "preflight"]),
            self.index(lambda call: call == [*CORE, "repositories"]),
            self.index(lambda call: call == [*CORE, "packages"]),
            self.index(lambda call: call == [*CORE, "aurqueue"]),
            self.index(lambda call: call[0] == "git" and "fetch" in call),
            upgrade,
            self.index(lambda call: call[0] == "makepkg" and "--syncdeps" in call),
            self.index(lambda call: call[:2] == ["pacman", "--upgrade"]),
            self.index(lambda call: call == [*CORE, "aurrecord"]),
            self.index(lambda call: call == [*CORE, "withdrawpackages"]),
            self.index(lambda call: call == [*SYSTEM, "converge"]),
        ]
        self.assertEqual(order, sorted(order))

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
        self.config["hold"] = ["kitty"]
        self.write_config()
        self.invoke("--update")
        upgrades = [
            call
            for call in self.commands()
            if call[0] == "pacman" and "--sysupgrade" in call
        ]
        self.assertEqual(len(upgrades), 2)  # resolution, then the upgrade
        for call in upgrades:
            self.assertEqual(call[call.index("--ignore") + 1], "kitty")
            self.assertNotIn("kitty", call[call.index("--") :])
            self.assertIn("base", call[call.index("--") :])

        (self.root / "commands.jsonl").unlink()
        self.state["missing"] = ["kitty"]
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
        # The default cache under HOME, whatever the caller's environment sets.
        cache = mock.patch.dict(os.environ)
        cache.start()
        self.addCleanup(cache.stop)
        os.environ.pop("XDG_CACHE_HOME", None)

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

    def sudo_events(self, name):
        """The lines of the fake sudo's event file `name`."""
        path = self.root / name
        return path.read_text().splitlines() if path.exists() else []

    def ask_for_a_password(self, policy, **state):
        """Declare the patched build, and let sudo ask under `policy`."""
        self.declare_patched()
        self.config["sudoRefresh"] = 0.1
        self.write_config()
        self.state.update({"sudo_password": policy, **state})
        self.save()

    def test_long_build_keeps_the_sudo_timestamp(self):
        # The build ends with an expired timestamp unless renewals arrive.
        self.ask_for_a_password("timestamp", build_waits_for_refreshes=3)
        self.invoke("--update")
        self.assertEqual(len(self.sudo_events("sudo-prompts")), 1)

    def test_refused_refresh_stops_until_the_next_validation(self):
        # sudo keeps no timestamp, as with timestamp_timeout=0.
        self.ask_for_a_password("never", build_seconds=1)
        result = self.invoke("--update")
        self.assertNotIn("password is required", result.stdout + result.stderr)
        events = self.sudo_events("sudo-validations")
        first = events.index("-v ok")
        self.assertTrue(any(e.startswith("-n -v") for e in events[first:]))
        # The build adds no checked validation, so no prompt, before it.
        checked = [e for e in events[: events.index("build")] if e.startswith("-v ")]
        self.assertEqual(checked, ["-v ok"])
        # One refusal for each validation and for each build, at most.
        renewals = sum(e.startswith("-n -v") for e in events)
        validations = sum(e.startswith("-v ") for e in events)
        self.assertLessEqual(renewals, validations + events.count("build"))

    def test_refresh_restarts_after_the_next_validation(self):
        # The first renewal is refused during the transaction; the build
        # then needs a refresh that a later validation started.
        self.ask_for_a_password(
            "timestamp",
            sudo_refuse_first_refresh=True,
            transaction_waits_for_refusal=True,
            build_waits_for_refreshes=3,
        )
        self.invoke("--update")
        self.assertEqual(len(self.sudo_events("sudo-prompts")), 2)

    def test_checked_validation_keeps_the_timestamp_through_a_transaction(self):
        # No patched build: the transaction ends with an expired timestamp
        # unless renewals arrive.
        self.config["sudoRefresh"] = 0.1
        self.write_config()
        self.state.update(
            {"sudo_password": "timestamp", "transaction_waits_for_refreshes": 3}
        )
        self.save()
        self.invoke("--update")
        self.assertEqual(len(self.sudo_events("sudo-prompts")), 1)

    def test_checked_validation_restarts_the_refresh(self):
        # The first renewal is refused during the transaction; the AUR build
        # then needs the refresh that its checked validation starts again.
        self.queue("extra")
        self.config["sudoRefresh"] = 0.1
        self.write_config()
        self.state.update(
            {
                "sudo_password": "timestamp",
                "sudo_refuse_first_refresh": True,
                "transaction_waits_for_refusal": True,
                "build_waits_for_refreshes": 3,
            }
        )
        self.save()
        self.invoke("--update")
        self.assertEqual(len(self.sudo_events("sudo-prompts")), 2)

    def test_patched_build_follows_the_xdg_cache(self):
        self.declare_patched()
        cache = mock.patch.dict(os.environ, {"XDG_CACHE_HOME": str(self.root / "xdg")})
        cache.start()
        self.addCleanup(cache.stop)
        self.invoke("--update")
        self.assertEqual(
            Path(self.state["makepkg_cwd"]).parent, self.root / "xdg/nacre"
        )
        self.assertFalse((self.root / "home/.cache/nacre").exists())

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

    def test_locked_update_repeats_a_failed_archive_download(self):
        self.config["snapshot"] = "2026-12-01"
        self.write_config()
        self.state["download_failures"] = 2
        self.save()
        result = self.invoke("--update")
        downloads = self.transactions(download=True)
        self.assertEqual(len(downloads), 3)
        self.assertNotIn("--config", downloads[0])
        self.assertIn("--config", downloads[1])
        self.assertIn("--config", downloads[2])
        self.assertIn("downloading the rest again (2 of 3)", result.stdout)
        self.assertEqual(len(self.transactions(download=False)), 1)
        self.assertLess(
            self.commands().index(downloads[2]),
            self.commands().index(self.transactions(download=False)[0]),
        )

    def test_locked_update_stops_after_three_archive_downloads(self):
        self.config["snapshot"] = "2026-12-01"
        self.write_config()
        self.state["download_failure"] = "always"
        self.save()
        self.invoke("--update", code=1)
        downloads = self.transactions(download=True)
        self.assertEqual(len(downloads), 4)
        self.assertEqual(sum("--config" in call for call in downloads), 3)
        self.assertEqual(self.transactions(download=False), [])

    def test_locked_update_stops_when_a_signal_ends_the_download(self):
        self.config["snapshot"] = "2026-12-01"
        self.write_config()
        self.state["download_signal"] = True
        self.save()
        result = self.invoke("--update", code=128 + signal.SIGTERM)
        self.assertEqual(len(self.transactions(download=True)), 1)
        self.assertEqual(self.transactions(download=False), [])
        self.assertNotIn("Traceback", result.stderr)

    def test_locked_update_installs_aur_dependencies_from_the_archive(self):
        self.config["snapshot"] = "2026-12-01"
        self.write_config()
        self.state["aur"]["c" * 40] = aur_commit("extra", "1.0-1", depends=["libdep"])
        self.state.update({"unsatisfied": ["libdep"], "download_failure": True})
        self.queue("extra")
        self.invoke("--update")
        downloads = [
            call
            for call in self.commands()
            if call[0] == "pacman" and "--downloadonly" in call and "libdep" in call
        ]
        # A mirror failed: the retry downloads from the archive date alone.
        self.assertEqual(len(downloads), 2)
        self.assertIn("--config", downloads[1])
        self.assertNotIn("CacheServer", self.state["retry_config"])
        self.assertLess(
            self.commands().index(downloads[1]),
            self.index(lambda call: call[0] == "makepkg" and "--syncdeps" in call),
        )

    def download_agents(self, agents, host):
        """Declare `agents` in the system makepkg.conf, with fakes for their
        programs, and capture the generated configuration with `--update`."""
        for name in ("curl", "wget"):
            program = self.root / "usr/bin" / name
            program.parent.mkdir(parents=True, exist_ok=True)
            program.write_text(f"#!{sys.executable}\n{FAKE_HOST}")
            program.chmod(0o755)
        (self.root / "etc/makepkg.conf").write_text(
            "DLAGENTS=("
            + " ".join(f"'{agent.format(root=self.root)}'" for agent in agents)
            + ")\n"
        )
        (self.root / "host.json").write_text(json.dumps(host))
        self.queue("extra")
        self.invoke("--update")
        (self.root / "makepkg-config").write_text(self.state["makepkg_config"])

    def download_command(self, protocol, url="https://host.example/source.tar"):
        """The `protocol` agent of the captured configuration, split as
        makepkg's download_file does: `IFS=' ' read -a`, without `-r`."""
        words = subprocess.run(
            [
                "bash",
                "-c",
                'source "$1"; for a in "${DLAGENTS[@]}"; do '
                '[[ $a == "$2::"* ]] && agent=${a#*::}; done; '
                "IFS=' ' read -a words <<<\"$agent\"; "
                'printf "%s\\0" "${words[@]}"',
                "-",
                self.root / "makepkg-config",
                protocol,
            ],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.split("\0")[:-1]
        partial = self.root / "download/source.tar.part"
        partial.parent.mkdir(exist_ok=True)
        return [
            word.replace("%o", str(partial)).replace("%u", url) for word in words
        ], partial

    def download(self, protocol="https"):
        """Run the `protocol` agent; return its result and the partial file."""
        command, partial = self.download_command(protocol)
        result = subprocess.run(command, capture_output=True, text=True)
        return result, partial

    def requests(self):
        path = self.root / "requests.jsonl"
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text().splitlines()]

    def test_slow_source_download_resumes_on_a_new_connection(self):
        # The entry also runs from a path with characters that bash expands.
        odd = self.root / 'odd$HOME`x`"q"' / "makepkg_download.py"
        # makepkg's `read -a` drops a backslash: such a path stays unwrapped.
        escaped = self.root / "odd\\x" / "makepkg_download.py"
        for program in (odd, escaped):
            program.parent.mkdir()
            program.write_text(DOWNLOAD.read_text())
        for program in (DOWNLOAD, odd, escaped):
            with self.subTest(program=program):
                render_agents(self.root, program)
                (self.root / "requests.jsonl").unlink(missing_ok=True)
                (self.root / "download/source.tar.part").unlink(missing_ok=True)
                self.download_agents(
                    ["https::{root}/usr/bin/curl -fL --retry 3 -o %o %u"],
                    {"slow": [0]},
                )
                result, partial = self.download()
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(
                    [request["offset"] for request in self.requests()],
                    [0] if program == escaped else [0, HOST_CHUNK],
                )
                self.assertEqual(partial.read_bytes(), HOST_SOURCE)

    def test_slow_link_source_download_completes_without_the_limit(self):
        # The system agent resumes, as Arch's default does, so the run
        # without the limit meets a host without ranges too.
        agents = ["https::{root}/usr/bin/curl -fL -C - --retry 3 -o %o %u"]
        self.download_agents(agents, {"slow": "all"})
        for host in ({"slow": "all"}, {"slow": "all", "ranges": False}):
            with self.subTest(host=host):
                (self.root / "requests.jsonl").unlink(missing_ok=True)
                (self.root / "host.json").write_text(json.dumps(host))
                result, partial = self.download()
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(partial.read_bytes(), HOST_SOURCE)
                runs = self.requests()
                if not host.get("ranges", True):
                    # Each refused resume repeats its run from zero.
                    runs = [r for r in runs if r["offset"] == 0]
                self.assertEqual([r["limited"] for r in runs], [True] * 5 + [False])
                partial.unlink()
        # Another failure of a limited run goes to the run without the limit.
        (self.root / "requests.jsonl").unlink()
        (self.root / "host.json").write_text(json.dumps({"fail": {"0": 22}}))
        result, partial = self.download()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([r["limited"] for r in self.requests()], [True, False])
        self.assertEqual(partial.read_bytes(), HOST_SOURCE)

    def test_other_source_download_agents_run_unchanged(self):
        self.download_agents(
            [
                "http::{root}/usr/bin/wget -O %o %u",
                "https::{root}/usr/bin/curl %u",
            ],
            {},
        )
        for protocol, words in (
            ("http", ["-O", "{partial}", "{url}"]),
            ("https", ["{url}"]),
        ):
            with self.subTest(protocol=protocol):
                (self.root / "requests.jsonl").unlink(missing_ok=True)
                url = f"{protocol}://host.example/source.tar"
                command, partial = self.download_command(protocol, url)
                subprocess.run(command, check=True)
                self.assertEqual(
                    [r["args"] for r in self.requests()],
                    [[w.format(partial=partial, url=url) for w in words]],
                )

    def test_source_download_entry_stops_on_a_signal_or_a_missing_agent(self):
        agents = ["https::{root}/usr/bin/curl -fL --retry 3 -o %o %u"]
        self.download_agents(agents, {"action": "kill"})
        result, _ = self.download()
        self.assertEqual(result.returncode, 143, result.stderr)
        self.assertEqual(len(self.requests()), 1)

        (self.root / "requests.jsonl").unlink()
        (self.root / "host.json").write_text(json.dumps({"action": "wait"}))
        command, _ = self.download_command("https")
        process = subprocess.Popen(
            command, stderr=subprocess.PIPE, text=True, start_new_session=True
        )
        for _ in range(500):
            if self.requests():
                break
            time.sleep(0.02)
        os.killpg(process.pid, signal.SIGINT)
        _, stderr = process.communicate(timeout=30)
        self.assertEqual(process.returncode, 130, stderr)
        self.assertEqual(len(self.requests()), 1)
        self.assertNotIn("Traceback", stderr)

        missing = self.root / "usr/bin/missing"
        result = subprocess.run(
            [
                sys.executable,
                "-I",
                str(DOWNLOAD),
                str(self.root / "download.part"),
                str(missing),
                "-o",
                str(self.root / "download.part"),
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 1)
        self.assertEqual(len(result.stderr.splitlines()), 1, result.stderr)
        self.assertIn(str(missing), result.stderr)

        # A partial file that the entry cannot remove after a refused resume.
        (self.root / "requests.jsonl").unlink()
        (self.root / "host.json").write_text(json.dumps({"ranges": False}))
        command, partial = self.download_command("https")
        partial.write_bytes(HOST_SOURCE[:HOST_CHUNK])
        partial.parent.chmod(0o555)
        self.addCleanup(partial.parent.chmod, 0o755)
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(len(self.requests()), 1)
        self.assertEqual(len(result.stderr.splitlines()), 1, result.stderr)
        self.assertIn(f"cannot remove {partial}", result.stderr)

    def test_download_program_refuses_a_wrong_render_call(self):
        ran = self.root / "ran"
        for args in (["--render"], ["--render", "/usr/bin/touch", str(ran)]):
            with self.subTest(args=args):
                result = subprocess.run(
                    [sys.executable, "-I", str(DOWNLOAD), *args],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertTrue(result.stderr.startswith("usage:"), result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertFalse(ran.exists())

    def test_update_ignores_the_deployed_download_drop_in(self):
        # The drop-in of an earlier generation names its own program: here a
        # recording program that runs the agent once, without a restart.
        earlier = self.root / "earlier/makepkg_download.py"
        earlier.parent.mkdir()
        earlier.write_text(DOWNLOAD.read_text())
        dropin = self.root / "etc/makepkg.conf.d" / self.config["makepkgDropin"]
        dropin.parent.mkdir()
        dropin.write_text(render_agents(self.root, earlier).read_text())
        render_agents(self.root, DOWNLOAD)
        calls = self.root / "earlier-calls"
        earlier.write_text(
            "import subprocess, sys\n"
            f"open({str(calls)!r}, 'a').write('call\\n')\n"
            "sys.exit(subprocess.run(sys.argv[2:]).returncode)\n"
        )
        self.download_agents(
            ["https::{root}/usr/bin/curl -fL --retry 3 -o %o %u"], {"slow": [0]}
        )
        result, partial = self.download()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([r["offset"] for r in self.requests()], [0, HOST_CHUNK])
        self.assertEqual(partial.read_bytes(), HOST_SOURCE)
        self.assertFalse(calls.exists())

    def test_download_drop_in_without_its_program_keeps_the_stock_agents(self):
        agents = ["https::/usr/bin/curl -fL -o %o %u", "ftp::/usr/bin/curl -o %o %u"]
        (self.root / "etc/makepkg.conf").write_text(
            "DLAGENTS=(" + " ".join(f"'{agent}'" for agent in agents) + ")\n"
        )
        copy = self.root / "gone/makepkg_download.py"
        copy.parent.mkdir()
        copy.write_text(DOWNLOAD.read_text())
        missing_program = render_agents(self.root, copy).read_text()
        copy.unlink()
        # The interpreter of the lines does not exist.
        missing_interpreter = subprocess.run(
            [
                sys.executable,
                "-I",
                str(DOWNLOAD),
                "--render",
                str(self.root / "no-python"),
            ],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        for lines in (missing_program, missing_interpreter):
            with self.subTest(lines=lines):
                dropin = self.root / "dropin.conf"
                dropin.write_text(lines)
                # makepkg's source_safe stops when the source fails.
                result = subprocess.run(
                    [
                        "bash",
                        "-c",
                        'source "$1"; if ! source "$2"; then exit 1; fi; '
                        'printf "%s\\n" "${DLAGENTS[@]}"',
                        "-",
                        self.root / "etc/makepkg.conf",
                        dropin,
                    ],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.splitlines(), agents)

    def source_directory(self):
        """The SRCDEST of the last build, as makepkg's load_makepkg_config gives it:
        the captured configuration in the build environment, then the
        environment's own SRCDEST over it."""
        config = self.root / "makepkg-config"
        config.write_text(self.state["makepkg_config"])
        environment = self.state["makepkg_env"]
        configured = subprocess.run(
            [
                shutil.which("bash") or "bash",
                "-c",
                'source "$1" 2>/dev/null; printf "%s" "$SRCDEST"',
                "-",
                config,
            ],
            env=environment,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        return Path(environment.get("SRCDEST", configured))

    def test_update_keeps_aur_sources_for_a_retry(self):
        sources = self.root / "home/.cache/nacre/aur/sources/extra" / ("c" * 40)
        self.state["build_failure"] = True
        self.queue("extra")
        self.invoke("--update", code=1)
        self.assertEqual(self.source_directory(), sources)
        self.state["build_failure"] = False
        self.save()
        self.invoke("--update")
        self.assertEqual(self.source_directory(), sources)
        self.assertEqual(self.state["makepkg_sources"], ["source.tar"])
        self.assertNotIn("SRCDEST", self.state["makepkg_env"])
        self.assertEqual(
            list((self.root / "home/.cache/nacre/aur").glob("build-*")), []
        )

    def test_update_replaces_aur_sources_of_another_commit(self):
        base = self.root / "home/.cache/nacre/aur/sources/extra"
        self.queue("extra")
        self.invoke("--update")
        (base / ("c" * 40) / "partial.part").touch()
        self.invoke("--update")
        self.assertEqual(self.state["makepkg_sources"], ["source.tar"])

        self.config["aurLock"]["extra"] = lock_entry("extra", "d" * 40, "1.1-1")
        self.write_config()
        self.state["aur"]["d" * 40] = aur_commit("extra", "1.1-1")
        self.save()
        self.invoke("--update")
        self.assertEqual(self.state["makepkg_sources"], [])
        self.assertEqual(self.source_directory(), base / ("d" * 40))
        self.assertEqual([path.name for path in base.iterdir()], ["d" * 40])

    def test_update_keeps_the_operator_source_directory(self):
        operator = self.root / "operator-sources"
        operator.mkdir()
        (operator / "keep.part").touch()
        (self.root / "etc/makepkg.conf").write_text(f"SRCDEST={operator}\n")
        self.queue("extra")
        self.invoke("--update")
        self.assertEqual(self.source_directory(), operator)
        self.assertTrue((operator / "keep.part").exists())

    def test_update_stops_when_the_source_directory_fails(self):
        blocker = self.root / "home/.cache/nacre/aur/sources/extra"
        blocker.parent.mkdir(parents=True)
        blocker.touch()
        self.queue("extra")
        result = self.invoke("--update", code=1)
        self.assertIn("extra", result.stderr)
        self.assertIn(str(blocker), result.stderr)
        self.assertNotIn("Traceback", result.stdout + result.stderr)
        self.assertFalse(
            any(
                call[0] == "makepkg" and "--syncdeps" in call
                for call in self.commands()
            )
        )

    def source_dir(self, commit):
        """The source cache directory of `commit` of the base `extra`."""
        return self.root / "home/.cache/nacre/aur/sources/extra" / commit

    def cache_files(self, commit, files):
        """Put `files`, a name-to-content map, into the source cache of `commit`."""
        directory = self.source_dir(commit)
        directory.mkdir(parents=True, exist_ok=True)
        for name, content in files.items():
            (directory / name).write_bytes(content)

    def write_sources(self, commit, version, fields):
        """Give the fake `commit` of `extra` a .SRCINFO whose pkgbase section
        also holds `fields`, a list of (key, value) pairs."""
        entry = aur_commit("extra", version)
        head, separator, tail = entry["srcinfo"].partition("\npkgname")
        entry["srcinfo"] = (
            head + "".join(f"\t{k} = {v}\n" for k, v in fields) + separator + tail
        )
        self.state["aur"][commit] = entry
        self.save()

    def built(self):
        """Whether the fake makepkg ran a build."""
        return any(
            call[0] == "makepkg" and "--syncdeps" in call for call in self.commands()
        )

    def test_update_keeps_a_verified_source_for_another_commit(self):
        font, app = b"font archive", b"app of c"
        self.write_sources(
            "c" * 40,
            "1.0-1",
            [
                ("source", "font.zip::https://host.example/font.zip"),
                ("source", "https://host.example/app.bin"),
                ("source", "https://host.example/skip.bin"),
                ("sha256sums", sha256(font)),
                ("sha256sums", sha256(app)),
                ("sha256sums", sha256(b"skip")),
            ],
        )
        self.queue("extra")
        self.invoke("--update")
        self.cache_files(
            "c" * 40, {"font.zip": font, "app.bin": app, "skip.bin": b"skip"}
        )
        self.config["aurLock"]["extra"] = lock_entry("extra", "d" * 40, "1.1-1")
        self.write_config()
        self.write_sources(
            "d" * 40,
            "1.1-1",
            [
                ("source", "font.zip::https://host.example/font.zip"),
                ("source", "https://host.example/app.bin"),
                ("source", "https://host.example/skip.bin"),
                ("sha256sums", sha256(font)),
                ("sha256sums", sha256(b"app of d")),
                ("sha256sums", "SKIP"),
            ],
        )
        with self.subTest("another commit"):
            self.invoke("--update")
            self.assertEqual(self.state["makepkg_sources"], ["font.zip"])
            self.assertEqual(
                (self.source_dir("d" * 40) / "font.zip").read_bytes(), font
            )
        with self.subTest("a bad file in the new directory"):
            shutil.rmtree(self.source_dir("d" * 40), ignore_errors=True)
            self.cache_files(
                "c" * 40, {"font.zip": font, "app.bin": app, "skip.bin": b"skip"}
            )
            self.cache_files("d" * 40, {"font.zip": b"broken download"})
            self.invoke("--update")
            self.assertEqual(self.state["makepkg_sources"], ["font.zip"])
            self.assertEqual(
                (self.source_dir("d" * 40) / "font.zip").read_bytes(), font
            )

    def test_update_drops_a_cached_source_that_fails_its_checksum(self):
        # A good and a bad file in each form, each with its own checksum.
        good = {
            name: name.encode()
            for name in ("named.zip", "plain.bin", "arch.bin", "b2.bin")
        }
        files = {**good, **{f"bad-{n}": b"other content" for n in good}}
        self.write_sources(
            "c" * 40,
            "1.0-1",
            [
                ("source", "named.zip::https://host.example/a"),
                ("source", "bad-named.zip::https://host.example/b"),
                ("source", "https://host.example/plain.bin"),
                ("source", "https://host.example/bad-plain.bin"),
                ("source", "https://host.example/b2.bin"),
                ("source", "https://host.example/bad-b2.bin"),
                ("sha256sums", sha256(b"named.zip")),
                ("sha256sums", sha256(b"bad-named.zip")),
                ("sha256sums", sha256(b"plain.bin")),
                ("sha256sums", sha256(b"bad-plain.bin")),
                ("sha256sums", "SKIP"),
                ("sha256sums", "SKIP"),
                ("b2sums", "SKIP"),
                ("b2sums", "SKIP"),
                ("b2sums", "SKIP"),
                ("b2sums", "SKIP"),
                ("b2sums", hashlib.blake2b(b"b2.bin").hexdigest()),
                ("b2sums", hashlib.blake2b(b"bad-b2.bin").hexdigest()),
                ("source_x86_64", "https://host.example/arch.bin"),
                ("source_x86_64", "https://host.example/bad-arch.bin"),
                ("sha256sums_x86_64", sha256(b"arch.bin")),
                ("sha256sums_x86_64", sha256(b"bad-arch.bin")),
            ],
        )
        self.queue("extra")
        self.invoke("--update")
        self.cache_files("c" * 40, files)
        self.invoke("--update")
        self.assertEqual(self.state["makepkg_sources"], sorted([*good, "source.tar"]))

    def test_update_keeps_a_cached_source_with_an_uppercase_checksum(self):
        self.write_sources(
            "c" * 40,
            "1.0-1",
            [
                ("source", "https://host.example/font.zip"),
                ("sha256sums", sha256(b"font").upper()),
            ],
        )
        self.cache_files("c" * 40, {"font.zip": b"font"})
        self.queue("extra")
        self.invoke("--update")
        self.assertEqual(self.state["makepkg_sources"], ["font.zip"])

    def test_update_stops_on_a_source_name_outside_the_cache(self):
        cache = self.source_dir("c" * 40)
        absolute = self.root / "witness/abs.bin"
        cases = [
            ("../x", "../x::https://host.example/x", cache.parent / "x"),
            ("a/b", "a/b::https://host.example/b", cache / "a/b"),
            (str(absolute), f"{absolute}::https://host.example/abs", absolute),
            ("..", "..::https://host.example/up", None),
            ("", "::https://host.example/empty", None),
        ]
        self.queue("extra")
        for name, source, witness in cases:
            with self.subTest(name=name):
                (self.root / "commands.jsonl").unlink(missing_ok=True)
                self.write_sources(
                    "c" * 40,
                    "1.0-1",
                    [("source", source), ("sha256sums", sha256(b"expected"))],
                )
                if witness is not None:
                    witness.parent.mkdir(parents=True, exist_ok=True)
                    witness.write_bytes(b"witness")
                result = self.invoke("--update", code=1)
                self.srcinfo_stop(result, "extra", f'"{name}"')
                self.assertNotIn("Traceback", result.stdout + result.stderr)
                if witness is not None:
                    self.assertEqual(witness.read_bytes(), b"witness")
        with self.subTest("a SKIP source without a name"):
            self.write_sources(
                "c" * 40,
                "1.0-1",
                [("source", "https://host.example/dir/"), ("sha256sums", "SKIP")],
            )
            self.invoke("--update")
        with self.subTest("a VCS source with a checksum"):
            # makepkg reads the protocol before the first "+": git, not https.
            self.write_sources(
                "c" * 40,
                "1.0-1",
                [
                    ("source", "git+https://host.example/repo/"),
                    ("source", "hg+https://host.example/clone"),
                    ("sha256sums", sha256(b"expected")),
                    ("sha256sums", sha256(b"expected")),
                ],
            )
            self.cache_files("c" * 40, {"clone": b"a VCS file"})
            self.invoke("--update")
            self.assertIn("clone", self.state["makepkg_sources"])

    def test_update_leaves_sources_with_a_short_checksum_array_to_makepkg(self):
        sources = [
            ("source", "https://host.example/a.bin"),
            ("source", "https://host.example/b.bin"),
        ]
        cases = {
            "a short array": [*sources, ("sha256sums", sha256(b"expected"))],
            "no array": sources,
        }
        self.queue("extra")
        for case, fields in cases.items():
            with self.subTest(case):
                shutil.rmtree(self.source_dir("c" * 40), ignore_errors=True)
                self.write_sources("c" * 40, "1.0-1", fields)
                self.cache_files("c" * 40, {"a.bin": b"a", "b.bin": b"b"})
                result = self.invoke("--update")
                self.assertEqual(self.state["makepkg_sources"], ["a.bin", "b.bin"])
                self.assertNotIn("Traceback", result.stdout + result.stderr)

    def test_update_stops_when_a_cached_source_cannot_be_read(self):
        fields = [
            ("source", "https://host.example/x.bin"),
            ("sha256sums", sha256(b"x")),
        ]
        self.queue("extra")
        with self.subTest("an unreadable file"):
            self.write_sources("c" * 40, "1.0-1", fields)
            self.cache_files("c" * 40, {"x.bin": b"x"})
            unreadable = self.source_dir("c" * 40) / "x.bin"
            unreadable.chmod(0)
            # The next case may remove the file before the cleanup runs.
            self.addCleanup(lambda: unreadable.exists() and unreadable.chmod(0o644))
            result = self.invoke("--update", code=1)
            self.assertIn(
                f"{self.source_dir('c' * 40)} of the AUR package extra", result.stderr
            )
            self.assertNotIn("Traceback", result.stdout + result.stderr)
            self.assertFalse(self.built())
            unreadable.chmod(0o644)
        with self.subTest("a directory that takes no file"):
            (self.root / "commands.jsonl").unlink(missing_ok=True)
            self.config["aurLock"]["extra"] = lock_entry("extra", "d" * 40, "1.1-1")
            self.write_config()
            self.write_sources("d" * 40, "1.1-1", fields)
            self.cache_files("d" * 40, {})
            closed = self.source_dir("d" * 40)
            closed.chmod(0o555)
            self.addCleanup(closed.chmod, 0o755)
            result = self.invoke("--update", code=1)
            self.assertIn(f"{closed} of the AUR package extra", result.stderr)
            self.assertNotIn("Traceback", result.stdout + result.stderr)
            self.assertFalse(self.built())

    def test_update_builds_aur_packages_without_debug_packages(self):
        etc = self.root / "etc"
        (etc / "makepkg.conf.d").mkdir(parents=True, exist_ok=True)
        (etc / "makepkg.conf").write_text("OPTIONS=(strip debug)\n")
        (etc / "makepkg.conf.d/local.conf").write_text("OPTIONS+=(lto)\n")
        self.queue("extra")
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

    def test_update_builds_the_locked_commit_and_installs_it(self):
        self.queue("extra")
        self.invoke("--update")
        calls = self.commands()
        fetch = calls[self.index(lambda call: call[0] == "git" and "fetch" in call)]
        self.assertEqual(fetch[-2:], ["https://aur.archlinux.org/extra.git", "c" * 40])
        build = self.index(lambda call: call[0] == "makepkg" and "--syncdeps" in call)
        self.assertEqual(calls[build][-3:], ["--syncdeps", "--rmdeps", "--noconfirm"])
        work = Path(self.state["makepkg_cwd"]).parent
        installs = [call for call in calls if call[:2] == ["pacman", "--upgrade"]]
        self.assertEqual(
            installs,
            [
                [
                    "pacman",
                    "--upgrade",
                    "--noconfirm",
                    str(work / "out/extra-1.0-1-x86_64.pkg.tar.zst"),
                ]
            ],
        )
        self.assertFalse(work.exists())

    def test_split_base_installs_only_the_declared_package(self):
        self.state["aur"]["c" * 40] = aur_commit(
            "extra", "1.0-1", names=["extra", "extra-docs"]
        )
        self.queue("extra")
        self.invoke("--update")
        install = self.commands()[
            self.index(lambda call: call[:2] == ["pacman", "--upgrade"])
        ]
        self.assertEqual(
            [Path(path).name for path in install[3:]],
            ["extra-1.0-1-x86_64.pkg.tar.zst"],
        )

    def test_split_base_installs_only_the_queued_package(self):
        self.config["aur"] = ["extra", "extra-docs"]
        self.config["aurLock"]["extra-docs"] = lock_entry("extra", "c" * 40)
        self.write_config()
        self.state["aur"]["c" * 40] = aur_commit(
            "extra", "1.0-1", names=["extra", "extra-docs"]
        )
        self.queue("extra")
        self.invoke("--update")
        install = self.commands()[
            self.index(lambda call: call[:2] == ["pacman", "--upgrade"])
        ]
        self.assertEqual(
            [Path(path).name for path in install[3:]],
            ["extra-1.0-1-x86_64.pkg.tar.zst"],
        )

    def test_failed_aur_build_installs_no_aur_package(self):
        self.config["aur"] = ["extra", "other"]
        self.config["aurLock"]["other"] = lock_entry("other", "d" * 40)
        self.write_config()
        self.state["aur"]["d" * 40] = aur_commit("other", "1.0-1")
        self.state["build_failures"] = ["other"]
        self.queue("extra", "other")
        result = self.invoke("--update", code=1)
        self.assertIn("AUR package other did not build", result.stderr)
        self.assertFalse(
            any(call[:2] == ["pacman", "--upgrade"] for call in self.commands())
        )
        self.assertNotIn([*CORE, "aurrecord"], self.commands())

    def test_commit_missing_from_the_aur_comes_from_the_mirror(self):
        self.state["aur_absent"] = ["c" * 40]
        self.queue("extra")
        self.invoke("--update")
        fetches = [call for call in self.commands() if "fetch" in call]
        self.assertEqual(
            fetches[-1][-2:], ["https://github.com/archlinux/aur.git", "c" * 40]
        )

    def test_commit_that_no_server_has_stops_before_the_transaction(self):
        self.state.update({"aur_absent": ["c" * 40], "mirror_absent": ["c" * 40]})
        self.queue("extra")
        result = self.invoke("--update", code=1)
        self.assertIn(f"no AUR server has commit {'c' * 40} of extra", result.stderr)
        self.assertEqual(self.transactions(download=False), [])

    def test_commit_with_another_version_stops_before_the_transaction(self):
        self.state["aur"]["c" * 40] = aur_commit("extra", "2.0-1")
        self.queue("extra")
        result = self.invoke("--update", code=1)
        self.assertIn("builds 2.0-1, not the locked 1.0-1", result.stderr)
        self.assertEqual(self.transactions(download=False), [])

    def srcinfo_stop(self, result, *texts):
        """Assert a stop before the transaction that names `texts`."""
        for text in texts:
            self.assertIn(text, result.stderr)
        self.assertEqual(self.transactions(download=False), [])
        self.assertFalse(
            any(
                call[0] == "makepkg" and "--syncdeps" in call
                for call in self.commands()
            )
        )
        self.assertEqual(
            list((self.root / "home/.cache/nacre/aur").glob("build-*")), []
        )

    def test_pkgbuild_that_generates_another_source_stops_the_update(self):
        commit = self.state["aur"]["c" * 40]
        self.state["printsrcinfo"] = commit["srcinfo"].replace(
            "\tpkgrel = 1\n", "\tpkgrel = 1\n\tsource = https://elsewhere.example/x\n"
        )
        self.queue("extra")
        result = self.invoke("--update", code=1)
        self.srcinfo_stop(result, "extra", "source", "c" * 12)

    def test_failed_printsrcinfo_stops_the_update(self):
        self.state["printsrcinfo_failure"] = True
        self.queue("extra")
        result = self.invoke("--update", code=1)
        self.srcinfo_stop(result, "extra", "makepkg --printsrcinfo")
        # Diagnostics keep both streams of the failed command.
        self.assertIn("partial output", result.stdout + result.stderr)
        self.assertIn("fixture failure", result.stdout + result.stderr)

    def test_pkgbuild_that_adds_an_empty_override_stops_the_update(self):
        commit = self.state["aur"]["c" * 40]
        self.state["printsrcinfo"] = commit["srcinfo"] + "\tdepends = \n"
        self.queue("extra")
        result = self.invoke("--update", code=1)
        self.srcinfo_stop(result, "extra", "depends")

    def test_pkgbuild_that_generates_its_fields_in_another_form_builds(self):
        self.state["aur"]["c" * 40]["srcinfo"] = (
            "pkgbase = extra\n\tpkgdesc = Old text\n\tpkgver = 1.0\n"
            "\tpkgrel = 1\n\tsource = https://example.org/x.tar.gz\n"
            "\tsha256sums = 0123\n\npkgname = extra\n"
        )
        self.state["printsrcinfo"] = (
            "pkgbase = extra\n\tpkgrel = 1\n\tpkgver = 1.0\n"
            "\tsha256sums = 0123\n\tsource = https://example.org/x.tar.gz\n"
            "\tpkgdesc = New text\n\npkgname = extra\n"
        )
        self.queue("extra")
        self.invoke("--update")
        install = self.commands()[
            self.index(lambda call: call[:2] == ["pacman", "--upgrade"])
        ]
        self.assertEqual(
            [Path(path).name for path in install[3:]],
            ["extra-1.0-1-x86_64.pkg.tar.zst"],
        )

    def test_one_base_with_two_commits_stops_before_any_change(self):
        self.config["aur"] = ["extra", "extra-docs"]
        self.config["aurLock"]["extra-docs"] = lock_entry("extra", "d" * 40)
        self.write_config()
        result = self.invoke("--update", code=1)
        self.assertIn("more than one commit", result.stderr)
        self.assertEqual(self.adapter_phases(CORE), [])

    def test_malformed_lock_entry_stops_before_any_change(self):
        del self.config["aurLock"]["extra"]["commit"]
        self.write_config()
        result = self.invoke("--plan", code=1)
        self.assertIn("the aur.lock entry of extra is malformed", result.stderr)
        self.assertEqual(self.adapter_phases(CORE), [])

    def test_one_base_with_two_commits_stops_no_switch(self):
        self.config["aur"] = ["extra", "extra-docs"]
        self.config["aurLock"]["extra-docs"] = lock_entry("extra", "d" * 40)
        self.write_config()
        self.invoke()
        result = self.invoke("--plan")
        self.assertIn(
            "! aur.lock gives AUR base extra more than one commit", result.stdout
        )

    def test_unlocked_aur_package_stops_an_update_but_not_a_switch(self):
        self.config["aurLock"] = {}
        self.write_config()
        result = self.invoke("--update", code=1)
        self.assertIn("have no aur.lock entry; run nacre upgrade aur", result.stderr)
        self.assertEqual(self.adapter_phases(CORE), [])
        self.assertFalse(
            any(call[0] == "pacman" and "--sync" in call for call in self.commands())
        )
        # An installed package without an entry still converges.
        self.invoke()
        result = self.invoke("--plan")
        self.assertIn(
            "! AUR package extra has no aur.lock entry; run nacre upgrade aur",
            result.stdout,
        )

    def test_declared_aur_package_requires_makepkg(self):
        (self.root / "bin/makepkg").unlink()
        result = self.invoke(code=1)
        self.assertIn("required command is missing", result.stderr)
        self.assertEqual(self.adapter_phases(CORE), [])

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
                call[0] == "pacman" and "--needed" in call and "--print" not in call
                for call in self.commands()
            )
        )

    def test_failed_upgrade_stops_before_aur_and_policy(self):
        self.queue("extra")
        for key, code in (("upgrade_failure", 1), ("kernel_upgrade", 75)):
            with self.subTest(key=key):
                (self.root / "commands.jsonl").unlink(missing_ok=True)
                self.state[key] = True
                self.save()
                self.invoke("--update", code=code)
                self.assertFalse(
                    any(
                        call[0] == "makepkg" and "--syncdeps" in call
                        for call in self.commands()
                    )
                )
                self.assertNotIn("converge", self.adapter_phases(CORE))
                self.state.pop(key)

    def test_nix_upgrade_restarts_the_daemon_before_the_kernel_check(self):
        # The old daemon cannot load the replaced libraries, and nacre still
        # evaluates the checkout after the stop for a reboot.
        restart = ["systemctl", "try-restart", "nix-daemon.service"]
        self.invoke("--update")
        self.assertNotIn(restart, self.commands())
        self.state.update(nix_upgrade="2.36.1-1", kernel_upgrade=True)
        self.save()
        self.invoke("--update", code=75)
        self.assertEqual(self.commands()[-1], restart)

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
        ai.write_text(json.dumps({"group": "ai"}))
        self.config["adapters"]["ai"]["manifest"] = str(ai)
        self.write_config()
        self.invoke("--forget", "ai:serve:443")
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
        for name in ("core", "system", "ai"):
            adapter = f"/fixture/{name}-adapter"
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
                [*AI, "purgecheck"],
                [*CORE, "extensions"],
                [*AI, "purge"],
                [*SYSTEM, "purge"],
                [*CORE, "purge"],
            ],
        )
        self.assertFalse(
            any(call[0] in ("pacman", "git", "makepkg") for call in self.commands())
        )

    def test_group_withdraws_after_the_preflights_and_before_packages_and_core(self):
        for arguments in ([], ["--update"]):
            with self.subTest(arguments):
                (self.root / "commands.jsonl").unlink(missing_ok=True)
                self.invoke(*arguments)
                calls = self.commands()
                withdraw = calls.index([*AI, "withdraw"])
                preflights = [
                    i for i, call in enumerate(calls) if call[3:4] == ["preflight"]
                ]
                self.assertEqual(len(preflights), 4)
                self.assertLess(max(preflights), withdraw)
                later = [
                    i
                    for i, call in enumerate(calls)
                    if call[:2] in (["pacman", "--sync"], ["pacman", "--upgrade"])
                    or call == [*CORE, "repositories"]
                ]
                self.assertLess(withdraw, min(later))
                self.assertLess(withdraw, calls.index([*SYSTEM, "converge"]))

    def test_undeclared_group_only_withdraws_and_its_extension_is_skipped(self):
        self.config["groups"][0]["declared"] = False
        self.write_config()
        result = self.invoke()
        self.assertEqual(self.adapter_phases(AI), ["preflight", "withdraw"])
        self.assertIn("ai is not ready", result.stderr)
        (self.root / "commands.jsonl").unlink()
        self.invoke("--plan")
        self.assertEqual(self.adapter_phases(AI), ["preflight", "plan"])
        self.assertFalse(
            any(call[1:2] == ["/fixture/extension-adapter"] for call in self.commands())
        )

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
        self.assertFalse(
            any(call[0] in ("git", "makepkg", "curl") for call in self.commands())
        )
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
