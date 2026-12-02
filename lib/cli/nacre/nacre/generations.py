"""System and home generations: list the system ones and roll back to one.

Each deployment registers a system generation: the NixOS system profile, or
on Arch the nix-config-system profile, whose generations are the deployments.
A system generation embeds its home generation, so a rollback restores both.
"""

from __future__ import annotations

import datetime
import os
import re
import subprocess
import sys
from pathlib import Path

from .common import ROOT, Usage, on_nixos, state_home

GENERATION_LINK = re.compile(r"home-manager-(\d+)-link")


def profile() -> Path:
    """The Home Manager profile link of this user."""
    return state_home() / "nix/profiles/home-manager"


def link(number: int) -> Path:
    """The profile link of generation `number`."""
    return profile().parent / f"home-manager-{number}-link"


def generations() -> list[int]:
    """The numbers of every home generation, oldest first."""
    numbers: list[int] = []
    for candidate in profile().parent.glob(profile().name + "-*-link"):
        match = GENERATION_LINK.fullmatch(candidate.name)
        if match and candidate.is_symlink():
            numbers.append(int(match[1]))
    return sorted(numbers)


def current_generation() -> int | None:
    """The active home generation, or None when there is none."""
    try:
        target = os.readlink(profile())
    except OSError:
        return None
    match = GENERATION_LINK.fullmatch(Path(target).name)
    return int(match[1]) if match else None


SYSTEM_LINK = re.compile(r"(system|nix-config-system)-(\d+)-link")


def system_profile() -> Path:
    """The profile whose generations are the deployed systems."""
    name = "system" if on_nixos() else "nix-config-system"
    return ROOT / "nix/var/nix/profiles" / name


def system_link(number: int) -> Path:
    profile = system_profile()
    return profile.parent / f"{profile.name}-{number}-link"


def system_generations() -> list[int]:
    """The numbers of every system generation, oldest first."""
    profile = system_profile()
    numbers: list[int] = []
    for candidate in profile.parent.glob(profile.name + "-*-link"):
        match = SYSTEM_LINK.fullmatch(candidate.name)
        if match and match[1] == profile.name and candidate.is_symlink():
            numbers.append(int(match[2]))
    return sorted(numbers)


def current_system_generation() -> int | None:
    try:
        target = os.readlink(system_profile())
    except OSError:
        return None
    match = SYSTEM_LINK.fullmatch(Path(target).name)
    return int(match[2]) if match else None


def list_generations() -> int:
    """Print each system generation with its time; mark the active one."""
    current = current_system_generation()
    for number in system_generations():
        when = datetime.datetime.fromtimestamp(system_link(number).lstat().st_mtime)
        marker = "*" if number == current else " "
        print(f"{marker} {number:4}  {when.strftime('%F %T')}")
    return 0


def rollback(requested: str | None) -> int:
    """Switch to system generation `requested`, or the one before the active one.

    The switch registers the target as the newest generation, as a deployment
    does. Return 1 when there is no such generation.
    """
    target = rollback_target(requested)
    if target is None or not system_link(target).is_symlink():
        current = current_system_generation()
        wanted = target if target is not None else f"before {current}"
        print(f"nacre: no system generation {wanted} to roll back to", file=sys.stderr)
        return 1
    path = system_link(target).resolve()
    print(f"Switching to system generation {target}.", file=sys.stderr)
    if on_nixos():
        profile = str(system_profile())
        subprocess.run(
            ["sudo", "nix-env", "-p", profile, "--set", str(path)], check=True
        )
        # As the deployment does: a transient unit survives session restarts.
        command = [
            "sudo",
            "systemd-run",
            "--collect",
            "--no-ask-password",
            "--pipe",
            "--quiet",
            "--service-type=exec",
            "--unit=nacre-switch-to-configuration",
            "--wait",
            str(path / "bin/switch-to-configuration"),
            "switch",
        ]
        return subprocess.run(command, check=False).returncode
    # An Arch generation is a deployment: its one program switches to it, and
    # --update installs the packages of its locked archive date.
    programs = sorted((path / "bin").iterdir())
    if len(programs) != 1:
        print(f"nacre: system generation {target} has no deployment", file=sys.stderr)
        return 1
    os.execv(programs[0], [str(programs[0]), "--update"])


def rollback_target(requested: str | None) -> int | None:
    """The generation that a rollback activates."""
    if requested is not None:
        if not requested.isdigit():
            raise Usage
        return int(requested)
    current = current_system_generation()
    earlier = [
        number for number in system_generations() if current is None or number < current
    ]
    return earlier[-1] if earlier else None
