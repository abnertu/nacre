"""NixOS runtime withdrawal: sysctl keys and kernel modules, as on Arch.

NixOS activation runs this before units restart, so systemd-sysctl and
systemd-modules-load apply the declared values afterwards. A withdrawn
sysctl key gets its value before Nacre back; a module that Nacre loaded is
unloaded when nothing uses it. Usage: runtime.py MANIFEST [--dry-run].
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import TypedDict, cast

STATE = Path("/var/lib/nix-config/nixos/runtime.json")
SYSCTL = Path("/proc/sys")
MODULES = Path("/sys/module")


class Manifest(TypedDict):
    sysctl: dict[str, str]
    kernelModules: list[str]


class SysctlRecord(TypedDict):
    applied: str
    previous: str


class State(TypedDict):
    sysctl: dict[str, SysctlRecord]
    modules: list[str]


def sysctl_path(key: str) -> Path:
    return SYSCTL / key.replace(".", "/")


def read_sysctl(key: str) -> str | None:
    """The live value with whitespace collapsed, as `sysctl -n` prints it."""
    try:
        return " ".join(sysctl_path(key).read_text().split())
    except OSError:
        return None


def load_state() -> State:
    if not STATE.exists():
        return {"sysctl": {}, "modules": []}
    try:
        value = json.loads(STATE.read_text())
    except ValueError:
        sys.exit(f"{STATE} is corrupt; inspect it, then restore it or remove it")
    if not isinstance(value, dict) or set(cast("dict[str, object]", value)) != {
        "sysctl",
        "modules",
    }:
        sys.exit(f"{STATE} has an unknown format")
    return cast(State, value)


def save_state(state: State) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    temporary = STATE.with_suffix(".tmp")
    temporary.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n")
    os.replace(temporary, STATE)


def module_users(name: str) -> str | None:
    """The refcnt of a loaded module, or None when it is not loaded."""
    directory = MODULES / name
    if not directory.is_dir():
        return None
    refcnt = directory / "refcnt"
    return refcnt.read_text().strip() if refcnt.is_file() else "0"


def withdraw_sysctl(state: State, declared: dict[str, str], dry_run: bool) -> None:
    """Write the value before Nacre back to each withdrawn key it still holds."""
    for key, record in list(state["sysctl"].items()):
        if key in declared:
            continue
        if read_sysctl(key) == record["applied"]:
            print(f"sysctl {key}: {record['applied']} -> {record['previous']}")
            if not dry_run:
                sysctl_path(key).write_text(record["previous"] + "\n")
        del state["sysctl"][key]


def record_sysctl(state: State, declared: dict[str, str]) -> None:
    """Record each declared key before systemd-sysctl changes it."""
    for key, value in declared.items():
        record = state["sysctl"].get(key)
        current = read_sysctl(key)
        if record is not None:
            record["applied"] = value
        elif current is not None:
            state["sysctl"][key] = {"applied": value, "previous": current}


def withdraw_modules(state: State, declared: list[str], dry_run: bool) -> None:
    """Unload each withdrawn module that Nacre loaded, unless it is in use."""
    for module in list(state["modules"]):
        if module in declared:
            continue
        users = module_users(module)
        if users not in (None, "0"):
            print(f"kernel module {module} is in use; it stays loaded until reboot")
            continue
        if users == "0":
            print(f"unload kernel module {module}")
            if not dry_run:
                subprocess.run(["modprobe", "-r", module], check=True)
        state["modules"].remove(module)


def reconcile(manifest: Manifest, dry_run: bool) -> None:
    state = load_state()
    withdraw_sysctl(state, manifest["sysctl"], dry_run)
    withdraw_modules(state, manifest["kernelModules"], dry_run)
    if dry_run:
        return
    record_sysctl(state, manifest["sysctl"])
    state["modules"] += [
        module
        for module in manifest["kernelModules"]
        if module not in state["modules"] and module_users(module) is None
    ]
    save_state(state)


def main() -> None:
    arguments = sys.argv[1:]
    dry_run = "--dry-run" in arguments
    paths = [argument for argument in arguments if argument != "--dry-run"]
    if len(paths) != 1:
        sys.exit("usage: runtime.py MANIFEST [--dry-run]")
    manifest = cast(Manifest, json.loads(Path(paths[0]).read_text()))
    reconcile(manifest, dry_run)


if __name__ == "__main__":
    main()
