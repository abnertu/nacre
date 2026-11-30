# pyright: standard
"""Stable adapter contracts, using temporary paths and a fake native runner."""

import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

from nix_adapter import (
    Conflict,
    FakeNative,
    FakeProcess,
    Files,
)

RUNTIME_PATH = Path(__file__).resolve().parents[1] / "runtime.py"
sys.path.insert(0, str(RUNTIME_PATH.parent))
spec = importlib.util.spec_from_file_location("runtime", RUNTIME_PATH)
assert spec is not None and spec.loader is not None
runtime = importlib.util.module_from_spec(spec)
sys.modules["runtime"] = runtime
spec.loader.exec_module(runtime)
System = runtime.System
firewall = sys.modules["firewall"]


class Fake(FakeNative):
    def __init__(self, files):
        super().__init__()
        self.files = files
        self.fail: tuple[str, ...] | None = None
        self.locales = ["C", "en_US.utf8", "zh_TW.utf8"]
        self.zone = "UTC"
        self.local_rtc = "no"
        self.host = {"--static": "old", "--transient": "old"}
        self.units = {}
        self.active = True
        self.rules = {("7777", "tcp", False), ("7777", "tcp", True)}
        self.kernel = set(self.rules)
        self.policy_ok = True
        self.logging = "low"
        self.profiles = "skip"
        self.forwarding = True
        self.disks = [
            {"name": "vda", "type": "disk", "disc-max": 4096, "mountpoints": ["/"]}
        ]
        self.links = ["wlan0", "eth0"]
        self.uuid = "0f6a3c1e-0000-4000-8000-000000000001"
        self.connection = {
            "connection.type": "802-11-wireless",
            "802-11-wireless.mode": "ap",
            "802-11-wireless-security.key-mgmt": "wpa-psk",
            "connection.interface-name": "",
            "connection.autoconnect": "yes",
            "802-11-wireless.ssid": "old",
            "802-11-wireless.band": "bg",
            "802-11-wireless.channel": "1",
            "ipv4.method": "shared",
            "ipv4.addresses": "--",
            "ipv4.shared-dhcp-range": "--",
            "ipv4.shared-dhcp-lease-time": "0 (default)",
            "ipv6.method": "shared",
        }
        self.device_uuid = ""
        # Hotspot rules: ufw command -> the kernel rule it loads.
        self.hotspot_rules = {}
        self.added = []
        self.hotspot_kernel = set()
        self.up = set()
        # Whether NetworkManager lists the hotspot connection.
        self.listed = True
        self.radio_follows = True
        self.radio = None
        # Local ports of established inbound TCP connections: ss -Htn.
        self.established: list[str] = []
        # Listening ports for ss -Htln; None means the established ones.
        self.listening: list[str] | None = None

    def unit(self, name):
        return self.units.setdefault(
            name,
            {
                "LoadState": "loaded",
                "ActiveState": "inactive",
                "UnitFileState": "disabled",
            },
        )

    def run(self, *args, check=True, **kwargs):
        self.calls.append(args)
        if self.fail and args[: len(self.fail)] == self.fail:
            raise Conflict("injected native failure")
        cmd, *rest = args
        handler = {
            "systemctl": self.systemctl,
            "timedatectl": self.timedatectl,
            "hostnamectl": self.hostnamectl,
            "locale": lambda _: (0, "\n".join(self.locales)),
            "locale-gen": self.locale_gen,
            "systemd-tmpfiles": lambda _: (0, ""),
            "journalctl": lambda _: (0, ""),
            "nmcli": lambda rest: (0, self.nmcli(rest)),
            "iw": self.iw,
            "ip": self.ip,
            "lsblk": lambda _: (0, json.dumps({"blockdevices": self.disks})),
            "ufw": self.ufw,
            "ss": self.ss,
            "iptables": lambda rest: self.iptables(rest, v6=False),
            "ip6tables": lambda rest: self.iptables(rest, v6=True),
        }.get(cmd)
        if handler is None:
            raise AssertionError(args)
        code, out = handler(rest)
        if code and check:
            raise Conflict("fake native failed")
        return FakeProcess(stdout=out, returncode=code)

    def systemctl(self, rest):
        verb = rest[0]
        if verb == "show":
            return 0, "\n".join(f"{k}={v}" for k, v in self.unit(rest[1]).items())
        if verb == "enable":
            self.unit(rest[1])["UnitFileState"] = "enabled"
        elif verb in ("start", "restart"):
            self.unit(rest[1])["ActiveState"] = "active"
        elif verb not in ("list-timers", "daemon-reload", "try-restart"):
            raise AssertionError(rest)
        return 0, ""

    def timedatectl(self, rest):
        if rest[0] == "set-timezone":
            # timedated changes nothing when the zone already matches; a
            # missing /etc/localtime already reads as UTC.
            if rest[1] != self.zone:
                self.zone = rest[1]
                path = self.files.path("/etc/localtime", symlink_leaf=True)
                path.unlink(missing_ok=True)
                path.symlink_to("/usr/share/zoneinfo/" + self.zone)
            return 0, ""
        if "--value" in rest:
            return 0, "no\n"
        return 0, f"Timezone={self.zone}\nLocalRTC={self.local_rtc}\n"

    def hostnamectl(self, rest):
        if len(rest) == 1:
            return 0, self.host[rest[0]]
        self.host[rest[0]] = rest[-1]
        if rest[0] == "--static":
            self.files.write("/etc/hostname", rest[-1] + "\n")
        return 0, ""

    def locale_gen(self, _):
        self.locales = ["en_US.utf8", "zh_TW.utf8", "C"]
        return 0, ""

    def iw(self, _):
        if not self.radio:
            return 0, ""
        return 0, f"\tssid {self.radio[0]}\n\tchannel {self.radio[1]} (2412 MHz)\n"

    def ip(self, rest):
        if rest[:3] == ["-j", "link", "show"]:
            return 0, json.dumps([{"ifname": name} for name in self.links])
        info = [{"local": self.radio[2], "prefixlen": 24}] if self.radio else []
        return 0, json.dumps([{"addr_info": info}])

    def ufw(self, rest):
        if rest[:2] == ["status", "verbose"]:
            return 0, self.ufw_status()
        if rest[:2] == ["show", "added"]:
            out = "Added user rules (see 'ufw status' for running firewall):\n"
            return 0, out + "".join(
                "ufw " + " ".join(rule) + "\n" for rule in self.added
            )
        if "delete" in rest[:2]:
            return self.ufw_delete(list(rest))
        if "on" in rest:
            self.added.append(list(rest))
            self.hotspot_kernel.add(self.hotspot_rules[tuple(rest)])
        elif rest[0] == "allow":
            port, protocol = rest[-1].split("/")
            for v6 in (False, True):
                self.rules.add((port, protocol, v6))
            self.kernel = set(self.rules)
        elif rest[0] == "logging":
            self.logging = rest[1]
        elif rest[0] == "app":
            self.profiles = rest[-1]
        elif rest[0] in ("--force", "reload"):
            self.active = True
            self.policy_ok = True
            self.kernel = set(self.rules)
            self.hotspot_kernel = {self.hotspot_rules[tuple(r)] for r in self.added}
        else:
            raise AssertionError(rest)
        return 0, ""

    def ss(self, rest):
        if rest[0] == "-Htln":
            ports = self.listening if self.listening is not None else self.established
            return 0, "".join(
                f"LISTEN 0 128 0.0.0.0:{port} 0.0.0.0:*\n" for port in ports
            )
        return 0, "".join(
            f"0 0 10.0.0.2:{port} 10.0.0.9:51000\n" for port in self.established
        )

    def ufw_delete(self, rest):
        # Real UFW deletes a route rule only as `ufw route delete ...`.
        if rest[:2] == ["delete", "route"]:
            raise AssertionError("ufw: Invalid syntax")
        command = ["route", *rest[2:]] if rest[0] == "route" else rest[1:]
        if "on" in command:
            self.added.remove(command)
            self.hotspot_kernel.discard(self.hotspot_rules[tuple(command)])
        else:
            port, protocol = command[-1].split("/")
            self.rules -= {(port, protocol, v6) for v6 in (False, True)}
            self.kernel = set(self.rules)
        return 0, ""

    def ufw_status(self):
        if not self.active:
            return "Status: inactive\n"
        logging = "off" if self.logging == "off" else f"on ({self.logging})"
        out = (
            f"Status: active\nLogging: {logging}\n"
            f"Default: deny (incoming), allow (outgoing), {'deny' if self.forwarding else 'disabled'} (routed)\n"
            f"New profiles: {self.profiles}\n\nTo Action From\n-- ------ ----\n"
        )
        for port, protocol, v6 in sorted(self.rules):
            suffix = " (v6)" if v6 else ""
            out += f"{port}/{protocol}{suffix}    ALLOW IN    Anywhere{suffix}\n"
        return out

    def iptables(self, rest, *, v6):
        if "-i" in rest:
            return (0 if tuple(rest[3:]) in self.hotspot_kernel else 1), ""
        if "-S" in rest:
            chain = rest[-1]
            policy = "ACCEPT" if chain == "OUTPUT" or not self.policy_ok else "DROP"
            return 0, f"-P {chain} {policy}\n"
        port = rest[rest.index("--dports" if "--dports" in rest else "--dport") + 1]
        protocol = rest[rest.index("-p") + 1]
        return (0 if (port, protocol, v6) in self.kernel else 1), ""

    def nmcli(self, rest):
        if "UUID,NAME" in rest:
            return f"{self.uuid}:hotspot\n" if self.listed else ""
        if rest[:3] == ["-g", "GENERAL.CON-UUID", "device"]:
            return self.device_uuid
        if rest[:3] == ["--escape", "no", "-g"]:
            return self.connection[rest[3]] + "\n"
        if rest[-1] == "--active":
            return "".join(uuid + "\n" for uuid in self.up)
        if rest[:2] in (["connection", "modify"], ["connection", "down"]):
            return self.nmcli_change(rest)
        if rest[:2] == ["connection", "up"]:
            self.up.add(self.uuid)
            if self.radio_follows:
                c = self.connection
                self.radio = (
                    c["802-11-wireless.ssid"],
                    c["802-11-wireless.channel"],
                    c["ipv4.addresses"].split("/")[0],
                )
            return ""
        raise AssertionError(rest)

    def nmcli_change(self, rest):
        if rest[1] == "down":
            self.up.discard(rest[-1])
        else:
            pairs = rest[4:]
            self.connection.update(zip(pairs[::2], pairs[1::2], strict=True))
        return ""


class SystemTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.files = Files(
            self.root,
            (os.getuid(), os.getgid()),
            pending_template="/var/lib/nix-config/arch/system-{action}.pending",
        )
        self.native = Fake(self.files)
        # A manifest with every setting unmanaged; tests enable what they cover.
        self.d: dict[str, Any] = {
            key: None
            for key in (
                "locale",
                "timeZone",
                "hostname",
                "console",
                "timeSync",
                "journal",
                "power",
                "trim",
                "firewall",
                "hotspot",
            )
        } | {"files": {}, "trimDropin": "[Timer]\nPersistent=false\n", "paths": {}}
        self.system = System(self.d, self.files, self.native)
        self.output = io.StringIO()
        self.enterContext(contextlib.redirect_stdout(self.output))

    def write(self, path, text):
        self.files.write(path, text)

    def test_entrypoint_never_writes_bytecode_beside_its_source(self):
        # Root ignores store permissions; bytecode there corrupts the store path.
        with tempfile.TemporaryDirectory() as directory:
            modules = sorted(path.name for path in RUNTIME_PATH.parent.glob("*.py"))
            for name in modules:
                shutil.copy(RUNTIME_PATH.with_name(name), directory)
            env = {
                k: v for k, v in os.environ.items() if k != "PYTHONDONTWRITEBYTECODE"
            }
            subprocess.run(
                [sys.executable, str(Path(directory) / "adapter.py")],
                env=env,
                capture_output=True,
            )
            self.assertEqual(sorted(os.listdir(directory)), modules)

    def test_verbose_reaches_the_firewall_runner_through_the_entry_point(self):
        adapter_spec = importlib.util.spec_from_file_location(
            "system_adapter", RUNTIME_PATH.with_name("adapter.py")
        )
        assert adapter_spec is not None and adapter_spec.loader is not None
        adapter = importlib.util.module_from_spec(adapter_spec)
        adapter_spec.loader.exec_module(adapter)
        manifest = self.root / "manifest.json"
        manifest.write_text(json.dumps(self.d))
        built: list[Any] = []

        def build(desired, *, context):
            # The real factory and context; only the root is the test's.
            system = System(desired, self.files, context=context)
            built.append(system)
            return system

        def no_native_command(*args, **kwargs):
            raise AssertionError(f"a test reached a native command: {args[0]}")

        with (
            patch.object(adapter.runtime, "System", build),
            patch.object(os, "geteuid", return_value=0),
            patch("subprocess.run", no_native_command),
        ):
            for flags, verbose in (([], False), (["--verbose"], True)):
                with patch.object(
                    sys, "argv", ["adapter", str(manifest), "plan", *flags]
                ):
                    self.assertEqual(adapter.main(), 0)
                self.assertIs(built[-1].native.verbose, verbose)
        # The firewall runs its kernel checks on the adapter's runner.
        self.firewall()
        system = System(self.d, self.files, context=built[-1].context)
        system.native = self.native
        runtime.Firewall(system).kernel_drift([])
        self.assertTrue(any(call[0] == "iptables" for call in self.native.calls))

    def receipt(self):
        path = self.root / "var/lib/nix-config/arch/receipts/system.json"
        return json.loads(path.read_text())["records"] if path.exists() else {}

    def converge(self):
        System(self.d, self.files, self.native).converge()

    def test_withdrawn_dropins_go_away_and_their_services_reload(self):
        self.native.unit("systemd-journald.service")["ActiveState"] = "active"
        self.native.unit("systemd-timesyncd.service")["UnitFileState"] = "enabled"
        self.d["timeSync"] = {"provider": "systemd-timesyncd", "servers": []}
        self.d["files"] = {
            "journald": "[Journal]\nStorage=volatile\n",
            "timesyncd": "[Time]\n",
            "logind": "[Login]\nHandlePowerKey=ignore\n",
        }
        self.d["power"] = {"powerKey": "ignore", "lidSwitch": None}
        self.write("/proc/sys/kernel/random/boot_id", "boot-1\n")
        self.converge()
        self.assertEqual(
            set(self.receipt()),
            {"dropin:journald", "dropin:timesyncd", "dropin:logind"},
        )
        self.d.update(files={}, timeSync=None, power=None)
        self.native.calls.clear()
        self.converge()
        for name in ("journald", "timesyncd", "logind"):
            self.assertFalse(
                (self.root / f"etc/systemd/{name}.conf.d/60-nix-config.conf").exists()
            )
        self.assertIn(("systemctl", "daemon-reload"), self.native.calls)
        self.assertIn(
            ("systemctl", "try-restart", "systemd-journald.service"), self.native.calls
        )
        self.assertIn(
            ("systemctl", "try-restart", "systemd-timesyncd.service"), self.native.calls
        )
        self.assertIn(
            "logind settings apply after the next boot", self.output.getvalue()
        )
        self.assertEqual(self.receipt(), {})

    def test_withdrawn_trim_dropin_goes_away_and_the_timer_restarts(self):
        self.d["trim"] = {"enable": True}
        self.converge()
        self.d["trim"] = None
        self.native.calls.clear()
        self.converge()
        self.assertFalse(
            (
                self.root / "etc/systemd/system/fstrim.timer.d/60-nix-config.conf"
            ).exists()
        )
        self.assertIn(("systemctl", "try-restart", "fstrim.timer"), self.native.calls)

    def test_edited_withdrawn_dropin_stops_preflight_and_names_forget(self):
        self.d["files"] = {"journald": "[Journal]\nStorage=volatile\n"}
        self.converge()
        dropin = "/etc/systemd/journald.conf.d/60-nix-config.conf"
        self.write(dropin, "[Journal]\nStorage=auto\n")
        self.d["files"] = {}
        with self.assertRaisesRegex(Conflict, "nacre forget dropin:journald"):
            System(self.d, self.files, self.native).preflight()
        self.assertTrue(self.files.path(dropin).exists())

    def test_forget_drops_one_system_record(self):
        self.d["files"] = {"journald": "[Journal]\nStorage=volatile\n"}
        self.converge()
        request = dict(self.d, forget="dropin:journald")
        System(request, self.files, self.native).forget()
        self.assertEqual(self.receipt(), {})
        for record in ("dropin:missing", "nonsense"):
            with self.subTest(record), self.assertRaises(Conflict):
                System(dict(self.d, forget=record), self.files, self.native).forget()

    def test_plan_names_withdrawn_dropins(self):
        self.d["files"] = {"journald": "[Journal]\nStorage=volatile\n"}
        self.converge()
        self.d["files"] = {}
        lines = [
            f"{c.kind} {c.text}" for c in System(self.d, self.files, self.native).plan()
        ]
        self.assertIn(
            "~ /etc/systemd/journald.conf.d/60-nix-config.conf (withdrawn, remove)",
            lines,
        )

    def test_withdrawn_locale_restores_locale_conf_and_drops_the_block(self):
        self.locale()
        self.converge()
        self.assertIn("nix-config locales", self.files.read("/etc/locale.gen"))
        self.d["locale"] = None
        self.native.calls.clear()
        self.converge()
        self.assertEqual(
            self.files.read("/etc/locale.conf"),
            "# operator\nLANG=old\nLC_TIME=zh_TW.UTF-8\n",
        )
        self.assertEqual(
            self.files.read("/etc/locale.gen"),
            "# operator\nen_US.UTF-8 UTF-8  \nde_DE.UTF-8 UTF-8\n",
        )
        self.assertIn(("locale-gen",), self.native.calls)
        self.assertEqual(self.receipt(), {})

    def test_interrupted_locale_write_keeps_the_original(self):
        self.locale()
        self.converge()
        records = self.root / "var/lib/nix-config/arch/receipts/system.json"
        data = json.loads(records.read_text())
        del data["records"]["locale:conf"]  # A crash before the record.
        records.write_text(json.dumps(data))
        self.converge()
        self.d["locale"] = None
        self.converge()
        self.assertIn("LANG=old", self.files.read("/etc/locale.conf"))

    def test_interrupted_hostname_change_is_not_drift(self):
        self.d["hostname"] = "fixture"
        self.native.fail = ("hostnamectl", "--static", "set-hostname")
        with self.assertRaises(Conflict):
            self.converge()
        self.native.fail = None
        self.d["hostname"] = None
        self.converge()
        self.assertEqual(self.native.host["--static"], "old")
        self.assertEqual(self.receipt(), {})

    def test_withdrawn_locale_removes_a_locale_conf_that_nacre_created(self):
        self.locale()
        self.files.path("/etc/locale.conf").unlink()
        self.converge()
        self.d["locale"] = None
        self.converge()
        self.assertFalse(self.files.path("/etc/locale.conf").exists())

    def test_withdrawn_console_restores_vconsole_conf(self):
        self.d["console"] = {"keymap": "us", "font": None}
        self.write("/etc/vconsole.conf", "KEYMAP=de\nFONT=keep\n")
        self.write("/usr/share/kbd/keymaps/us.map.gz", "fixture")
        self.converge()
        self.d["console"] = None
        self.converge()
        self.assertEqual(
            self.files.read("/etc/vconsole.conf"), "KEYMAP=de\nFONT=keep\n"
        )

    def test_withdrawn_time_zone_and_hostname_return_to_their_originals(self):
        self.timezone()
        self.write("/usr/share/zoneinfo/Europe/Paris", "fixture")
        self.native.timedatectl(["set-timezone", "Europe/Paris"])
        self.d["hostname"] = "fixture"
        self.converge()
        self.assertEqual(
            (self.native.zone, self.native.host["--static"]), ("Asia/Taipei", "fixture")
        )
        self.d.update(timeZone=None, hostname=None)
        self.converge()
        self.assertEqual(self.native.zone, "Europe/Paris")
        self.assertEqual(self.native.host, {"--static": "old", "--transient": "old"})
        self.assertEqual(self.receipt(), {})

    def test_withdrawn_time_zone_without_an_original_removes_localtime(self):
        self.timezone()
        self.converge()
        self.d["timeZone"] = None
        self.converge()
        localtime = self.files.path("/etc/localtime", symlink_leaf=True)
        self.assertFalse(localtime.is_symlink() or localtime.exists())

    def test_changed_withdrawn_values_stop_preflight_and_name_forget(self):
        self.timezone()
        self.d["hostname"] = "fixture"
        self.write("/usr/share/zoneinfo/Europe/Paris", "fixture")
        self.converge()
        self.native.host["--static"] = "renamed"
        self.native.timedatectl(["set-timezone", "Europe/Paris"])
        self.d.update(timeZone=None, hostname=None)
        with self.assertRaisesRegex(
            Conflict, "nacre forget (timezone:zone|hostname:static)"
        ):
            System(self.d, self.files, self.native).preflight()
        System(dict(self.d, forget="hostname:static"), self.files, self.native).forget()
        System(dict(self.d, forget="timezone:zone"), self.files, self.native).forget()
        self.converge()
        self.assertEqual(self.native.host["--static"], "renamed")

    def test_purge_removes_owned_dropins_and_keeps_system_values(self):
        names = ("timesyncd", "journald", "logind")
        self.write("/etc/locale.conf", "LANG=en_US.UTF-8\n")
        self.write("/proc/sys/kernel/random/boot_id", "boot-1\n")
        self.d.update(
            files={name: "[X]\n" for name in names},
            trim={"enable": True},
            timeSync={"provider": "systemd-timesyncd", "servers": []},
            power={"powerKey": "ignore", "lidSwitch": None},
        )
        self.converge()
        self.native.calls.clear()
        System(self.d, self.files, self.native).purge()
        for name in names:
            self.assertFalse(
                (self.root / f"etc/systemd/{name}.conf.d/60-nix-config.conf").exists()
            )
        self.assertFalse(
            (
                self.root / "etc/systemd/system/fstrim.timer.d/60-nix-config.conf"
            ).exists()
        )
        self.assertEqual(
            (self.root / "etc/locale.conf").read_text(), "LANG=en_US.UTF-8\n"
        )
        restarted = [
            call[2]
            for call in self.native.calls
            if call[:2] == ("systemctl", "try-restart")
        ]
        self.assertCountEqual(
            restarted,
            ["systemd-timesyncd.service", "systemd-journald.service", "fstrim.timer"],
        )

    def test_unmanaged_does_nothing(self):
        self.system.converge()
        self.assertEqual(self.native.calls, [])
        self.assertEqual(list(self.root.iterdir()), [])

    def locale(self):
        self.d["locale"] = {
            "generated": ["en_US.UTF-8", "zh_TW.UTF-8"],
            "lang": "en_US.UTF-8",
        }
        self.write(
            "/etc/locale.gen", "# operator\nen_US.UTF-8 UTF-8  \nde_DE.UTF-8 UTF-8\n"
        )
        self.write("/etc/locale.conf", "# operator\nLANG=old\nLC_TIME=zh_TW.UTF-8\n")

    def test_locale_preserves_unowned_and_repeat_does_not_generate(self):
        self.locale()
        self.system.converge()
        self.assertIn("de_DE.UTF-8 UTF-8", self.files.read("/etc/locale.gen"))
        self.assertIn("LC_TIME=zh_TW.UTF-8", self.files.read("/etc/locale.conf"))
        before = self.files.path("/etc/locale.gen").stat()
        self.native.calls.clear()
        self.system.converge()
        self.assertNotIn(("locale-gen",), self.native.calls)
        self.assertEqual(
            before.st_ino, self.files.path("/etc/locale.gen").stat().st_ino
        )

    def test_locale_failure_does_not_publish_lang_and_retries(self):
        self.locale()
        self.native.fail = ("locale-gen",)
        with self.assertRaises(Conflict):
            self.system.converge()
        self.assertIn("LANG=old", self.files.read("/etc/locale.conf"))
        self.assertTrue(self.files.pending("locale"))
        self.native.fail = None
        self.system.converge()
        self.assertFalse(self.files.pending("locale"))

    def test_locale_runtime_drift_and_metadata_repair(self):
        self.locale()
        self.system.converge()
        self.native.calls.clear()
        self.native.locales = ["C"]
        self.files.path("/etc/locale.conf").chmod(0o600)
        self.system.converge()
        self.assertIn(("locale-gen",), self.native.calls)
        self.assertEqual(
            self.files.path("/etc/locale.conf").stat().st_mode & 0o777, 0o644
        )

    def test_preflight_conflict_before_any_write(self):
        self.locale()
        self.d["files"] = {"journald": "[Journal]\nStorage=volatile\n"}
        self.write(
            "/etc/systemd/journald.conf.d/operator.conf",
            "[Journal]\nStorage=persistent\n",
        )
        original = self.files.read("/etc/locale.gen")
        with self.assertRaises(Conflict):
            self.system.converge()
        self.assertEqual(self.files.read("/etc/locale.gen"), original)
        self.assertFalse(self.files.pending("locale"))

    def test_symlink_ancestor_and_leaf_are_rejected(self):
        self.locale()
        self.files.path("/etc/locale.conf").unlink()
        self.files.path("/etc/locale.conf").symlink_to("/dev/null")
        with self.assertRaises(Conflict):
            self.system.converge()
        (self.root / "var").symlink_to("/tmp")
        with self.assertRaises(Conflict):
            self.files.mark("locale")

    def timezone(self):
        self.d["timeZone"] = "Asia/Taipei"
        self.write("/usr/share/zoneinfo/Asia/Taipei", "fixture")
        (self.root / "etc").mkdir(exist_ok=True)

    def test_timezone_and_hostname_repeat_and_drift(self):
        self.timezone()
        self.d["hostname"] = "fixture"
        self.system.converge()
        self.native.calls.clear()
        self.system.converge()
        self.assertFalse(
            any(
                "set-timezone" in call or "set-hostname" in call
                for call in self.native.calls
            )
        )
        self.native.host["--transient"] = "drift"
        self.system.converge()
        self.assertEqual(self.native.host["--transient"], "fixture")

    def test_timezone_rejects_regular_file_local_rtc_and_missing_zone(self):
        self.timezone()
        self.write("/etc/localtime", "unowned")
        with self.assertRaises(Conflict):
            self.system.converge()
        self.files.path("/etc/localtime").unlink()
        self.native.local_rtc = "yes"
        with self.assertRaises(Conflict):
            self.system.converge()
        self.native.local_rtc = "no"
        self.files.path("/usr/share/zoneinfo/Asia/Taipei").unlink()
        with self.assertRaises(Conflict):
            self.system.converge()

    def test_utc_without_localtime_converges(self):
        self.d["timeZone"] = "UTC"
        self.write("/usr/share/zoneinfo/UTC", "fixture")
        (self.root / "etc").mkdir(exist_ok=True)
        self.system.converge()
        self.assertEqual(
            os.readlink(self.files.path("/etc/localtime", symlink_leaf=True)),
            "../usr/share/zoneinfo/UTC",
        )
        self.native.calls.clear()
        self.system.converge()
        self.assertFalse(any("set-timezone" in call for call in self.native.calls))

    def test_timezone_failure_retains_marker(self):
        self.timezone()
        self.native.fail = ("timedatectl", "set-timezone")
        with self.assertRaises(Conflict):
            self.system.converge()
        self.assertTrue(self.files.pending("timezone"))
        self.native.fail = None
        self.system.converge()
        self.assertFalse(self.files.pending("timezone"))

    def timesync(self):
        self.d["timeSync"] = {"provider": "systemd-timesyncd", "servers": []}
        self.d["files"] = {"timesyncd": "[Time]\n"}

    def test_timesync_offline_repeat_and_runtime_drift(self):
        self.timesync()
        self.system.converge()
        self.assertIn("waiting for network synchronization", self.output.getvalue())
        self.native.calls.clear()
        self.system.converge()
        self.assertFalse(
            any(
                call[1] in ("start", "restart", "enable")
                for call in self.native.calls
                if call[0] == "systemctl"
            )
        )
        self.native.unit("systemd-timesyncd.service")["ActiveState"] = "inactive"
        self.system.converge()
        self.assertEqual(
            self.native.unit("systemd-timesyncd.service")["ActiveState"], "active"
        )

    def test_timesync_conflict_and_failed_restart(self):
        self.timesync()
        self.native.unit("chronyd.service")["ActiveState"] = "active"
        with self.assertRaises(Conflict):
            self.system.converge()
        self.native.unit("chronyd.service")["ActiveState"] = "inactive"
        self.native.fail = ("systemctl", "restart")
        with self.assertRaises(Conflict):
            self.system.converge()
        self.assertTrue(self.files.pending("timesyncd"))
        self.native.fail = None
        self.system.converge()
        self.assertFalse(self.files.pending("timesyncd"))

    def test_journal_flush_failure_retries_without_vacuum(self):
        self.d["journal"] = {"storage": "persistent"}
        self.d["files"] = {"journald": "[Journal]\nStorage=persistent\n"}
        self.native.fail = ("journalctl", "--flush")
        with self.assertRaises(Conflict):
            self.system.converge()
        self.assertTrue(self.files.pending("journald"))
        self.native.fail = None
        self.system.converge()
        self.assertFalse(self.files.pending("journald"))
        self.native.calls.clear()
        self.system.converge()
        self.assertNotIn(
            ("systemctl", "restart", "systemd-journald.service"), self.native.calls
        )

    def test_console_preserves_font_and_never_changes_live_tty(self):
        self.d["console"] = {"keymap": "us", "font": None}
        self.write("/etc/vconsole.conf", "FONT=keep\n")
        self.write("/usr/share/kbd/keymaps/us.map.gz", "fixture")
        self.system.converge()
        self.assertIn("FONT=keep", self.files.read("/etc/vconsole.conf"))
        self.assertEqual(self.native.calls, [])

    def test_power_waits_for_boot_and_never_restarts_logind(self):
        self.d["power"] = {"powerKey": "ignore", "lidSwitch": None}
        self.d["files"] = {"logind": "[Login]\nHandlePowerKey=ignore\n"}
        self.write("/proc/sys/kernel/random/boot_id", "boot-one\n")
        self.system.converge()
        self.assertTrue(self.files.pending("power"))
        self.system.converge()
        self.assertTrue(self.files.pending("power"))
        self.write("/proc/sys/kernel/random/boot_id", "boot-two\n")
        self.system.converge()
        self.assertFalse(self.files.pending("power"))
        self.assertEqual(self.native.calls, [])

    def test_trim_timer_only_and_encryption_gate(self):
        self.d["trim"] = {"enable": True}
        self.d["trimDropin"] = "[Timer]\nPersistent=false\n"
        self.native.disks[0]["type"] = "crypt"
        with self.assertRaises(Conflict):
            self.system.converge()
        self.native.disks[0]["type"] = "disk"
        self.system.converge()
        self.assertIn(("systemctl", "restart", "fstrim.timer"), self.native.calls)
        self.assertFalse(any(call[0] == "fstrim" for call in self.native.calls))

    def hotspot(self):
        self.d["hotspot"] = {
            "connection": "hotspot",
            "interface": "wlan0",
            "uplink": "eth0",
            "ssid": "nix",
            "band": "bg",
            "channel": 6,
            "address": "192.0.2.1/24",
            "autoconnect": True,
            "ipv6": "shared",
        }
        self.native.unit("NetworkManager.service")
        self.native.hotspot_rules = {
            tuple(command): tuple(kernel)
            for command, kernel in firewall.hotspot_firewall_rules(
                "wlan0", "eth0", "192.0.2.1/24"
            )
        }

    def nmcli_writes(self):
        return [
            call
            for call in self.native.calls
            if call[:1] == ("nmcli",) and call[1] == "connection" and call[2] != "show"
        ]

    def test_withdrawn_hotspot_gets_its_properties_back_and_goes_down(self):
        self.hotspot()
        before = dict(self.native.connection)
        self.converge()
        self.assertIn(self.native.uuid, self.native.up)
        self.d["hotspot"] = None
        self.converge()
        for field in (
            "802-11-wireless.ssid",
            "802-11-wireless.channel",
            "connection.interface-name",
        ):
            self.assertEqual(self.native.connection[field], before[field], field)
        self.assertNotIn(self.native.uuid, self.native.up)
        self.assertEqual(self.receipt(), {})

    def test_hotspot_that_was_up_before_nacre_stays_up(self):
        self.hotspot()
        self.native.up.add(self.native.uuid)
        self.converge()
        self.d["hotspot"] = None
        self.converge()
        self.assertIn(self.native.uuid, self.native.up)

    def test_purge_restores_the_hotspot_and_settings_but_keeps_ufw(self):
        self.firewall()
        self.hotspot()
        before = dict(self.native.connection)
        self.timezone()
        self.converge()
        self.native.calls.clear()
        System(self.d, self.files, self.native).purge()
        self.assertEqual(
            self.native.connection["802-11-wireless.ssid"],
            before["802-11-wireless.ssid"],
        )
        self.assertTrue(self.native.added)
        self.assertEqual(self.ufw_calls("delete") + self.ufw_calls("route"), [])
        localtime = self.files.path("/etc/localtime", symlink_leaf=True)
        self.assertFalse(localtime.is_symlink())
        self.assertEqual(self.receipt(), {})

    def test_changed_withdrawn_hotspot_stops_and_names_forget(self):
        self.hotspot()
        self.converge()
        self.native.connection["802-11-wireless.ssid"] = "renamed"
        self.d["hotspot"] = None
        with self.assertRaisesRegex(Conflict, "nacre forget hotspot:hotspot"):
            self.converge()
        self.assertEqual(self.native.connection["802-11-wireless.ssid"], "renamed")

    def test_hotspot_adopts_changed_properties_and_repeat_is_quiet(self):
        self.hotspot()
        self.system.converge()
        modify, up = self.nmcli_writes()
        self.assertEqual(modify[:4], ("nmcli", "connection", "modify", "uuid"))
        changed = dict(zip(modify[5::2], modify[6::2], strict=True))
        self.assertEqual(changed["802-11-wireless.ssid"], "nix")
        self.assertNotIn("ipv4.method", changed)
        self.assertEqual(up[-2:], ("ifname", "wlan0"))
        self.assertFalse(self.files.pending("hotspot"))
        self.native.calls.clear()
        self.system.converge()
        self.assertEqual(self.nmcli_writes(), [])

    def test_hotspot_preflight_refuses_before_any_change(self):
        self.hotspot()
        cases = [
            ("links", ["wlan0"]),
            ("device_uuid", "another-connection"),
        ]
        for field, value in cases:
            with self.subTest(field):
                saved = getattr(self.native, field)
                setattr(self.native, field, value)
                with self.assertRaises(Conflict):
                    self.system.converge()
                self.assertEqual(self.nmcli_writes(), [])
                setattr(self.native, field, saved)
        self.native.connection["802-11-wireless.mode"] = "infrastructure"
        with self.assertRaises(Conflict):
            self.system.converge()
        self.assertEqual(self.nmcli_writes(), [])

    def test_missing_hotspot_connection_names_the_prepare_command(self):
        self.hotspot()
        self.native.listed = False
        with self.assertRaisesRegex(Conflict, "run `nacre hotspot prepare`"):
            self.system.converge()
        self.assertEqual(self.nmcli_writes(), [])

    def test_hotspot_activation_failure_keeps_marker_and_retries(self):
        self.hotspot()
        self.native.radio_follows = False
        with self.assertRaises(Conflict):
            self.system.converge()
        self.assertTrue(self.files.pending("hotspot"))
        self.native.radio_follows = True
        self.native.calls.clear()
        self.system.converge()
        self.assertEqual([call[2] for call in self.nmcli_writes()], ["up"])
        self.assertFalse(self.files.pending("hotspot"))

    def firewall(self):
        self.d["firewall"] = {
            "logging": "low",
            "rules": [{"protocol": "tcp", "fromPort": 7777, "toPort": None}],
        }
        self.write(
            "/etc/default/ufw",
            'IPV6=yes\nMANAGE_BUILTINS=no\nDEFAULT_INPUT_POLICY="DROP"\nDEFAULT_OUTPUT_POLICY="ACCEPT"\nDEFAULT_FORWARD_POLICY="DROP"\n',
        )
        self.native.unit("ufw.service").update(
            ActiveState="active", UnitFileState="enabled"
        )

    def ufw_calls(self, verb):
        return [call for call in self.native.calls if call[:2] == ("ufw", verb)]

    def nacre_rule(self):
        self.firewall()
        self.d["firewall"]["rules"].append(
            {"protocol": "tcp", "fromPort": 1234, "toPort": None}
        )
        self.converge()

    def test_withdrawn_rule_that_nacre_added_is_deleted_and_others_stay(self):
        self.nacre_rule()
        self.d["firewall"]["rules"] = [
            {"protocol": "tcp", "fromPort": 7777, "toPort": None}
        ]
        self.native.calls.clear()
        self.converge()
        self.assertEqual(
            self.ufw_calls("delete"), [("ufw", "delete", "allow", "in", "1234/tcp")]
        )
        self.assertIn(("7777", "tcp", False), self.native.rules)
        self.assertNotIn(("1234", "tcp", False), self.native.rules)

    def test_rule_with_an_established_connection_is_kept_and_names_forget(self):
        self.nacre_rule()
        self.native.established = ["1234"]
        self.d["firewall"]["rules"] = [
            {"protocol": "tcp", "fromPort": 7777, "toPort": None}
        ]
        with self.assertRaisesRegex(
            Conflict, "nacre forget ufw:allow in 1234/tcp.*ufw delete"
        ):
            self.converge()
        self.assertIn(("1234", "tcp", False), self.native.rules)
        System(
            dict(self.d, forget="ufw:allow in 1234/tcp"), self.files, self.native
        ).forget()
        self.converge()
        self.assertIn(("1234", "tcp", False), self.native.rules)

    def test_firewall_withdrawal_that_would_disable_ufw_stops_before_any_change(self):
        self.firewall()
        self.d["firewall"]["rules"].append(
            {"protocol": "tcp", "fromPort": 22, "toPort": None}
        )
        self.native.active = False
        self.converge()
        self.d["firewall"] = None
        self.native.calls.clear()
        with self.assertRaisesRegex(
            Conflict, "ufw disable.*nacre forget firewall:state"
        ):
            self.converge()
        self.assertTrue(self.native.active)
        self.assertIn(("22", "tcp", False), self.native.rules)
        self.assertEqual(self.ufw_calls("delete"), [])

    def test_outbound_connection_does_not_block_a_rule_withdrawal(self):
        self.nacre_rule()
        self.native.established = ["1234"]
        self.native.listening = []
        self.d["firewall"]["rules"] = [
            {"protocol": "tcp", "fromPort": 7777, "toPort": None}
        ]
        self.converge()
        self.assertNotIn(("1234", "tcp", False), self.native.rules)

    def test_firewall_withdrawal_restores_stricter_values_and_refuses_lower_logging(
        self,
    ):
        self.firewall()
        self.native.logging = "medium"
        self.converge()
        self.d["firewall"] = None
        self.converge()
        self.assertEqual(self.native.logging, "medium")
        self.firewall()
        self.native.logging = "off"
        self.converge()
        self.d["firewall"] = None
        with self.assertRaisesRegex(Conflict, "ufw logging off"):
            self.converge()

    def test_withdrawn_hotspot_rules_are_deleted_with_their_own_syntax(self):
        self.firewall()
        self.hotspot()
        self.converge()
        self.assertTrue(self.native.added)
        self.d["hotspot"] = None
        self.native.calls.clear()
        self.converge()
        self.assertEqual(self.native.added, [])
        self.assertTrue(self.ufw_calls("route"))

    def test_purge_keeps_ufw_rules_and_drops_their_records(self):
        self.nacre_rule()
        self.native.calls.clear()
        System(self.d, self.files, self.native).purge()
        self.assertEqual(self.ufw_calls("delete"), [])
        self.assertIn(("1234", "tcp", False), self.native.rules)
        self.assertEqual(self.receipt(), {})

    def test_firewall_adopts_rules_and_preserves_unowned_rules(self):
        self.firewall()
        self.native.rules.add(("1234", "udp", False))
        self.system.converge()
        self.assertFalse(
            any(call[0] == "ufw" and call[1] != "status" for call in self.native.calls)
        )
        self.assertIn(("1234", "udp", False), self.native.rules)

    def test_first_firewall_activation_accepts_forwarding_disabled(self):
        self.firewall()
        self.native.active = False
        self.native.forwarding = False
        self.native.policy_ok = False
        self.native.unit("ufw.service").update(
            ActiveState="inactive", UnitFileState="disabled"
        )

        self.converge()

        self.assertTrue(self.native.policy_ok)
        self.assertTrue(self.native.active)
        self.assertFalse(self.files.pending("firewall"))

    def test_firewall_adds_missing_ipv6_and_repairs_kernel_drift(self):
        self.firewall()
        self.native.rules.remove(("7777", "tcp", True))
        self.system.converge()
        self.assertIn(("ufw", "allow", "in", "7777/tcp"), self.native.calls)
        self.native.calls.clear()
        self.native.kernel.clear()
        self.system.converge()
        self.assertIn(("ufw", "reload"), self.native.calls)

    def test_firewall_failure_retry_and_removal_does_not_retire(self):
        self.firewall()
        self.native.kernel.clear()
        self.native.fail = ("ufw", "reload")
        with self.assertRaises(Conflict):
            self.system.converge()
        self.assertTrue(self.files.pending("firewall"))
        self.native.fail = None
        self.system.converge()
        self.assertFalse(self.files.pending("firewall"))
        self.d["firewall"] = None
        self.native.calls.clear()
        self.system.converge()
        # Withdrawal reads UFW, finds the state before Nacre, and changes nothing.
        self.assertEqual(
            [call for call in self.native.calls if call[:2] != ("ufw", "status")], []
        )
        self.assertTrue(self.native.active)

    def test_firewall_conflicting_owner_and_unsafe_builtins(self):
        self.firewall()
        self.native.unit("nftables.service")["ActiveState"] = "active"
        with self.assertRaises(Conflict):
            self.system.converge()
        self.native.unit("nftables.service")["ActiveState"] = "inactive"
        self.write("/etc/default/ufw", "IPV6=yes\nMANAGE_BUILTINS=yes\n")
        with self.assertRaises(Conflict):
            self.system.converge()

    def plan(self):
        return [f"{change.kind} {change.text}" for change in self.system.plan()]

    def test_plan_reports_pending_work_without_doing_it_then_agrees(self):
        self.locale()
        self.timesync()
        self.firewall()
        self.hotspot()
        self.native.rules.remove(("7777", "tcp", True))
        before = sorted(
            (str(p), p.read_bytes()) for p in self.root.rglob("*") if p.is_file()
        )
        lines = self.plan()
        for expected in (
            "~ /etc/locale.gen (content differs)",
            "~ /etc/locale.conf (content differs)",
            "+ /etc/systemd/timesyncd.conf.d/60-nix-config.conf",
            "~ restart systemd-timesyncd.service",
            "+ ufw allow in 7777/tcp",
            "~ hotspot 802-11-wireless.ssid: old -> nix",
            "~ activate hotspot hotspot",
        ):
            self.assertIn(expected, lines)
        after = sorted(
            (str(p), p.read_bytes()) for p in self.root.rglob("*") if p.is_file()
        )
        self.assertEqual(after, before)
        mutating = ("allow", "modify", "up", "restart", "enable", "start", "locale-gen")
        self.assertFalse(
            [call for call in self.native.calls if set(call) & set(mutating)]
        )
        self.system.converge()
        lines = self.plan()
        self.assertTrue(all(line.startswith("=") for line in lines), lines)

    def test_missing_or_masked_unit_does_not_succeed(self):
        self.timesync()
        self.native.unit("systemd-timesyncd.service")["UnitFileState"] = "masked"
        with self.assertRaises(Conflict):
            self.system.converge()

    def test_firewall_range_and_policy_drift(self):
        self.firewall()
        self.d["firewall"]["rules"].append(
            {"protocol": "udp", "fromPort": 27031, "toPort": 27036}
        )
        self.system.converge()
        self.assertIn(("27031:27036", "udp", True), self.native.kernel)
        self.native.policy_ok = False
        self.native.calls.clear()
        self.system.converge()
        self.assertIn(("ufw", "reload"), self.native.calls)

    def test_missing_native_command_precedes_writes(self):
        self.locale()
        self.native.available = lambda command: command != "locale-gen"
        with self.assertRaises(Conflict):
            self.system.converge()
        self.assertFalse(self.files.pending("locale"))
        self.assertIn("LANG=old", self.files.read("/etc/locale.conf"))

    def test_atomic_write_failure_keeps_pending_and_cleans_temp(self):
        self.locale()
        original = os.replace

        def replace(source, target):
            if str(target).endswith("/etc/locale.gen"):
                raise OSError("fixture failure")
            return original(source, target)

        with (
            patch("nix_adapter.files.os.replace", side_effect=replace),
            self.assertRaises(OSError),
        ):
            self.system.converge()
        self.assertTrue(self.files.pending("locale"))
        self.assertEqual(list((self.root / "etc").glob(".nix-adapter.*")), [])
        self.assertEqual(
            self.files.path(self.files.marker("locale")).stat().st_mode & 0o777, 0o600
        )
        self.system.converge()
        self.assertFalse(self.files.pending("locale"))

    def test_unsafe_parent_and_special_file_preflight(self):
        self.locale()
        self.files.path("/etc").chmod(0o777)
        with self.assertRaises(Conflict):
            self.system.converge()
        self.files.path("/etc").chmod(0o755)
        self.files.path("/etc/locale.conf").unlink()
        os.mkfifo(self.root / "etc/locale.conf")
        with self.assertRaises(Conflict):
            self.system.converge()

    def test_zone_alias_is_bounded(self):
        self.write("/usr/share/zoneinfo/Etc/UTC", "fixture")
        self.files.path("/usr/share/zoneinfo/UTC").symlink_to("Etc/UTC")
        self.assertTrue(self.files.zone_exists("UTC"))
        self.files.path("/usr/share/zoneinfo/escape").symlink_to("/etc/passwd")
        with self.assertRaises(Conflict):
            self.files.zone_exists("escape")

    def test_dropin_precedence_masks_and_duplicate_keys(self):
        text = "[Journal]\nStorage=volatile\n"
        self.write(
            "/usr/lib/systemd/journald.conf.d/vendor.conf",
            "[Journal]\nStorage=persistent\n",
        )
        self.write("/etc/systemd/journald.conf.d/vendor.conf", text)
        self.files.dropin("journald", text, file_name="60-nix-config.conf")
        self.write(
            "/etc/systemd/journald.conf.d/conflict.conf",
            "[Journal]\nStorage=persistent\n",
        )
        with self.assertRaises(Conflict) as caught:
            self.files.dropin("journald", text, file_name="60-nix-config.conf")
        self.assertIn(
            "/etc/systemd/journald.conf.d/conflict.conf", str(caught.exception)
        )
        self.assertIn(
            "[Journal] Storage=persistent (expected: volatile)", str(caught.exception)
        )
        self.write(
            "/etc/systemd/journald.conf.d/vendor.conf",
            "[Journal]\nStorage=volatile\nStorage=volatile\n",
        )
        with self.assertRaises(Conflict):
            self.files.dropin("journald", text, file_name="60-nix-config.conf")

    def test_trim_rejects_other_drop_ins_that_change_timing_or_catch_up(self):
        self.d["trim"] = {"enable": True}
        self.d["trimDropin"] = "[Timer]\nPersistent=false\n"
        override = "/run/systemd/system/fstrim.timer.d/50-local.conf"
        self.write(override, "[Timer]\nOnCalendar=daily\n")
        with self.assertRaisesRegex(Conflict, f"custom TRIM timing in {override}"):
            self.system.preflight()
        self.write(override, "[Timer]\nPersistent=true\n")
        with self.assertRaisesRegex(
            Conflict, r"persistence override .*Persistent=true"
        ):
            self.system.preflight()
        self.write(override, "[Timer]\nPersistent=false\n")
        self.system.preflight()

    def test_trim_pending_retry_and_no_catchup(self):
        self.d["trim"] = {"enable": True}
        self.d["trimDropin"] = "[Timer]\nPersistent=false\n"
        self.native.fail = ("systemctl", "restart")
        with self.assertRaises(Conflict):
            self.system.converge()
        self.assertTrue(self.files.pending("trim"))
        self.assertEqual(
            self.files.read("/etc/systemd/system/fstrim.timer.d/60-nix-config.conf"),
            "[Timer]\nPersistent=false\n",
        )
        self.native.fail = None
        self.system.converge()
        self.assertFalse(self.files.pending("trim"))
        self.native.calls.clear()
        self.system.converge()
        self.assertNotIn(("systemctl", "restart", "fstrim.timer"), self.native.calls)


if __name__ == "__main__":
    unittest.main()
