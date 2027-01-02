"""Explicit, reviewed preference exchange with Noctalia v5 (not secret sync)."""

import argparse
import contextlib
import fcntl
import hashlib
import json
import os
import re
import signal
import stat
import subprocess
import sys
import tempfile
from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from policy import (
    SECTIONS,
    Settings,
    difference,
    encode,
    merge,
    parse,
    require,
    select,
    validated,
    without_conflicts,
    without_declared_templates,
)

Runner = Callable[..., bytes]


def safe_path(path: Path) -> None:
    require(path.is_absolute(), "Expected an absolute path")
    for item in (path, *path.parents):
        require(not item.is_symlink(), "Refusing a symlinked write/state path")


def read(path: Path) -> bytes:
    return path.read_bytes() if path.exists() else b""


def atomic_write(path: Path, raw: bytes, mode: int = 0o600) -> None:
    safe_path(path)
    if (
        path.exists()
        and read(path) == raw
        and stat.S_IMODE(path.stat().st_mode) == mode
    ):
        return

    fd, name = tempfile.mkstemp(prefix=".noctalia-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fchmod(stream.fileno(), mode)
            os.fsync(stream.fileno())

        os.replace(name, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if os.path.exists(name):
            os.unlink(name)


class CommandTimeout(RuntimeError):
    """A timed-out operation needs explicit recovery, never an implicit rollback."""


# Seconds: a query, a deployment, the wait for a killed process group, and
# the check for a running Noctalia.
COMMAND_TIMEOUTS = {"query": 30, "deployment": 3600, "kill": 5, "running": 10}


def environment_for(argv: list[str], env: dict[str, str] | None) -> dict[str, str]:
    """This process's environment with `env`, minus Home Manager's switches
    for an activation."""
    environment = dict(os.environ)
    if env:
        environment.update(env)

    if Path(argv[0]).name == "activate":
        for name in (
            "HOME_MANAGER_BACKUP_EXT",
            "HOME_MANAGER_BACKUP_OVERWRITE",
            "SKIP_SANITY_CHECKS",
            "DRY_RUN",
        ):
            environment.pop(name, None)

    return environment


def execute(
    argv: list[str], env: dict[str, str] | None = None, cwd: Path | None = None
) -> bytes:
    deployment = Path(argv[0]).name in ("nix", "activate")
    timeout = COMMAND_TIMEOUTS["deployment" if deployment else "query"]
    process = subprocess.Popen(
        argv,
        env=environment_for(argv, env),
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
    )
    assert process.stdout is not None and process.stderr is not None
    try:
        stdout, stderr = process.communicate(timeout=timeout)
    except BaseException as error:
        # Kill the entire ordinary child process group before releasing our lock.
        # Do not recover overrides after an activation timeout: keep the receipt.
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)

        try:
            process.communicate(timeout=COMMAND_TIMEOUTS["kill"])
        except subprocess.TimeoutExpired:
            # A detached descendant may still hold a pipe. Do not wait forever
            # or attempt recovery while its state is uncertain.
            process.stdout.close()
            process.stderr.close()
            process.wait(timeout=COMMAND_TIMEOUTS["kill"])

            raise CommandTimeout(
                "Command termination is uncertain; preserve the receipt and inspect the operation before recovery."
            ) from None

        if isinstance(error, subprocess.TimeoutExpired):
            raise CommandTimeout(
                "External command timed out; output withheld. Preserve any pending receipt and use deploy --recover before retrying."
            ) from None

        raise

    require(
        process.returncode == 0,
        "External command failed; output withheld to protect settings",
    )

    return stdout + stderr if argv[1:3] == ["config", "validate"] else stdout


def shown(argv: list[str]) -> None:
    """Run a home build or activation with its output on the terminal.

    It prints no settings values. It keeps the deployment timeout; a
    timeout kills its whole process group and keeps any pending receipt.
    """
    process = subprocess.Popen(
        argv, env=environment_for(argv, None), start_new_session=True
    )
    try:
        process.wait(timeout=COMMAND_TIMEOUTS["deployment"])
    except BaseException as error:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)

        process.wait()
        if isinstance(error, subprocess.TimeoutExpired):
            raise CommandTimeout(
                "External command timed out. Preserve any pending receipt and use deploy --recover before retrying."
            ) from None

        raise

    require(process.returncode == 0, "External command failed; see its output above")


def attached(argv: list[str]) -> int:
    """Run a command on the operator's terminal and return its exit status.

    The command keeps this process's session and output and has no timeout,
    so sudo can ask for a password and a failure shows its own diagnostics,
    as `forma switch` does.
    """
    return subprocess.run(argv, check=False).returncode


@dataclass(frozen=True)
class Preferences:
    defaults: Settings
    wanted: Settings
    target: Path | None
    snapshot: bytes
    external_source: Path | None = None


@dataclass(frozen=True)
class DeployPlan:
    preferences: Preferences
    original: bytes
    replacement: bytes


class Sync:
    def __init__(
        self,
        repo: Path,
        user: str,
        home_configuration: str,
        config: Path,
        state: Path,
        control: Path,
        run: Runner = execute,
        overrides: Sequence[str] = (),
        system_bin: Path = Path("/usr/bin"),
        platform: str = "arch",
        attach: Callable[[list[str]], int] = attached,
        show: Callable[[list[str]], object] = shown,
        verbose: bool = False,
        switch_report: Path | None = None,
        selection: dict[str, Any] | None = None,
        plugins: Sequence[str] = (),
    ):
        require(bool(re.fullmatch(r"[a-z_][a-z0-9_-]*", user)), "Invalid login user")
        self.repo, self.run = repo, run
        self.config, self.state, self.settings = config, state, state / "settings.toml"
        self.control = control
        self.home_configuration = home_configuration
        self.pending = control / "pending.json"
        # --override-input pairs for the home build, as forma passes them.
        self.overrides = list(overrides)
        # The platform's system program directory.
        self.system_bin = system_bin
        # On NixOS the home belongs to the system generation: deploy switches
        # the system instead of activating the home alone.
        require(platform in ("arch", "nixos"), "Unknown platform")
        self.nixos = platform == "nixos"
        self.attach = attach
        # On Arch, the home build and the activation run on the terminal.
        self.show = show
        # `forma --verbose`: on NixOS, the build and the switch print more.
        self.verbose = verbose
        # On NixOS, where to name the deployment right after it switched.
        self.switch_report = switch_report
        # The IDs of the plugins that Forma installed in this home.
        self.plugins = list(plugins)
        # What `preferences` evaluates, when the caller evaluated it for this home.
        own = selection is not None and selection["home"] == home_configuration
        self.selection = selection if own else None

    def program(self, name: str) -> str:
        return str(self.system_bin / name)

    def validate(self, data: Settings) -> None:
        with tempfile.TemporaryDirectory(prefix="noctalia-validate-") as directory:
            candidate = Path(directory) / "config.toml"
            # Noctalia knows the widgets and the settings of a plugin only when
            # the same configuration enables it.
            candidate.write_bytes(encode(data | {"plugins": {"enabled": self.plugins}}))
            result = self.run(
                [self.program("noctalia"), "config", "validate", str(candidate)]
            )
            # Diagnostics may quote arbitrary values or user-defined key names.
            # Report only section names from our fixed preference allowlist.
            sections = sorted(
                set(
                    re.findall(
                        r"(?m)^WARN\s+([a-z_]+)(?=[.:])",
                        result.decode(errors="replace"),
                    )
                )
                & SECTIONS
            )
            detail = " (sections: " + ", ".join(sections) + ")" if sections else ""
            require(
                b"warn" not in result.lower(),
                "Noctalia validation warnings require review"
                + detail
                + f". Run {self.program('noctalia')} config validate locally to inspect "
                "the live configuration; candidate-only warnings may differ. "
                "Raw diagnostics withheld to protect settings; no preferences written.",
            )

    def export(self) -> Settings:
        return parse(
            self.run(
                [self.program("noctalia"), "config", "export", "--credentials", "omit"]
            )
        )

    def stopped(self) -> None:
        # pgrep's exit 1 is an expected negative result, not a command failure.
        # Match argv[0]: a Nix wrapper's process name is .noctalia-wrapped.
        result = subprocess.run(
            [
                self.program("pgrep"),
                "-u",
                str(os.getuid()),
                "-f",
                r"^([^ ]*/)?noctalia( |$)",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
            timeout=COMMAND_TIMEOUTS["running"],
        )
        require(
            result.returncode == 1,
            "Exit Noctalia before changing GUI overrides or recovering",
        )

    @contextmanager
    def locked(self) -> Generator[None]:
        safe_path(self.control)
        self.control.mkdir(mode=0o700, parents=True, exist_ok=True)
        require(
            self.control.stat().st_uid == os.getuid()
            and stat.S_IMODE(self.control.stat().st_mode) == 0o700,
            "Command state requires login-user ownership and mode 0700",
        )
        lock_path = self.control / "lock"
        safe_path(lock_path)
        fd = os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "r+") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    def preflight(self) -> None:
        safe_path(self.settings)
        safe_path(self.control)
        safe_path(self.pending)
        root = (
            self.run(["git", "-C", str(self.repo), "rev-parse", "--show-toplevel"])
            .decode()
            .strip()
        )
        require(Path(root) == self.repo, "--repo must identify the repository root")
        require(
            not self.pending.exists(),
            "An interrupted deployment exists; use deploy --recover",
        )

    def preferences(self) -> Preferences | None:
        username = self.home_configuration.split("@", 1)[0]
        selection = self.selection or json.loads(
            self.run(
                [
                    self.program("nix"),
                    "eval",
                    "--option",
                    "eval-cache",
                    "false",
                    "--json",
                    "--no-update-lock-file",
                    *self.overrides,
                    f'{self.repo}#lib.noctalia."{username}"',
                ]
            )
        )
        if not selection["enabled"]:
            return None

        defaults = validated(Path(selection["baseline"]).read_bytes())
        if selection["snapshot"] is None:
            return Preferences(defaults, defaults, None, b"")

        origin = Path(selection["snapshot"])
        snapshot = Path(selection["snapshotFile"])
        root = Path(
            json.loads(
                self.run(
                    [
                        self.program("nix"),
                        "flake",
                        "metadata",
                        "--json",
                        "--no-update-lock-file",
                        *self.overrides,
                        str(self.repo),
                    ]
                )
            )["path"]
        )
        require(
            ".." not in origin.parts
            and (origin.is_relative_to(root) or origin.is_relative_to("/nix/store")),
            "Select a public Noctalia snapshot from a flake source",
        )
        safe_path(origin)
        safe_path(snapshot)
        raw = snapshot.read_bytes()
        target = None
        if origin.is_relative_to(root):
            target = self.repo / origin.relative_to(root)
            safe_path(target)
            require(
                target.is_file() and target.read_bytes() == raw,
                "Selected Noctalia snapshot changed during evaluation; retry",
            )

        return Preferences(
            defaults,
            merge(defaults, validated(raw)),
            target,
            raw,
            external_source=origin if target is None else None,
        )

    def capture(self, dry_run: bool = False) -> None:
        self.preflight()
        policy = self.preferences()
        target = policy.target if policy is not None else None
        if policy is None or target is None:
            raise RuntimeError(
                "Capture needs a selected snapshot tracked in this checkout"
            )

        self.run(
            [
                "git",
                "-C",
                str(self.repo),
                "ls-files",
                "--error-unmatch",
                "--",
                str(target.relative_to(self.repo)),
            ]
        )
        data, skipped = select(without_declared_templates(self.export()))
        require(bool(data), "No eligible preferences; repository file left unchanged")
        changes = difference(policy.defaults, data)
        self.validate(merge(policy.defaults, changes))
        print("Capture sections: " + ", ".join(sorted(changes)))
        print(
            "Excluded sections (policy, unsupported or review required): "
            + ", ".join(name for name in skipped if name in SECTIONS)
            + f"; {sum(name not in SECTIONS for name in skipped)} unsupported sections"
        )

        if dry_run:
            return

        with self.locked():
            self.preflight()
            require(
                self.preferences() == policy,
                "Selected Noctalia preferences changed during capture; retry",
            )
            self.run(
                [
                    "git",
                    "-C",
                    str(self.repo),
                    "ls-files",
                    "--error-unmatch",
                    "--",
                    str(target.relative_to(self.repo)),
                ]
            )
            atomic_write(target, encode(changes), 0o644)

        print(
            "Preferences captured. Review locally before committing; no Git index changes made."
        )

    def check(self) -> bool | None:
        """Compare declared settings and GUI preferences without writing."""
        self.preflight()
        policy = self.preferences()
        if policy is None:
            return None

        live, _ = select(without_declared_templates(self.export()))
        changed = sorted(
            name
            for name in set(live) | set(policy.wanted)
            if live.get(name) != policy.wanted.get(name)
        )
        if changed:
            print(
                "Uncaptured Noctalia changes in: "
                + ", ".join(changed)
                + "; run forma noctalia capture"
            )
            return False

        print("Noctalia preferences match the declaration")

        return True

    def plan(self, replace: bool) -> DeployPlan:
        self.preflight()
        policy = self.preferences()
        if policy is None:
            raise RuntimeError("Noctalia preferences are disabled in this home")

        wanted = policy.wanted
        self.validate(wanted)
        # Other handwritten files remain unowned. Never overwrite their policy.
        for path in self.config.glob("*.toml"):
            if path.name == "config.toml":
                continue

            data = without_declared_templates(parse(read(path)))
            require(
                not data.get("include"),
                "Included configuration needs manual ownership review",
            )
            require(
                not (set(data) & set(wanted)),
                "Another TOML owns the same preference sections",
            )

        current = self.config / "config.toml"
        require(
            not current.exists()
            or (
                current.is_symlink()
                and str(current.resolve()).startswith("/nix/store/")
            ),
            "Existing config.toml is not a Home Manager link; resolve ownership first",
        )
        original = read(self.settings)
        overrides = parse(original)
        cleared = without_conflicts(overrides, wanted)
        conflicts = sorted(
            key for key in overrides if overrides[key] != cleared.get(key)
        )
        require(
            not conflicts or replace,
            "GUI override conflicts in sections: " + ", ".join(conflicts),
        )
        replacement = encode(cleared) if conflicts else original

        return DeployPlan(policy, original, replacement)

    def recover(self) -> None:
        self.stopped()
        safe_path(self.pending)
        require(self.pending.is_file(), "No interrupted deployment to recover")
        journal = cast(Settings, json.loads(read(self.pending)))
        require(
            journal["settings"] == str(self.settings),
            "Recovery root differs from interrupted deployment",
        )
        backup = self.control / journal["backup"]
        require(
            backup.parent == self.control and backup.name.startswith("settings-"),
            "Invalid recovery receipt",
        )
        safe_path(backup)
        current_hash = hashlib.sha256(read(self.settings)).hexdigest()
        require(
            current_hash in (journal["before"], journal["after"]),
            "GUI settings changed after interruption; preserve receipt and resolve manually",
        )
        raw = read(backup)
        require(
            hashlib.sha256(raw).hexdigest() == journal["before"],
            "Recovery backup does not match receipt",
        )
        atomic_write(self.settings, raw, journal["mode"])
        self.pending.unlink()
        print(
            "GUI overrides restored; a system generation that the switch set stays. Backup retained."
            if self.nixos
            else "GUI overrides restored; Home Manager generation was not rolled back. Backup retained."
        )

    def deploy(
        self, dry_run: bool = False, replace: bool = False, recover: bool = False
    ) -> None:
        """Build the home, apply the repository preferences, activate and verify.

        The home builds before any mutable override changes. A failed
        activation restores the journaled settings; `recover` replays an
        interrupted one.
        """
        if recover:
            require(not dry_run, "Recovery cannot be combined with dry-run")
            with self.locked():
                self.recover()

            return

        before = self.plan(replace)
        print("Deploy sections: " + ", ".join(sorted(before.preferences.wanted)))
        if dry_run:
            print("Dry run: no Home Manager build, activation or override changes.")
            if self.nixos:
                print(
                    "Deploy switches the system; forma plan lists its other pending changes."
                )

            return

        with (
            self.locked(),
            tempfile.TemporaryDirectory(prefix="noctalia-deploy-") as build_directory,
        ):
            planned = self.plan(replace)
            require(
                planned == before,
                "Noctalia preferences changed during deploy preflight; retry",
            )
            artifact = Path(build_directory) / "generation"
            self.build_home(artifact, planned)
            changed = planned.original != planned.replacement
            if changed:
                self.replace_settings(planned.original, planned.replacement)

            try:
                self.activate(artifact, planned.preferences.wanted)
            except CommandTimeout:
                raise
            except Exception:
                if changed:
                    self.recover()

                raise

            if changed:
                self.pending.unlink()

            print(
                "System switch and effective preference verification completed."
                if self.nixos
                else "Home Manager deployment and effective preference verification completed."
            )

    def build_home(self, artifact: Path, planned: DeployPlan) -> None:
        """Build the home generation into `artifact`.

        Raise `RuntimeError` if the GUI settings or the repository snapshot
        changed while it built.
        """
        home = f'{self.repo}#homeConfigurations."{self.home_configuration}".activationPackage'
        command = [
            self.program("nix"),
            "build",
            "--out-link",
            str(artifact),
            "--no-update-lock-file",
            *self.overrides,
            home,
        ]
        verbose = ["--verbose", "--print-build-logs"] if self.verbose else []
        if self.nixos:
            # One evaluation gives the home and the system that embeds it;
            # nix links the second installable at `<artifact>-1`.
            require(
                self.attach([*command, *verbose, f"{self.repo}#deployment"]) == 0,
                "System build failed; no preferences written",
            )
            closure = self.run(
                [
                    self.program("nix"),
                    "path-info",
                    "--recursive",
                    str(self.system(artifact)),
                ]
            ).split()
            require(
                str(artifact.resolve()).encode() in closure,
                "The built system does not hold the built home; retry",
            )
        else:
            self.show([*command[:2], *verbose, *command[2:]])

        require(
            self.preferences() == planned.preferences,
            "Selected Noctalia preferences changed during build; retry",
        )
        projected = artifact / "home-files/.config/noctalia/config.toml"
        require(
            projected.is_file()
            and validated(projected.read_bytes()) == planned.preferences.wanted,
            "Built Noctalia preferences differ from the plan",
        )
        require(
            read(self.settings) == planned.original,
            "GUI settings changed during build; retry",
        )

    def replace_settings(self, original: bytes, replacement: bytes) -> None:
        """Back up and journal the live settings, then write the replacement."""
        self.stopped()
        require(
            read(self.settings) == original,
            "GUI settings changed before override replacement; retry",
        )
        self.settings.parent.mkdir(parents=True, exist_ok=True)
        fd, backup = tempfile.mkstemp(
            prefix="settings-", suffix=".toml", dir=self.control
        )
        os.close(fd)
        atomic_write(Path(backup), original)
        mode = stat.S_IMODE(self.settings.stat().st_mode)
        journal = {
            "settings": str(self.settings),
            "backup": Path(backup).name,
            "before": hashlib.sha256(original).hexdigest(),
            "after": hashlib.sha256(replacement).hexdigest(),
            "mode": mode,
        }
        atomic_write(self.pending, json.dumps(journal).encode())
        atomic_write(self.settings, replacement, mode)

    @staticmethod
    def system(artifact: Path) -> Path:
        """The deployment that the NixOS build linked next to the home."""
        return artifact.with_name(artifact.name + "-1")

    def activate(self, artifact: Path, wanted: Settings) -> None:
        """Activate the built home and require the wanted effective preferences.

        On NixOS, switch to the built system, which activates that home.
        """
        if self.nixos:
            # The deployment's only program is named after the machine.
            (program,) = (self.system(artifact) / "bin").iterdir()
            verbose = ["--verbose"] if self.verbose else []
            require(self.attach([str(program), *verbose]) == 0, "System switch failed")
            if self.switch_report is not None:
                atomic_write(
                    self.switch_report, str(self.system(artifact).resolve()).encode()
                )
        else:
            verbose = ["--verbose"] if self.verbose else []
            self.show([str(artifact / "activate"), "--driver-version", "0", *verbose])

        effective = self.export()
        require(
            not difference(effective, wanted),
            "Effective preferences differ from repository after activation",
        )


DISABLED = 4

UNCAPTURED = 3
"""`capture --check` status when live preferences differ from the snapshot."""


def build_parser() -> argparse.ArgumentParser:
    """The noctalia-config command line."""
    parser = argparse.ArgumentParser(prog="noctalia-config", description=__doc__)
    parser.add_argument("operation", choices=("capture", "deploy"))
    parser.add_argument("--user", required=True, help=argparse.SUPPRESS)
    parser.add_argument("--home-configuration", required=True, help=argparse.SUPPRESS)
    parser.add_argument(
        "--system-bin", type=Path, default=Path("/usr/bin"), help=argparse.SUPPRESS
    )
    parser.add_argument(
        "--platform", choices=("arch", "nixos"), required=True, help=argparse.SUPPRESS
    )
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="deploy: print build logs and the Home Manager activation",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="capture only: exit 3 when live preferences differ from the snapshot",
    )
    parser.add_argument("--switch-report", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--plugin", action="append", default=[], help=argparse.SUPPRESS)
    parser.add_argument("--selection", type=json.loads, help=argparse.SUPPRESS)
    parser.add_argument("--replace-overrides", action="store_true")
    parser.add_argument("--recover", action="store_true")
    parser.add_argument(
        "--override-input",
        nargs=2,
        action="append",
        default=[],
        metavar=("INPUT", "REF"),
        help="pass a flake input override to preference evaluation and the home build",
    )

    return parser


@dataclass(frozen=True)
class Roots:
    """Where Noctalia keeps its configuration and state, and where this tool keeps its own."""

    config: Path
    state: Path
    control: Path

    @classmethod
    def from_environment(cls) -> "Roots":
        """The roots that NOCTALIA_*_HOME and XDG_*_HOME select."""
        home = Path.home()
        xdg_state = Path(os.environ.get("XDG_STATE_HOME") or home / ".local/state")

        return cls(
            config=Path(
                os.environ.get("NOCTALIA_CONFIG_HOME")
                or os.environ.get("XDG_CONFIG_HOME")
                or home / ".config"
            ),
            state=Path(os.environ.get("NOCTALIA_STATE_HOME") or xdg_state),
            control=xdg_state / "nix-config/noctalia-config",
        )

    def standard(self) -> bool:
        """Whether these are the default roots that Home Manager owns."""
        home = Path.home()

        return (
            not os.environ.get("NOCTALIA_CONFIG_HOME")
            and not os.environ.get("NOCTALIA_STATE_HOME")
            and self.config == home / ".config"
            and self.state == home / ".local/state"
        )


def main() -> int:
    """Run capture or deploy; return 0, 1 on failure, or 3 for a failed --check.

    Failures other than this tool's own messages print no details, because
    they could include configuration values.
    """
    args = build_parser().parse_args()
    roots = Roots.from_environment()
    sync = Sync(
        args.repo.absolute(),
        args.user,
        args.home_configuration,
        roots.config / "noctalia",
        roots.state / "noctalia",
        roots.control,
        overrides=[
            word
            for name, ref in args.override_input
            for word in ("--override-input", name, ref)
        ],
        system_bin=args.system_bin,
        platform=args.platform,
        verbose=args.verbose,
        switch_report=args.switch_report,
        selection=args.selection,
        plugins=args.plugin,
    )
    try:
        return run(args, sync, roots)
    except RuntimeError as error:
        print(str(error), file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired):
        print(
            "Operation failed; details withheld to protect configuration values",
            file=sys.stderr,
        )
        return 1


def run(args: argparse.Namespace, sync: Sync, roots: Roots) -> int:
    """Check the option combination, then run the operation."""
    require(
        args.operation == "deploy" or not (args.replace_overrides or args.recover),
        "Override replacement/recovery are deploy-only operations",
    )
    require(
        args.operation == "capture" or not args.check,
        "--check is a capture-only option",
    )
    # A write compares two evaluations, so it needs its own.
    require(args.check or args.selection is None, "--selection needs --check")
    if args.operation == "capture":
        if args.check:
            result = sync.check()
            return DISABLED if result is None else 0 if result else UNCAPTURED

        sync.capture(args.dry_run)

        return 0

    require(
        roots.standard(),
        "Custom Noctalia roots are capture-only until Home Manager ownership is configured",
    )
    sync.deploy(args.dry_run, args.replace_overrides, args.recover)

    return 0


if __name__ == "__main__":
    sys.exit(main())
