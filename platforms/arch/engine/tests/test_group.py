# pyright: standard
"""The rules of a resource group on a temporary root with a fake host."""

import contextlib
import copy
import hashlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path[:0] = [str(Path(__file__).resolve().parents[2])]
sys.path[:0] = [str(Path(__file__).resolve().parent)]

from engine.assets import fingerprint  # noqa: E402
from engine.group import GroupAdapter  # noqa: E402
from fakes import Host  # noqa: E402
from nix_adapter import Conflict, Files  # noqa: E402

STATE = "var/lib/nix-config/arch"
UNIT = "systemd/system/demo.service"
TARGET = "http://127.0.0.1:8081"
DEFAULT = "package default\n"


def sha256(text):
    return hashlib.sha256(text.encode()).hexdigest()


def entry(name, text, unit=None, replaces=()):
    return {
        "name": name,
        "path": f"/etc/{name}",
        "text": text,
        "source": None,
        "target": None,
        "mode": "0644",
        "group": "root",
        "adopt": False,
        "replaces": [sha256(content) for content in replaces],
        "unit": unit,
        "dropin": False,
        "restartIfChanged": True,
    }


def unit(name, triggers=None, reloads=None):
    return {
        "name": name,
        "package": None,
        "start": True,
        "triggers": triggers,
        "reloads": reloads,
        "restartIfChanged": True,
    }


def group(version="1"):
    """An authored server and a packaged proxy, whose files hold `version`."""
    config, site = f"config {version}\n", f"site {version}\n"
    return {
        "group": "demo",
        "label": "Demo",
        "assets": {
            "selector": {"path": "/opt/demo/current", "target": "revisions/one"},
            "files": [
                {"path": "/opt/demo/revisions/one/server", "text": None},
                {"path": "/opt/demo/revisions/one/build", "text": "one\n"},
            ],
            "stamped": [
                {
                    "path": "/var/lib/demo/model",
                    "receipt": "/var/lib/demo/model.receipt",
                    "lines": ["repository", "revision"],
                }
            ],
        },
        "etc": [
            entry("demo/config", config),
            entry("proxy/main", "main\n", replaces=[DEFAULT, ""]),
            entry("proxy/site", site),
            entry(UNIT, f"[Service]\n# {version}\n", unit="demo.service"),
        ],
        "units": [
            unit("demo.service", triggers=sha256(config)),
            unit("proxy.service", reloads=sha256(site)),
        ],
        "checks": [{"name": "demo", "url": "http://127.0.0.1:8080/"}],
        "serve": [{"port": 443, "target": TARGET}],
    }


def undeclared():
    return {
        **group(),
        "assets": None,
        "etc": [],
        "units": [],
        "checks": [],
        "serve": [],
    }


class Stop(BaseException):
    """The process ended here."""


class Machine:
    """One temporary host with prepared assets."""

    def __init__(self, root: Path):
        self.root = root
        for name in ("etc/proxy", "opt/demo/revisions/one", "var/lib/demo"):
            (root / name).mkdir(parents=True)
        (root / "etc/group").write_text(f"root:x:{os.getgid()}:\n")
        (root / "etc/proxy/main").write_text(DEFAULT)
        (root / "opt/demo/revisions/one/server").write_text("binary")
        (root / "opt/demo/revisions/one/build").write_text("one\n")
        (root / "opt/demo/current").symlink_to("revisions/one")
        model = root / "var/lib/demo/model"
        model.write_text("model")
        receipt = root / "var/lib/demo/model.receipt"
        receipt.write_text(f"repository\nrevision\n{fingerprint(model)}\n")
        receipt.chmod(0o644)
        self.host = Host(
            root,
            {
                "demo.service": ["/etc/demo/config"],
                "proxy.service": ["/etc/proxy/main", "/etc/proxy/site"],
            },
        )

    def adapter(self, manifest):
        files = Files(self.root, (os.getuid(), os.getgid()))
        return GroupAdapter(copy.deepcopy(manifest), files, self.host)

    def deploy(self, manifest):
        """The phases of one deployment; False when the group is not ready."""
        if not self.adapter(manifest).preflight():
            return False

        self.adapter(manifest).withdraw_undeclared()
        if manifest["units"]:
            self.adapter(manifest).converge()

        return True

    def uninstall(self, manifest):
        self.adapter(manifest).purge_check()
        self.adapter(manifest).purge()

    def native_state(self):
        """What the host runs and holds, without the records of Nacre."""
        etc = self.root / "etc"
        return {
            "files": {
                str(p.relative_to(etc)): p.read_text()
                for p in etc.rglob("*")
                if p.is_file()
            },
            "running": copy.deepcopy(self.host.running),
            "loaded": dict(self.host.loaded),
            "enabled": set(self.host.enabled),
            "serve": dict(self.host.serve),
            "pending": sorted(p.name for p in (self.root / STATE).glob("*.pending")),
        }


class Harness(unittest.TestCase):
    def setUp(self):
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.enterContext(patch("engine.group.time.sleep"))
        self.machine = self.new_machine()
        self.host = self.machine.host

    def new_machine(self):
        return Machine(Path(self.enterContext(tempfile.TemporaryDirectory())))

    def path(self, name):
        return self.machine.root / name


class GroupTests(Harness):
    def assert_stops(self, manifest, message):
        """A deployment stops with `message` before it changes the host."""
        before = self.machine.native_state()
        with self.assertRaisesRegex(Conflict, message):
            self.machine.deploy(manifest)
        self.assertEqual(self.machine.native_state(), before)

    def test_absent_selector_means_not_ready_only_before_the_first_deployment(self):
        self.path("opt/demo/current").unlink()
        before = self.machine.native_state()
        self.assertFalse(self.machine.deploy(group()))
        self.assertEqual(self.machine.native_state(), before)
        self.path("opt/demo/current").symlink_to("revisions/one")
        self.machine.deploy(group())
        self.path("opt/demo/current").unlink()
        self.assert_stops(group(), "selector /opt/demo/current is missing")

    def test_wrong_assets_stop_the_preflight(self):
        def selector():
            self.path("opt/demo/current").unlink()
            self.path("opt/demo/current").symlink_to("revisions/two")

        cases = {
            "selector": selector,
            "missing file": lambda: self.path("opt/demo/revisions/one/server").unlink(),
            "text": lambda: self.path("opt/demo/revisions/one/build").write_text("two"),
            "stamped file": lambda: self.path("var/lib/demo/model").write_text(
                "other model"
            ),
            "receipt mode": lambda: self.path("var/lib/demo/model.receipt").chmod(
                0o666
            ),
        }
        for case, damage in cases.items():
            with self.subTest(case=case):
                self.machine = self.new_machine()
                self.host = self.machine.host
                damage()
                self.assert_stops(group(), "prepared")

    def test_changed_configuration_restarts_before_the_checks(self):
        self.machine.deploy(group())
        self.host.calls.clear()
        self.machine.deploy(group("2"))
        restart = self.host.calls.index(("systemctl", "restart", "demo.service"))
        curl = next(i for i, c in enumerate(self.host.calls) if c[0] == "curl")
        self.assertLess(restart, curl)
        self.assertEqual(
            self.host.running["proxy.service"], [None, "main\n", "site 2\n"]
        )

    def test_silent_service_stops_the_run_before_its_route(self):
        self.host.silent.add("http://127.0.0.1:8080/")
        with self.assertRaisesRegex(Conflict, "demo does not answer"):
            self.machine.deploy(group())
        self.assertEqual(self.host.serve, {})

    def test_unmanaged_file_is_replaced_only_when_the_group_names_its_content(self):
        for text, accepted in (
            (None, True),
            ("", True),
            (DEFAULT, True),
            ("main\n", True),
            ("custom\n", False),
        ):
            with self.subTest(text=text):
                self.machine = self.new_machine()
                self.host = self.machine.host
                main = self.path("etc/proxy/main")
                main.unlink() if text is None else main.write_text(text)
                if not accepted:
                    self.assert_stops(group(), "/etc/proxy/main exists")
                    continue

                self.machine.deploy(group())
                self.assertEqual(main.read_text(), "main\n")
                self.machine.deploy(undeclared())
                self.assertEqual(main.read_text() if main.exists() else None, text)

    def test_package_file_that_changed_after_preflight_stops_the_run(self):
        adapter = self.machine.adapter(group())
        preflight = adapter.preflight

        def change_after():
            ready = preflight()
            self.path("etc/proxy/main").write_text("custom\n")
            return ready

        self.host.owners["/etc/proxy/main"] = "proxy"
        with (
            patch.object(adapter, "preflight", change_after),
            self.assertRaisesRegex(Conflict, "changed after preflight"),
        ):
            adapter.converge()
        self.assertEqual(self.host.running, {})

    def test_foreign_serve_route_stops_the_run_and_stays(self):
        self.host.serve[443] = "http://127.0.0.1:9000"
        self.assert_stops(group(), "requires explicit adoption")
        self.host.serve.clear()
        self.machine.deploy(group())
        # A moved port meets a foreign route before the old route goes away.
        self.host.serve[8443] = "http://127.0.0.1:9000"
        moved = group()
        moved["serve"] = [{"port": 10443, "target": TARGET}]
        self.assert_stops(moved, "requires explicit adoption")

    def test_moved_route_replaces_the_recorded_one(self):
        self.machine.deploy(group())
        moved = group()
        moved["serve"] = [{"port": 443, "target": "http://127.0.0.1:9999"}]
        self.machine.deploy(moved)
        self.assertEqual(self.host.serve, {443: "http://127.0.0.1:9999"})

    def test_edited_file_stops_withdrawal_until_the_named_record_is_forgotten(self):
        self.machine.deploy(group())
        self.path("etc/proxy/site").write_text("edited\n")
        record = "demo:file:proxy/site"
        self.assert_stops(undeclared(), f"nacre forget {record}")
        with self.assertRaisesRegex(Conflict, f"nacre forget {record}"):
            self.machine.adapter(group()).purge_check()
        self.machine.adapter({**undeclared(), "forget": record}).forget()
        self.machine.deploy(undeclared())
        self.assertEqual(self.path("etc/proxy/site").read_text(), "edited\n")
        self.assertFalse(self.path("etc/demo/config").exists())

    def test_unreadable_serve_status_keeps_the_route_and_its_record(self):
        self.machine.deploy(group())
        self.host.tailscale_down = True
        self.assert_stops(undeclared(), "nacre forget demo:serve:443")
        self.host.tailscale_down = False
        self.machine.deploy(undeclared())
        self.assertEqual(self.host.serve, {})


def install(machine):
    machine.deploy(group())


def change(machine):
    machine.deploy(group("2"))


def withdraw(machine):
    machine.deploy(undeclared())


def uninstall(machine):
    machine.uninstall(group())


def start_proxy(machine):
    machine.host.enabled.add("proxy.service")
    machine.host.systemctl("start", "proxy.service")


class InterruptedTests(Harness):
    """A run that stops at any point reaches the same state on the next run."""

    def interrupted(self, action, stop_at):
        """Run `action`, and stop before event `stop_at`; True if it stopped.

        An event is each native change and each replaced or removed file, with
        the moment after it. The gap between the settled hashes and the restart
        that follows is no event: a stop there loses the restart.
        """
        events = 0
        restarting = False

        def event():
            nonlocal events
            events += not restarting
            if events == stop_at and not restarting:
                raise Stop

        def around(call):
            def wrapped(*args, **kwargs):
                event()
                result = call(*args, **kwargs)
                event()
                return result

            return wrapped

        run, restart = self.host.run, GroupAdapter.restart_and_settle

        def native(*args, **kwargs):
            nonlocal restarting
            if args[:2] == ("systemctl", "restart"):
                result = run(*args, **kwargs)
                restarting = False
                return result
            return around(run)(*args, **kwargs)

        def settle(adapter, unit):
            nonlocal restarting
            restarting = True
            restart(adapter, unit)

        with (
            patch.object(self.host, "run", native),
            patch.object(GroupAdapter, "restart_and_settle", settle),
            patch("os.replace", around(os.replace)),
            patch("pathlib.Path.unlink", around(Path.unlink)),
        ):
            try:
                action()
            except Stop:
                return True
        return False

    def assert_recovers(self, before, first, last):
        """Stop `first` at each of its events, then run `last` to its end."""
        expected = self.new_machine()
        for action in (*before, first, last):
            action(expected)

        stop_at = 0
        stopped = True
        while stopped:
            stop_at += 1
            with self.subTest(stop_at=stop_at):
                self.machine = machine = self.new_machine()
                self.host = machine.host
                for action in before:
                    action(machine)

                stopped = self.interrupted(lambda m=machine: first(m), stop_at)
                last(machine)
                self.assertEqual(machine.native_state(), expected.native_state())

        self.assertGreater(stop_at, 10)

    def test_install(self):
        self.assert_recovers([], install, install)

    def test_change(self):
        self.assert_recovers([install], change, change)

    def test_withdrawal(self):
        self.assert_recovers([install], withdraw, withdraw)

    def test_withdrawal_beside_a_proxy_that_ran_before(self):
        self.assert_recovers([start_proxy, install], withdraw, withdraw)

    def test_uninstall(self):
        self.assert_recovers([install], uninstall, uninstall)

    def test_withdrawal_after_an_interrupted_change(self):
        self.assert_recovers([install], change, withdraw)

    def test_uninstall_after_an_interrupted_change(self):
        self.assert_recovers([install], change, uninstall)


if __name__ == "__main__":
    unittest.main()
