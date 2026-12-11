"""The machine checkout and the Nix commands that act on it."""

from __future__ import annotations

import atexit
import os
import signal
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import NoReturn

from .common import config_home, decorated, now, state_home


def find_flake(explicit: str | None) -> Path | None:
    """The checkout: `explicit`, else ~/.config/nacre."""
    if explicit:
        return Path(explicit)
    candidate = config_home() / "nacre"
    return candidate if (candidate / "flake.nix").is_file() else None


def deployment_root() -> Path | None:
    """A link of this run that roots the built deployment, or None.

    A collection that starts during a deployment then keeps it. The link goes
    away when this process exits; a later run removes the links of processes
    that a signal ended. Without a usable runtime directory there is no root,
    and the build works as before.
    """
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if not runtime:
        return None
    directory = Path(runtime) / "nacre"
    try:
        directory.mkdir(exist_ok=True)
    except OSError:
        return None
    if not os.access(directory, os.W_OK | os.X_OK):
        return None
    # A run that a signal ended left its link: drop links of dead processes.
    for stale in directory.glob("deployment-*"):
        pid = stale.name.removeprefix("deployment-")
        if pid.isdigit() and not Path(f"/proc/{pid}").exists():
            stale.unlink(missing_ok=True)
    link = directory / f"deployment-{os.getpid()}"
    atexit.register(link.unlink, missing_ok=True)
    return link


def plain_output(verbose: bool) -> bool:
    """Whether Nix should print raw logs instead of its progress bar."""
    return verbose or not decorated(sys.stderr)


class Machine:
    """A machine flake checkout, with the options of this invocation."""

    def __init__(self, flake: Path, verbose: bool, overrides: Sequence[str] = ()):
        self.flake = flake
        self.reference = str(flake)
        self.verbose = verbose
        self.overrides = list(overrides)
        self.log_format = [
            "--log-format",
            "raw" if plain_output(verbose) else "bar-with-logs",
        ]
        self.nix_args = [
            "--show-trace",
            "--print-build-logs",
            *(
                ["--no-update-lock-file"]
                if os.environ.get("NACRE_NO_UPDATE_LOCK_FILE") == "1"
                else []
            ),
            *(["--verbose"] if verbose else []),
            *self.overrides,
        ]

    def target(self, attribute: str) -> str:
        """The flake output `attribute` of this checkout."""
        return f"{self.reference}#{attribute}"

    def nix(self, command: str, *args: str) -> NoReturn:
        """Replace this process with `nix COMMAND`."""
        argv = ["nix", *self.log_format, command, *self.nix_args, *args]
        os.execvp(argv[0], argv)

    def nix_child(self, command: str, *args: str) -> int:
        """Run `nix COMMAND` as a child; return its exit status, 128+N for signal N.

        The child keeps the default SIGINT action, so Ctrl-C stops it. This
        process ignores SIGINT until the child exits, so it can act on the
        child's result after an interrupt.
        """
        argv = ["nix", *self.log_format, command, *self.nix_args, *args]
        previous = signal.signal(signal.SIGINT, signal.SIG_IGN)
        try:
            process = subprocess.Popen(
                argv,
                preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL),
            )
            status = process.wait()
        finally:
            signal.signal(signal.SIGINT, previous)
        return 128 - status if status < 0 else status

    def nix_root(self, preserve: str, command: str, *args: str) -> NoReturn:
        """Replace this process with `sudo nix COMMAND`, keeping `preserve`."""
        argv = [
            "sudo",
            f"--preserve-env={preserve}",
            "nix",
            *self.log_format,
            "--extra-experimental-features",
            "nix-command flakes",
            command,
            *self.nix_args,
            *args,
        ]
        os.execvp(argv[0], argv)

    def build_deployment(self) -> tuple[int, str]:
        """Build #deployment; return the exit status and the store path."""
        root = deployment_root()
        link = ["--out-link", str(root)] if root else ["--no-link"]
        built = subprocess.run(
            [
                "nix",
                "build",
                *link,
                "--print-out-paths",
                *self.log_format,
                *self.nix_args,
                self.target("deployment"),
            ],
            stdout=subprocess.PIPE,
            text=True,
            check=False,
        )
        return built.returncode, built.stdout.strip()


def record_path(name: str) -> Path:
    """Where nacre keeps its record `name`."""
    return state_home() / "nacre" / name


def append_record(name: str, line: str) -> None:
    """Append `line` to record `name`."""
    path = record_path(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as record:
        record.write(f"{line}\n")


def record_switch(source: str, artifact: str) -> None:
    """Record a successful switch: its time, the source revision and the artifact."""
    path = record_path("last-switch")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{now()} {source} {artifact}\n")


def last_switch() -> tuple[str, str] | None:
    """The time and the source revision of the last recorded switch."""
    path = record_path("last-switch")
    if not path.is_file():
        return None
    when, source, *_ = path.read_text().split()
    return when, source
