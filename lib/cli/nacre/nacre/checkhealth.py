"""checkhealth: report the problems that need attention; it changes nothing."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import cast
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

from .aur import lock_path, read_lock, vercmp
from .common import ROOT, Refusal, config_home, on_nixos, pending_work, query, revision
from .generations import current_generation, link
from .machine import Machine, last_switch
from .packages import ManifestError, State, duplicates, load_manifest

# Home Manager and editors leave these beside a file that was in the way.
BACKUP_SUFFIXES = (".bak", ".backup", ".orig", ".old")
# Statuses of noctalia-config (modules/noctalia/preferences/sync.py).
NOCTALIA_DISABLED = 4
NOCTALIA_UNCAPTURED = 3
"""`noctalia-config capture --check` status for uncaptured GUI changes."""
MIRROR_TIMEOUT = 5
"""Seconds that a mirror has to connect and to answer each read."""
MIRROR_MAX_AGE = 86400
"""Seconds after its last sync that a mirror counts as stale."""


@dataclass(frozen=True)
class Finding:
    """One checkhealth line: a problem, or the healthy state when there is none."""

    label: str
    problem: str | None
    fine: str


def checkhealth(machine: Machine) -> int:
    """Print one line for each check; return 1 if any found a problem."""
    checks: list[Callable[[Machine], Finding]] = (
        [
            check_system_revision,
            check_booted_kernel,
            check_failed_units,
            check_idle_units,
            check_noctalia,
            check_backups,
            check_development,
        ]
        if on_nixos()
        else [
            check_switch,
            check_pending,
            check_kernel,
            check_failed_units,
            check_idle_units,
            check_noctalia,
            check_backups,
            check_development,
            check_packages,
            check_patched,
            check_mirrors,
            check_aur,
        ]
    )
    problems = 0
    for check in checks:
        finding = check(machine)
        problems += finding.problem is not None
        state = "warn" if finding.problem else "ok"
        print(f"{state:<5} {finding.label:<9} {finding.problem or finding.fine}")
    return 1 if problems else 0


def check_switch(machine: Machine) -> Finding:
    """Whether the checkout matches the last recorded switch."""
    current = revision(machine.flake)
    last = last_switch()
    switched = last[1] if last is not None else None
    if switched is None:
        problem = "no switch recorded by nacre; run nacre switch"
    elif switched != current or current.endswith("-dirty"):
        problem = (
            f"checkout is at {current}, last switch was from {switched}; "
            "run nacre switch"
        )
    else:
        problem = None
    return Finding("switch", problem, f"checkout matches the last switch ({current})")


def check_system_revision(machine: Machine) -> Finding:
    """Whether the current NixOS system was built from the checkout's commit."""
    head = query("git", "-C", str(machine.flake), "rev-parse", "HEAD") or "unknown"
    # Untracked files do not count, as for Nix's dirtyRev and git describe --dirty.
    dirty = bool(
        query(
            "git",
            "-C",
            str(machine.flake),
            "status",
            "--porcelain",
            "--untracked-files=no",
        )
    )
    built = query("nixos-version", "--configuration-revision") or ""
    if not built:
        problem = (
            "the current system records no revision; "
            "pass self to nacre.lib.mkFlake in flake.nix, then run nacre switch"
        )
    elif built != head:
        problem = f"checkout is at {head}, the current system is from {built}; run nacre switch"
    elif dirty:
        problem = (
            "the checkout has uncommitted changes; commit them, then run nacre switch"
        )
    else:
        problem = None
    if problem and dirty and built != head:
        problem += "; the checkout also has uncommitted changes"
    return Finding(
        "switch", problem, f"the current system is from the checkout ({head})"
    )


def check_booted_kernel(_: Machine) -> Finding:
    """Whether the booted kernel is the current system's kernel."""
    current = (ROOT / "run/current-system/kernel").resolve()
    booted = (ROOT / "run/booted-system/kernel").resolve()
    problem = (
        f"booted kernel {booted} differs from the current system's {current}; reboot"
        if current != booted
        else None
    )
    return Finding("kernel", problem, "the booted kernel is current")


def check_pending(_: Machine) -> Finding:
    """Whether an interrupted deployment left pending work."""
    pending = pending_work()
    problem = (
        f"interrupted: {' '.join(pending)}; rerun the interrupted command"
        if pending
        else None
    )
    return Finding("pending", problem, "no interrupted work")


def check_kernel(_: Machine) -> Finding:
    """Whether the running kernel still has its modules installed."""
    kernel = query("uname", "-r")
    missing = kernel and not (ROOT / "usr/lib/modules" / kernel).is_dir()
    problem = f"running {kernel} has no installed modules; reboot" if missing else None
    return Finding("kernel", problem, f"running {kernel}")


def check_failed_units(_: Machine) -> Finding:
    """Whether a system or user unit has failed."""
    failed = [
        *units("--failed"),
        *(f"{unit} (user)" for unit in units("--user", "--failed")),
    ]
    problem = f"failed units: {' '.join(failed)}" if failed else None
    return Finding("failed", problem, "no failed units")


def check_idle_units(_: Machine) -> Finding:
    """Whether an enabled home unit has never started."""
    idle = idle_home_units()
    problem = (
        f"enabled but never started: {' '.join(idle)}; start them or log in again"
        if idle
        else None
    )
    return Finding("started", problem, "every enabled home unit has started")


def check_noctalia(machine: Machine) -> Finding:
    """Whether Noctalia's GUI preferences drifted from the reviewed snapshot."""
    managed, uncaptured = noctalia_drift(machine.flake, machine.overrides)
    fine = (
        "GUI preferences match the declaration"
        if managed
        else "Noctalia preferences are unmanaged"
    )
    return Finding("noctalia", uncaptured, fine)


def check_backups(_: Machine) -> Finding:
    """Whether backup files sit beside files that the home generation manages."""
    leftovers = backup_leftovers()
    problem = (
        f"backups beside managed files: {' '.join(leftovers)}" if leftovers else None
    )
    return Finding("leftover", problem, "no backups beside managed files")


def check_development(_: Machine) -> Finding:
    """Whether each home file that links to a local path finds its source."""
    links = development_links()
    missing = [
        f"{managed} -> {source}"
        for managed, source in links
        if not Path(source).exists()
    ]
    problem = f"missing development sources: {' '.join(missing)}" if missing else None
    fine = (
        f"{len(links)} home files link to local paths"
        if links
        else "no development links"
    )
    return Finding("develop", problem, fine)


def check_packages(machine: Machine) -> Finding:
    """Whether two managers install one declared package."""
    try:
        rows = load_manifest(machine, capture=True)
    except ManifestError as error:
        return Finding("packages", f"cannot read the package manifest: {error}", "")
    found = duplicates(rows, State.probe())
    # A home row shares its name with a declared row and has no native name.
    natives = {row["name"]: row["native"] for row in rows if row["kind"] != "home"}
    advice = [f"{name} ({removal(natives[name] or name)})" for name, _ in sorted(found)]
    problem = (
        f"installed by two managers: {'; '.join(advice)}; see nacre packages"
        if advice
        else None
    )
    return Finding("packages", problem, "no package has two managers")


def check_aur(machine: Machine) -> Finding:
    """Whether each declared AUR package has a lock entry and its locked version."""
    try:
        rows = load_manifest(machine, capture=True)
    except ManifestError as error:
        return Finding("aur", f"cannot read the package manifest: {error}", "")
    try:
        lock = read_lock(lock_path(machine))
    except Refusal as error:
        return Finding("aur", str(error), "")
    declared = {
        row["native"] or row["name"]: row["hold"]
        for row in rows
        if row["manager"] == "aur"
    }
    unlocked = sorted(set(declared) - set(lock))
    drifted = sorted(
        f"{name} {installed} (locked {lock[name]['version']})"
        for name, held in declared.items()
        if name in lock and not held
        for installed in [installed_version(name)]
        if installed is not None and installed != lock[name]["version"]
    )
    problems = (
        [f"no aur.lock entry for {' '.join(unlocked)}; run nacre upgrade aur"]
        if unlocked
        else []
    ) + (
        [f"not the locked version: {'; '.join(drifted)}; run nacre upgrade system"]
        if drifted
        else []
    )
    return Finding("aur", "; ".join(problems) or None, "AUR packages match aur.lock")


def installed_version(name: str) -> str | None:
    """The installed version of a pacman package, or None."""
    output = query("pacman", "-Q", name)
    return output.split()[1] if output else None


def check_patched(machine: Machine) -> Finding:
    """Whether each patched package of the checkout is installed and still fits its repository."""
    result = subprocess.run(
        [
            "nix",
            "eval",
            "--json",
            *machine.nix_args,
            machine.target("lib.configuration.arch.patched"),
            "--apply",
            "map (p: { inherit (p) name version marker; })",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        lines = result.stderr.strip().splitlines()
        return Finding(
            "patched",
            f"cannot read the patched packages: {lines[-1] if lines else 'nix eval failed'}",
            "",
        )
    problems: list[str] = []
    patched: list[dict[str, str]] = json.loads(result.stdout)
    for package in patched:
        name, version = package["name"], package["version"]
        installed = query("pacman", "-Q", name)
        marker = ROOT / "usr/share" / name / "nacre-source"
        source = marker.read_text().strip() if marker.is_file() else None
        if installed != f"{name} {version}" or source != package["marker"]:
            problems.append(
                f"{name} is not the declared build {version}; run nacre upgrade system"
            )
            continue
        # The patched build follows one repository release, such as 5.6.0-2 for 5.6.0-2.1.
        follows = version.rpartition(".")[0]
        # -dd leaves out the dependencies that a sync of `name` would add.
        repository = query("pacman", "-Sddp", "--print-format", "%v", name) or follows
        order = vercmp(repository, follows)
        if order > 0:
            problems.append(
                f"{name}: the repository has {repository}, the patch follows {follows}; "
                f"adopt a Nacre that follows {repository}, "
                "or set desktop.noctalia.patch = false"
            )
        elif order < 0:
            # An archive date can lag the release that the build follows.
            problems.append(
                f"{name}: the repository has the older {repository}, "
                f"the patch follows {follows}; "
                f"run nacre upgrade system later, when the repository has {follows}"
            )
    return Finding(
        "patched",
        "; ".join(problems) or None,
        "patched packages match the declaration"
        if patched
        else "no patched package is declared",
    )


def check_mirrors(machine: Machine) -> Finding:
    """Whether each declared mirror answers and synced within a day."""
    result = subprocess.run(
        [
            "nix",
            "eval",
            "--json",
            *machine.nix_args,
            machine.target("lib.configuration.arch.mirrors"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        lines = result.stderr.strip().splitlines()
        return Finding(
            "mirrors",
            f"cannot read the declared mirrors: {lines[-1] if lines else 'nix eval failed'}",
            "",
        )
    mirrors: list[str] = json.loads(result.stdout)
    if not mirrors:
        return Finding("mirrors", None, "no mirror is declared")
    roots = [mirror.split("$repo", 1)[0].rstrip("/") for mirror in mirrors]
    with ThreadPoolExecutor(max_workers=len(roots)) as pool:
        problems = [
            f"{root} ({problem})"
            for root, problem in zip(
                roots, pool.map(mirror_problem, roots), strict=True
            )
            if problem is not None
        ]
    advice = "replace it" if len(problems) == 1 else "replace them"
    return Finding(
        "mirrors",
        f"{'; '.join(problems)}; {advice} in arch.mirrors" if problems else None,
        "each declared mirror answers and synced within a day",
    )


def mirror_problem(root: str) -> str | None:
    """Why the mirror at ROOT fails or is stale, from its lastsync file."""
    try:
        with urlopen(f"{root}/lastsync", timeout=MIRROR_TIMEOUT) as response:
            body = cast("bytes", response.read(64)).decode().strip()
    except HTTPError as error:
        return str(error)
    except URLError as error:
        return str(error.reason)
    except (OSError, ValueError) as error:
        return str(error) or type(error).__name__
    try:
        synced = int(body)
    except ValueError:
        return f"lastsync is not a Unix time: {body[:20]!r}"
    age = int(time.time()) - synced
    if age <= MIRROR_MAX_AGE:
        return None
    hours = age // 3600
    return (
        f"last synced {hours // 24} days ago"
        if hours >= 48
        else f"last synced {hours} hours ago"
    )


def removal(native: str) -> str:
    """The command that removes the native copy, or the packages that need it."""
    # pacman translates its labels unless LC_ALL=C.
    info = query("env", "LC_ALL=C", "pacman", "-Qi", native) or ""
    required: list[str] = []
    for line in info.splitlines():
        if line.startswith("Required By"):
            required = line.split(":", 1)[1].split()
    if not required or required == ["None"]:
        return f"pacman -Rns {native}"
    return f"{native} is required by {' '.join(required)}"


def units(*selection: str) -> list[str]:
    """Unit names that `systemctl SELECTION` lists."""
    listing: object = json.loads(
        query("systemctl", *selection, "--output=json") or "[]"
    )
    entries = cast("list[object]", listing) if isinstance(listing, list) else []
    return [
        str(cast("dict[str, object]", entry).get("unit"))
        for entry in entries
        if isinstance(entry, dict)
    ]


def idle_home_units() -> list[str]:
    """Units that the home generation enables under an active target but that
    never started, as when activation adds them to a running session."""
    wanted = wanted_home_units()
    if not wanted:
        return []
    shown = query(
        "systemctl",
        "--user",
        "show",
        "--property=Id,ActiveState,InactiveExitTimestampMonotonic",
        *wanted,
    )
    idle: list[str] = []
    for block in (shown or "").split("\n\n"):
        fields = dict(line.split("=", 1) for line in block.splitlines() if "=" in line)
        running = fields.get("ActiveState") in ("active", "activating", "reloading")
        if not running and fields.get("InactiveExitTimestampMonotonic") == "0":
            idle.append(fields.get("Id", "?"))
    return idle


def wanted_home_units() -> list[str]:
    """Store-linked units in the .wants directories of active user targets."""
    wanted: list[str] = []
    for wants in sorted((config_home() / "systemd/user").glob("*.target.wants")):
        target = wants.name.removesuffix(".wants")
        if query("systemctl", "--user", "is-active", target) != "active":
            continue
        wanted += sorted(
            unit.name
            for unit in wants.iterdir()
            if unit.is_symlink() and os.readlink(unit).startswith("/nix/store/")
        )
    return wanted


def noctalia_drift(flake: Path, overrides: list[str]) -> tuple[bool, str | None]:
    """Whether preferences are managed and which GUI changes need review."""
    if shutil.which("noctalia-config") is None:
        projected = config_home() / "noctalia/config.toml"
        if projected.is_symlink() and str(projected.resolve()).startswith(
            "/nix/store/"
        ):
            return True, "noctalia-config is not installed; run nacre switch"
        return False, None
    result = subprocess.run(
        ["noctalia-config", "capture", "--check", "--repo", str(flake), *overrides],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode in (0, NOCTALIA_DISABLED):
        return result.returncode == 0, None
    if result.returncode == NOCTALIA_UNCAPTURED:
        # noctalia-config names the changed sections and the command to run.
        return True, result.stdout.strip()
    return True, "could not compare; run nacre noctalia capture --dry-run"


def development_links() -> list[tuple[str, str]]:
    """Home files of the active generation that resolve outside the store."""
    current = current_generation()
    if current is None:
        return []
    files = link(current) / "home-files"
    found: list[tuple[str, str]] = []
    for directory, subdirectories, names in os.walk(files):
        for name in [*names, *subdirectories]:
            path = Path(directory, name)
            source = os.path.realpath(path)
            if path.is_symlink() and not source.startswith("/nix/store/"):
                found.append((f"~/{path.relative_to(files)}", source))
    return sorted(found)


def backup_leftovers() -> list[str]:
    """Backup paths in the home beside files that the active generation manages."""
    current = current_generation()
    if current is None:
        return []
    files = link(current) / "home-files"
    found: list[str] = []
    for directory, subdirectories, names in os.walk(files):
        for name in [*names, *subdirectories]:
            managed = Path(directory, name).relative_to(files)
            for suffix in BACKUP_SUFFIXES:
                if (Path.home() / f"{managed}{suffix}").exists():
                    found.append(f"~/{managed}{suffix}")
    return sorted(found)
