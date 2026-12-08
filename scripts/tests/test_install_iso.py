# pyright: standard
"""Drive the ISO launcher against disposable disk images and synthetic devices."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ENTRY = Path(sys.argv.pop()).resolve()
# The CLI modules that the ISO bundle carries beside the scripts.
MODULES = Path(sys.argv.pop()).resolve()


def device(name, number, kind="disk", **values):
    return {
        "path": f"/dev/{name}",
        "maj:min": number,
        "disk-seq": int(number.split(":")[0]),
        "type": kind,
        "ro": False,
        "size": 64 * 1024**3,
        "model": "Fixture disk",
        "serial": name,
        "wwn": None,
        "mountpoints": [None],
        "children": [],
    } | values


class IsoGuardTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / "etc").mkdir()
        (self.root / "etc/os-release").write_text("ID=arch\n")
        (self.root / "etc/passwd").write_text(
            "root:x:0:0::/root:/bin/sh\nnobody:x:65534:65534::/:/bin/false\n"
        )
        (self.root / "etc/group").write_text("wheel:x:998:\n")
        (self.root / "sys/firmware/efi/efivars").mkdir(parents=True)
        (self.root / "usr/share/zoneinfo").mkdir(parents=True)
        (self.root / "usr/share/zoneinfo/UTC").touch()
        (self.root / "usr/share/i18n").mkdir()
        (self.root / "usr/share/i18n/SUPPORTED").write_text("en_US.UTF-8 UTF-8\n")
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.image = self.root / "target.img"
        self.image.write_bytes(b"synthetic partition table")
        self.commands = self.root / "commands"
        self.inventory = [device("sr0", "11:0", "rom"), device("vda", "254:0")]
        self.env = {
            "PATH": str(self.bin),
            "NACRE_YES": "1",
            "NACRE_FIXTURE_ROOT": str(self.root),
        }
        shell = shutil.which("bash")
        assert shell is not None
        self.shell = shell
        self.program(
            "python3",
            f"""import os, sys
from pathlib import Path
sys.path[:0] = [str(Path(sys.argv[1]).parent), {str(MODULES)!r}]
from install_iso import Live, main
root = Path(os.environ['NACRE_FIXTURE_ROOT'])
live = Live(root=root, bin_dir=root / 'bin', uid=0)
raise SystemExit(main(sys.argv[2:], live=live, terminal=os.environ.get('TTY') == '1'))
""",
        )
        self.program(
            "native",
            """import os, sys
from pathlib import Path
root = Path(os.environ['NACRE_FIXTURE_ROOT'])
name = Path(sys.argv[0]).name
with (root / 'commands').open('a') as log:
    print(name, *sys.argv[1:], file=log)
if name == 'findmnt':
    print(os.environ.get('MEDIA', '11:0'))
elif name == 'lsblk':
    changed = root / 'inventory-after.json'
    before = root / 'inventory.json'
    print(before.read_text())
    if changed.is_file():
        changed.replace(before)
else:
    (root / 'target.img').write_text('mutated')
""",
        )
        for name in ("findmnt", "lsblk", "sfdisk", "mkfs.ext4", "mkfs.fat"):
            (self.bin / name).symlink_to("native")

    def program(self, name, text):
        path = self.bin / name
        path.write_text(f"#!{sys.executable}\n{text}")
        path.chmod(0o755)

    def invocation(self, *args, answer="", **env):
        (self.root / "inventory.json").write_text(
            json.dumps({"blockdevices": self.inventory})
        )
        result = subprocess.run(
            [self.shell, str(ENTRY), "--iso", *args],
            env=self.env | env,
            input=answer,
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(self.image.read_bytes(), b"synthetic partition table")
        if self.commands.exists():
            self.assertTrue(
                all(
                    line.startswith(("findmnt ", "lsblk "))
                    for line in self.commands.read_text().splitlines()
                )
            )
        return result

    def refused(self, reason, *args, **answers):
        result = self.invocation(*args, **answers)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn(reason, result.stderr)

    def test_preview_and_consent_leave_the_disk_alone(self):
        result = self.invocation("--plan", "--disk", "/dev/vda")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("ext4", result.stdout)
        self.assertIn("/efi", result.stdout)
        self.refused("confirmation needs a terminal", "--disk", "/dev/vda")
        self.refused("cancelled", "--disk", "/dev/vda", TTY="1", answer="cancel\n")

    def test_refuses_in_use_or_backing_devices(self):
        target = self.inventory[1]
        for child, media, reason in (
            (
                device("vda1", "254:1", "part", mountpoints=["/mnt/foreign"]),
                "11:0",
                "in use",
            ),
            (device("dm-0", "253:0", "crypt"), "11:0", "in use"),
            (device("vda1", "254:1", "part"), "254:1", "installation media"),
        ):
            with self.subTest(child=child["type"], media=media):
                target["children"] = [child]
                self.refused(reason, "--plan", "--disk", "/dev/vda", MEDIA=media)

    def test_refuses_an_unusable_login_or_locale_before_formatting(self):
        for user, locale, reason in (
            ("root", "en_US.UTF-8", "choose a regular login user"),
            ("nobody", "en_US.UTF-8", "choose a regular login user"),
            ("wheel", "en_US.UTF-8", "choose a regular login user"),
            ("fixture", "zz_ZZ.UTF-8", "select a supported UTF-8 locale"),
        ):
            with self.subTest(user=user, locale=locale):
                self.refused(
                    reason,
                    "--disk",
                    "/dev/vda",
                    "--user",
                    user,
                    "--hostname",
                    "fixture",
                    "--locale",
                    locale,
                    TTY="1",
                    answer="ERASE /dev/vda vda\n",
                )

    def test_refuses_a_replaced_disk_or_unsupported_firmware(self):
        after = [self.inventory[0], self.inventory[1] | {"disk-seq": 42}]
        (self.root / "inventory-after.json").write_text(
            json.dumps({"blockdevices": after})
        )
        self.refused(
            "identity changed",
            "--disk",
            "/dev/vda",
            TTY="1",
            answer="ERASE /dev/vda vda\n",
        )
        (self.root / "sys/firmware/efi/efivars").rmdir()
        self.refused("UEFI", "--plan")


class RestoreCheckTests(unittest.TestCase):
    """nacre-continue moves only the date of a restored checkout."""

    def check(self, committed: bytes, expected: bytes) -> None:
        sys.path[:0] = [str(Path(__file__).resolve().parent.parent), str(MODULES)]
        from iso_bootstrap import Request, check_machine

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            machine = root / "machine"
            machine.mkdir()
            fake = root / "bin"
            fake.mkdir()
            nix = fake / "nix"
            nix.write_text(
                "#!/bin/sh\n"
                'if [ "$1" = eval ]; then '
                'echo \'{"user":"fixture","home":"/home/fixture"}\'; fi\n'
            )
            nix.chmod(0o755)
            (machine / "configuration.nix").write_bytes(committed)
            (machine / "flake.lock").write_text("{}\n")
            git = [
                "git",
                "-C",
                str(machine),
                "-c",
                "user.name=t",
                "-c",
                "user.email=t@t",
            ]
            subprocess.run([*git, "init", "--quiet"], check=True)
            subprocess.run([*git, "add", "."], check=True)
            subprocess.run([*git, "commit", "--quiet", "-m", "machine"], check=True)
            revision = subprocess.run(
                [*git, "rev-parse", "HEAD"], check=True, capture_output=True, text=True
            ).stdout.strip()
            request = Request(
                user="fixture",
                hostname="restored",
                timezone="UTC",
                locale="en_US.UTF-8",
                repo="https://example.invalid/machine.git",
                revision=revision,
                snapshot="2026-12-06",
            )
            path = os.environ["PATH"]
            os.environ["PATH"] = f"{fake}:{path}"
            try:
                check_machine(machine, request, Path("/home/fixture"))
            finally:
                os.environ["PATH"] = path
            self.assertEqual((machine / "configuration.nix").read_bytes(), expected)

    def test_moves_a_date_with_a_trailing_comment(self):
        self.check(
            b'{\n  arch.snapshot = "2026-01-01"; # pinned\n}\n',
            b'{\n  arch.snapshot = "2026-12-06"; # pinned\n}\n',
        )

    def test_keeps_crlf_line_endings(self):
        self.check(
            b'{\r\n  arch.snapshot = "2026-01-01";\r\n}\r\n',
            b'{\r\n  arch.snapshot = "2026-12-06";\r\n}\r\n',
        )


class NewMachineTests(unittest.TestCase):
    """nacre-continue locks the AUR packages of a new machine before its plan."""

    def create(self, lock_status: int) -> tuple[Path, list[str]]:
        sys.path[:0] = [str(Path(__file__).resolve().parent.parent), str(MODULES)]
        from iso_bootstrap import Request, new_machine

        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        fake = root / "bin"
        fake.mkdir()
        log = root / "calls"
        launcher = fake / "nacre"
        launcher.write_text(
            f"#!{sys.executable}\n"
            "import subprocess, sys\n"
            "from pathlib import Path\n"
            f"with open({str(log)!r}, 'a') as calls:\n"
            "    print(' '.join(sys.argv[3:5]), file=calls)\n"
            "target = Path(sys.argv[2])\n"
            "if sys.argv[3] == 'install':\n"
            "    target.mkdir(parents=True)\n"
            "    (target / 'configuration.nix').write_text('{ }\\n')\n"
            "    subprocess.run(['git', 'init', '-q', str(target)], check=True)\n"
            "else:\n"
            "    (target / 'aur.lock').write_text('{}\\n')\n"
            f"    raise SystemExit({lock_status})\n"
        )
        launcher.chmod(0o755)
        nix = fake / "nix"
        nix.write_text('#!/bin/sh\ntouch "$3/flake.lock"\n')
        nix.chmod(0o755)
        request = Request(
            user="fixture",
            hostname="fresh",
            timezone="UTC",
            locale="en_US.UTF-8",
            repo="",
            revision="",
            snapshot="2026-12-06",
        )
        machine = root / "home/.config/nacre"
        path = os.environ["PATH"]
        os.environ["PATH"] = f"{fake}:{path}"
        try:
            new_machine(machine, request, [str(launcher)], "github:abnertu/nacre")
        finally:
            os.environ["PATH"] = path
            calls = log.read_text().splitlines() if log.exists() else []
        return machine, calls

    def test_locks_the_aur_packages_of_a_new_machine(self):
        machine, calls = self.create(0)
        self.assertEqual(calls, ["install --checkout-only", "upgrade aur"])
        tracked = subprocess.run(
            ["git", "-C", str(machine), "ls-files"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.split()
        self.assertIn("aur.lock", tracked)

    def test_a_failed_lock_stops_before_the_machine_exists(self):
        with self.assertRaisesRegex(Exception, "run nacre-continue") as raised:
            self.create(1)
        self.assertEqual(type(raised.exception).__name__, "BootstrapError")


RESTORED_FILES = {
    "flake.nix": b"{ }\n",
    "flake.lock": b"{}\n",
    "aur.lock": b'{\n  "packages": {},\n  "version": 1\n}\n',
    "configuration.nix": b'{\n  arch.snapshot = "2026-01-01";\n}\n',
}


class RestoreTests(unittest.TestCase):
    """nacre-continue restores a machine repository to its first deployment."""

    def root(self) -> Path:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        return Path(directory.name)

    def restore(self, root: Path, environment: dict[str, str]) -> dict[str, Path]:
        """Run nacre-continue for a synthetic machine revision under `root`.

        Each key of `environment` with an empty value is removed.
        """
        sys.path[:0] = [str(Path(__file__).resolve().parent.parent), str(MODULES)]
        import iso_bootstrap

        home = root / "home/fixture"
        home.mkdir(parents=True)
        state = root / "state"
        state.mkdir()
        (state / "install.sh").write_text("exit 0\n")
        bundle = root / "launcher.pyz"
        with zipfile.ZipFile(bundle, "w") as archive:
            archive.writestr(
                "release.json",
                json.dumps(
                    {"flake": "path:/synthetic/nacre", "machineInput": "path:/x"}
                ),
            )
        work = root / "machine-work"
        work.mkdir()
        for name, content in RESTORED_FILES.items():
            (work / name).write_bytes(content)
        git = ["git", "-C", str(work), "-c", "user.name=t", "-c", "user.email=t@t"]
        subprocess.run([*git, "init", "--quiet"], check=True)
        subprocess.run([*git, "add", "."], check=True)
        subprocess.run([*git, "commit", "--quiet", "-m", "machine"], check=True)
        revision = subprocess.run(
            [*git, "rev-parse", "HEAD"], check=True, capture_output=True, text=True
        ).stdout.strip()
        fake = root / "bin"
        fake.mkdir()
        log = root / "launches"
        dirs = root / "dirs"
        (fake / "nix").write_text(
            f"#!{sys.executable}\n"
            "import json, os, sys\n"
            "args = sys.argv[1:]\n"
            "if args[0] == 'run':\n"
            "    rest = args[args.index('--') + 1 :]\n"
            f"    with open({str(log)!r}, 'a') as launches:\n"
            "        keep = os.environ.get('NACRE_KEEP_SNAPSHOT', '')\n"
            "        print(keep, *rest[2:], file=launches)\n"
            f"    with open({str(dirs)!r}, 'a') as selected:\n"
            "        print(rest[1], file=selected)\n"
            "elif args[0] == 'eval':\n"
            f"    print(json.dumps({{'user': 'fixture', 'home': {str(home)!r}}}))\n"
        )
        (fake / "sudo").write_text('#!/bin/sh\nexec "$@"\n')
        for program in fake.iterdir():
            program.chmod(0o755)
        request = iso_bootstrap.Request(
            user="fixture",
            hostname="restored",
            timezone="UTC",
            locale="en_US.UTF-8",
            repo=str(work),
            revision=revision,
            snapshot="2026-12-06",
        )
        with (
            mock.patch.object(iso_bootstrap, "STATE", state),
            mock.patch.object(iso_bootstrap, "SAVED_MIRRORLIST", state / "mirrorlist"),
            mock.patch.object(iso_bootstrap, "require_running_kernel", lambda: None),
            mock.patch.object(sys, "argv", [str(bundle)]),
            mock.patch("builtins.input", side_effect=["CONTINUE", "y"]),
            mock.patch.dict(os.environ, {"PATH": f"{fake}:{os.environ['PATH']}"}),
        ):
            for name, value in environment.items():
                if value:
                    os.environ[name] = value
                else:
                    os.environ.pop(name, None)
            iso_bootstrap.complete_setup(request, home)
        return {"home": home, "state": state, "launches": log, "dirs": dirs}

    def test_restore_keeps_the_committed_aur_lock(self):
        paths = self.restore(self.root(), {"XDG_CONFIG_HOME": ""})
        home, state, log = paths["home"], paths["state"], paths["launches"]
        files = RESTORED_FILES
        machine = home / ".config/nacre"
        self.assertEqual(log.read_text().splitlines(), ["1 plan", "1 upgrade system"])
        self.assertEqual((machine / "aur.lock").read_bytes(), files["aur.lock"])
        changed = subprocess.run(
            ["git", "-C", str(machine), "status", "--porcelain"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.splitlines()
        self.assertEqual(changed, [" M configuration.nix"])
        self.assertEqual(
            (machine / "configuration.nix").read_bytes(),
            b'{\n  arch.snapshot = "2026-12-06";\n}\n',
        )
        self.assertTrue((state / "completed").is_file())

    def test_restore_follows_xdg_config_home(self):
        root = self.root()
        config = root / "home/config"
        paths = self.restore(root, {"XDG_CONFIG_HOME": str(config)})
        machine = config / "nacre"
        dirs = paths["dirs"].read_text().splitlines()
        self.assertEqual(dirs, [str(machine), str(machine)])
        self.assertEqual(
            (machine / "aur.lock").read_bytes(), RESTORED_FILES["aur.lock"]
        )
        self.assertFalse((paths["home"] / ".config/nacre").exists())

    def test_restore_refuses_a_relative_xdg_config_home(self):
        from iso_bootstrap import BootstrapError

        with self.assertRaisesRegex(
            BootstrapError, "XDG_CONFIG_HOME must be an absolute path"
        ):
            self.restore(self.root(), {"XDG_CONFIG_HOME": "relative/config"})


if __name__ == "__main__":
    unittest.main()
