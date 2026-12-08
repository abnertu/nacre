"""packages: every declared package with its manager and state, unmanaged
explicit native packages, and packages that two managers install."""

from __future__ import annotations

import json
import os
import pwd
import subprocess
from dataclasses import dataclass
from typing import TypedDict, cast

from .common import ROOT, Refusal, on_nixos, query, styled
from .generations import profile
from .machine import Machine

MANAGERS = {
    "pacman": "pacman",
    "aur": "AUR",
    "lizardbyte": "LizardByte",
    "home-manager": "Home Manager",
    "nixos": "NixOS",
}
COLUMNS = ("NAME", "NATIVE", "MANAGER", "OWNER", "KIND", "STATE")


class Row(TypedDict):
    """One manifest entry, as `lib.packageManifest` of the machine flake gives it."""

    name: str
    native: str | None
    manager: str
    owner: str
    kind: str
    hold: bool
    homes: list[str]


ROW_KEYS = set(Row.__annotations__)


class ManifestError(Exception):
    """The manifest did not evaluate, or has an unknown shape."""

    def __init__(self, message: str, status: int = 2):
        super().__init__(message)
        self.status = status


# The manifests that this process evaluated, by target and Nix arguments.
_manifests: dict[tuple[str, ...], list[Row]] = {}


def load_manifest(machine: Machine, *, capture: bool) -> list[Row]:
    """Evaluate the package manifest of the checkout, once for each process.

    With `capture`, Nix's diagnostic goes into the ManifestError; otherwise
    Nix prints it, and the error carries the exit status only.
    """
    key = (machine.target("lib.packageManifest"), *machine.nix_args)
    if key not in _manifests:
        _manifests[key] = evaluate_manifest(machine, capture=capture)
    return _manifests[key]


def evaluate_manifest(machine: Machine, *, capture: bool) -> list[Row]:
    result = subprocess.run(
        [
            "nix",
            "eval",
            "--json",
            *machine.nix_args,
            machine.target("lib.packageManifest"),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE if capture else None,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        message = (result.stderr or "").strip().splitlines()
        raise ManifestError(
            message[-1] if message else "the package manifest did not evaluate",
            result.returncode,
        )
    try:
        rows: object = json.loads(result.stdout)
    except json.JSONDecodeError:
        raise ManifestError("the package manifest is not JSON") from None
    if not isinstance(rows, list) or not all(
        isinstance(row, dict) and set(cast(dict[str, object], row)) == ROW_KEYS
        for row in cast(list[object], rows)
    ):
        raise ManifestError("the package manifest has an unknown shape")
    return cast(list[Row], rows)


def lines(*argv: str) -> set[str] | None:
    """The output lines of a read-only probe, or None when it fails."""
    output = query(*argv)
    return None if output is None else set(output.split())


def home_names(file: str = "nacre-packages.json") -> set[str] | None:
    """The names that a file of the active home generation lists, or None
    without one: Nacre's Nix packages, or with nacre-home-packages.json the
    packages that the home installs outside Nacre's entries."""
    try:
        text = (profile().resolve() / file).read_text()
    except OSError:
        return None
    names: object = json.loads(text)
    return set(cast(list[str], names)) if isinstance(names, list) else None


def system_names() -> set[str]:
    """The logical names of the current NixOS system's packages."""
    try:
        text = (ROOT / "run/current-system/nacre-packages.json").read_text()
    except OSError:
        return set()
    names: object = json.loads(text)
    return set(cast(list[str], names)) if isinstance(names, list) else set()


@dataclass
class State:
    """What pacman or the current NixOS system, and the active home generation hold."""

    installed: set[str]
    explicit: set[str]
    foreign: set[str]
    home: set[str] | None
    home_extra: set[str] | None
    user: str
    system: set[str]

    @classmethod
    def probe(cls) -> State:
        nixos = on_nixos()
        return cls(
            installed=set() if nixos else lines("pacman", "-Qq") or set(),
            explicit=set() if nixos else lines("pacman", "-Qqe") or set(),
            foreign=set() if nixos else lines("pacman", "-Qqm") or set(),
            home=home_names(),
            home_extra=home_names("nacre-home-packages.json"),
            user=pwd.getpwuid(os.getuid()).pw_name,
            system=system_names() if nixos else set(),
        )

    def in_home(self, row: Row) -> bool:
        names = self.home_extra if row["kind"] == "home" else self.home
        return names is not None and row["name"] in names

    def describe(self, row: Row) -> str:
        """installed or missing; for Home Manager, in this home, pending or not in this home."""
        if row["manager"] == "nixos":
            return "installed" if row["name"] in self.system else "pending"
        if row["manager"] != "home-manager":
            return "installed" if row["native"] in self.installed else "missing"
        if self.in_home(row):
            return "in this home"
        return "pending" if self.user in row["homes"] else "not in this home"


def duplicates(rows: list[Row], state: State) -> list[tuple[str, str]]:
    """Entries that another manager installs explicitly, with the reason."""
    found: list[tuple[str, str]] = []
    for row in rows:
        native = row["native"]
        if native is None or native not in state.explicit:
            continue
        if row["manager"] == "home-manager" and state.in_home(row):
            found.append(
                (row["name"], f"Home Manager in this home and pacman {native}")
            )
        elif row["manager"] == "aur" and native not in state.foreign:
            found.append(
                (row["name"], f"AUR entry {native} installed from a repository")
            )
        elif row["manager"] == "pacman" and native in state.foreign:
            found.append((row["name"], f"pacman entry {native} installed as foreign"))
    return found


def unmanaged(rows: list[Row], state: State) -> list[str]:
    """Explicit native packages that no entry declares."""
    declared = {row["native"] for row in rows}
    return sorted(state.explicit - declared)


def table(records: list[tuple[str, ...]]) -> list[str]:
    """Rows padded to the width of each column."""
    widths = [max(len(record[i]) for record in records) for i in range(len(records[0]))]
    return [
        "  ".join(
            cell.ljust(width) for cell, width in zip(record, widths, strict=True)
        ).rstrip()
        for record in records
    ]


def report(rows: list[Row], state: State) -> dict[str, object]:
    """The package report as one JSON object. NixOS has no pacman state."""
    nixos = on_nixos()
    return {
        "packages": [
            {
                "name": row["name"],
                "native": row["native"],
                "manager": row["manager"],
                "owner": row["owner"],
                "kind": row["kind"],
                "hold": row["hold"],
                "state": state.describe(row),
            }
            for row in rows
        ],
        "unmanaged": None if nixos else unmanaged(rows, state),
        "duplicates": None
        if nixos
        else [
            {"name": name, "reason": reason} for name, reason in duplicates(rows, state)
        ],
    }


def packages(machine: Machine, *, as_json: bool = False) -> int:
    """Print every package, then the unmanaged and duplicate ones."""
    try:
        rows = sorted(
            load_manifest(machine, capture=False), key=lambda row: row["name"]
        )
    except ManifestError as error:
        if error.status != 2:
            # Nix has printed its diagnostic.
            return error.status
        raise Refusal(str(error)) from None
    state = State.probe()
    if as_json:
        print(json.dumps(report(rows, state), indent=2))
        return 0
    records = [COLUMNS] + [
        (
            row["name"],
            row["native"] or "-",
            MANAGERS.get(row["manager"], row["manager"]),
            row["owner"],
            row["kind"],
            state.describe(row),
        )
        for row in rows
    ]
    header, *body = table(records)
    print(styled(header, "1;36"))
    print("\n".join(body))
    # Unmanaged and duplicate packages compare pacman state, which NixOS lacks.
    if on_nixos():
        return 0
    extra = unmanaged(rows, state)
    print("\n" + styled(f"Unmanaged ({len(extra)})", "1;36"))
    for name in extra:
        print(f"  {name}")
    found = duplicates(rows, state)
    print("\n" + styled(f"Duplicates ({len(found)})", "1;36"))
    for record in table(found) if found else []:
        print(f"  {record}")
    return 0
