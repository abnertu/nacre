"""Errors, host paths and read-only probes that every command shares."""

from __future__ import annotations

import datetime
import os
import subprocess
import sys
from pathlib import Path
from typing import TextIO

# Tests point this at a temporary root.
ROOT = Path(os.environ.get("NACRE_ROOT") or "/")


def on_nixos() -> bool:
    """Whether this host runs NixOS."""
    return (ROOT / "etc/NIXOS").exists()


PENDING_DIR = ROOT / "var/lib/nix-config/arch"


def decorated(stream: TextIO) -> bool:
    """Whether `stream` is a terminal that takes colors and progress bars."""
    return (
        stream.isatty()
        and os.environ.get("TERM", "dumb") != "dumb"
        and "NO_COLOR" not in os.environ
        and not os.environ.get("CI")
    )


def styled(text: str, code: str, *, stream: TextIO | None = None) -> str:
    """Use native terminal colors while keeping redirected output plain."""
    enabled = decorated(sys.stdout if stream is None else stream)
    return f"\033[{code}m{text}\033[0m" if enabled else text


class Usage(Exception):
    """Invalid arguments: print usage and exit 2."""


class Refusal(Exception):
    """A precondition failed: print the message and exit 2."""


def stage_without_commit(flake: Path, name: str) -> None:
    """Stage `name` in a Git checkout without a commit; there the index holds
    the version that `nacre install` compares. Raise `Refusal` when Git
    refuses, such as for an ignored file."""

    def git(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", "-C", str(flake), *args],
            capture_output=True,
            text=True,
            check=False,
        )

    if (
        git("rev-parse", "--is-inside-work-tree").returncode != 0
        or git("rev-parse", "--verify", "--quiet", "HEAD").returncode == 0
    ):
        return
    added = git("add", "--", name)
    if added.returncode != 0:
        reason = (added.stderr.strip().splitlines() or [f"exit {added.returncode}"])[0]
        raise Refusal(f"git cannot stage {name}, so Nix cannot read it: {reason}")


def config_home() -> Path:
    """`$XDG_CONFIG_HOME`, or `~/.config`."""
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")


def state_home() -> Path:
    """`$XDG_STATE_HOME`, or `~/.local/state`."""
    return Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")


def revision(flake: Path) -> str:
    """`git describe --always --dirty` of the checkout, or `unknown`."""
    result = subprocess.run(
        ["git", "-C", str(flake), "describe", "--always", "--dirty"],
        capture_output=True,
        text=True,
        check=False,
    )
    return result.stdout.strip() if result.returncode == 0 else "unknown"


def now() -> str:
    """The local time, as an ISO timestamp with offset."""
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def query(*argv: str) -> str | None:
    """A read-only probe's output, or None when it fails or is not installed."""
    try:
        result = subprocess.run(argv, capture_output=True, text=True, check=False)
    except OSError:
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def parse_time(text: str) -> datetime.datetime:
    """An ISO date or time; one without an offset is local time."""
    try:
        when = datetime.datetime.fromisoformat(text)
    except ValueError:
        raise Refusal(f"not an ISO date or time: {text}") from None
    return when if when.tzinfo else when.astimezone()


def pending_work() -> list[str]:
    """Names of the deployment actions that an interruption left pending."""
    return sorted(marker.stem for marker in PENDING_DIR.glob("*.pending"))
