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


def load_program(variable: str, name: str, root: Path):
    """Load the program file that the check passes in `variable`, on `root`."""
    with patch.dict(os.environ, {"NACRE_ROOT": str(root)}):
        spec = importlib.util.spec_from_file_location(name, os.environ[variable])
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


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
        # `systemctl list-timers --output=json` of a host with the packaged timer.
        self.timers = [{"unit": "fstrim.timer", "activates": "fstrim.service"}]
        self.active = True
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
        self.up = set()
        # Whether NetworkManager lists the hotspot connection.
        self.listed = True
        self.radio_follows = True
        self.radio = None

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
        elif verb == "list-timers":
            return 0, json.dumps(self.timers)
        elif verb not in ("daemon-reload", "try-restart"):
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
                "hotspot",
            )
        } | {
            "firewall": False,
            "files": {},
            "trimDropin": "[Timer]\nPersistent=false\n",
        }
        self.system = System(self.d, self.files, self.native)
        self.output = io.StringIO()
        self.enterContext(contextlib.redirect_stdout(self.output))

    def test_pending_action_reaches_the_cli(self):
        system = System(
            self.d, Files(self.root, (os.getuid(), os.getgid())), self.native
        )
        system.files.mark("probe")
        common = load_program("COMMON_SOURCE", "nacre_common", self.root)
        self.assertIn("system-probe", common.pending_work())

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

    def test_verbose_reaches_the_runner_through_the_entry_point(self):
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
        self.write(
            "/usr/share/i18n/SUPPORTED",
            "en_US.UTF-8 UTF-8\nzh_TW.UTF-8 UTF-8\nde_DE.UTF-8 UTF-8\n",
        )

    def test_unsupported_locale_stops_before_locale_gen_changes(self):
        self.locale()
        self.d["locale"]["generated"] = ["en_US.UTF-8", "zz_ZZ.UTF-8"]
        locale_gen = self.files.read("/etc/locale.gen")
        locale_conf = self.files.read("/etc/locale.conf")
        with self.assertRaises(Conflict) as raised:
            self.system.converge()
        self.assertIn("zz_ZZ.UTF-8", str(raised.exception))
        self.assertNotIn("en_US.UTF-8", str(raised.exception))
        self.assertEqual(self.files.read("/etc/locale.gen"), locale_gen)
        self.assertEqual(self.files.read("/etc/locale.conf"), locale_conf)
        self.assertNotIn(("locale-gen",), self.native.calls)

    def test_locale_without_supported_list_deploys(self):
        self.locale()
        self.files.path("/usr/share/i18n/SUPPORTED").unlink()
        self.d["locale"]["generated"] = ["en_US.UTF-8"]
        self.native.locales = ["C"]
        self.system.converge()
        self.assertIn("nix-config locales", self.files.read("/etc/locale.gen"))
        self.assertIn(("locale-gen",), self.native.calls)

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

    def test_purge_restores_the_hotspot_and_settings(self):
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

    def test_enabled_or_active_nftables_service_stops_preflight(self):
        self.d["firewall"] = True
        self.system.converge()
        for state in ({"ActiveState": "active"}, {"UnitFileState": "enabled"}):
            with self.subTest(state=state):
                unit = self.native.unit("nftables.service")
                saved = dict(unit)
                unit.update(state)
                with self.assertRaisesRegex(Conflict, "nftables.service"):
                    self.system.converge()
                unit.clear()
                unit.update(saved)
        self.d["firewall"] = False
        self.native.unit("nftables.service")["ActiveState"] = "active"
        self.system.converge()

    def test_record_of_an_unknown_kind_makes_the_receipt_invalid(self):
        self.timezone()
        self.converge()
        path = self.root / "var/lib/nix-config/arch/receipts/system.json"
        data = json.loads(path.read_text())
        data["records"]["ufw:allow in 22/tcp"] = {
            "kind": "ufw",
            "name": "allow in 22/tcp",
        }
        path.write_text(json.dumps(data))
        with self.assertRaisesRegex(Conflict, "ufw:allow in 22/tcp.*does not know"):
            self.converge()

    def plan(self):
        return [f"{change.kind} {change.text}" for change in self.system.plan()]

    def test_plan_reports_pending_work_without_doing_it_then_agrees(self):
        self.locale()
        self.timesync()
        self.hotspot()
        before = sorted(
            (str(p), p.read_bytes()) for p in self.root.rglob("*") if p.is_file()
        )
        lines = self.plan()
        for expected in (
            "~ /etc/locale.gen (content differs)",
            "~ /etc/locale.conf (content differs)",
            "+ /etc/systemd/timesyncd.conf.d/60-nix-config.conf",
            "~ restart systemd-timesyncd.service",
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

    def test_trim_rejects_another_timer_that_runs_fstrim(self):
        self.d["trim"] = {"enable": True}
        self.native.timers.append(
            {"unit": "custom-fstrim.timer", "activates": "fstrim.service"}
        )
        with self.assertRaisesRegex(Conflict, "another TRIM schedule exists"):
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
