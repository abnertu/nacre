"""packages: every declared package with its manager and state, unmanaged
explicit native packages, and packages that two managers install."""

from __future__ import annotations

import json
import os
import pwd
import subprocess
from dataclasses import dataclass
from typing import TypedDict, cast

from .common import Refusal, query, styled
from .generations import profile
from .machine import Machine

MANAGERS = {"pacman": "pacman", "aur": "AUR", "lizardbyte": "LizardByte", "nix": "Nix"}
COLUMNS = ("NAME", "SOURCE", "NATIVE", "MANAGER", "OWNER", "KIND", "STATE")


class Row(TypedDict):
    """One manifest entry, as `lib.packageManifest` of the machine flake gives it."""

    name: str
    source: str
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


def load_manifest(machine: Machine, *, capture: bool) -> list[Row]:
    """Evaluate the package manifest of the checkout.

    With `capture`, Nix's diagnostic goes into the ManifestError; otherwise
    Nix prints it, and the error carries the exit status only.
    """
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


def home_names() -> set[str] | None:
    """The Nix packages of the active home generation, or None without one."""
    try:
        text = (profile().resolve() / "nacre-packages.json").read_text()
    except OSError:
        return None
    names: object = json.loads(text)
    return set(cast(list[str], names)) if isinstance(names, list) else None


@dataclass
class State:
    """What pacman and the active home generation hold."""

    installed: set[str]
    explicit: set[str]
    foreign: set[str]
    home: set[str] | None
    user: str

    @classmethod
    def probe(cls) -> State:
        return cls(
            installed=lines("pacman", "-Qq") or set(),
            explicit=lines("pacman", "-Qqe") or set(),
            foreign=lines("pacman", "-Qqm") or set(),
            home=home_names(),
            user=pwd.getpwuid(os.getuid()).pw_name,
        )

    def in_home(self, row: Row) -> bool:
        return self.home is not None and row["name"] in self.home

    def describe(self, row: Row) -> str:
        """installed or missing; for Nix, in this home, pending or not in this home."""
        if row["manager"] != "nix":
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
        if row["manager"] == "nix" and state.in_home(row):
            found.append((row["name"], f"Nix in this home and pacman {native}"))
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


def packages(machine: Machine) -> int:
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
    records = [COLUMNS] + [
        (
            row["name"],
            row["source"],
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
    extra = unmanaged(rows, state)
    print("\n" + styled(f"Unmanaged ({len(extra)})", "1;36"))
    for name in extra:
        print(f"  {name}")
    found = duplicates(rows, state)
    print("\n" + styled(f"Duplicates ({len(found)})", "1;36"))
    for record in table(found) if found else []:
        print(f"  {record}")
    return 0
