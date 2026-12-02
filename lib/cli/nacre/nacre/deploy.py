"""plan, switch, update, uninstall and forget: build the deployment and run it."""

from __future__ import annotations

import datetime
import re
import subprocess
import sys
from pathlib import Path

from .checkhealth import checkhealth
from .common import now, revision
from .machine import Machine, append_record, write_record

FLAGS = {"plan": ["--plan"], "update": ["--update"], "uninstall": ["--uninstall"]}


def deploy(machine: Machine, mode: str) -> int:
    """Build #deployment and run it in `mode`; return its exit status.

    A successful switch or update records the checkout revision. An update
    also runs checkhealth afterwards, because kernels, units and replaced files
    change then; the update's own exit status stays the result.
    """
    status, artifact = machine.build_deployment()
    if status != 0:
        return status
    if mode == "update":
        # Recorded before running: a stopped update has still upgraded packages.
        append_record("updates", now())
    status = run_deployment(machine, artifact, mode)
    if status == 0 and mode in ("switch", "update"):
        write_record("last-switch", f"{now()} {revision(machine.flake)} {artifact}")
    if mode == "update":
        print("\nAfter the update:", file=sys.stderr)
        sys.stderr.flush()
        checkhealth(machine)
    return status


SNAPSHOT = re.compile(r'^(\s*arch\.snapshot\s*=\s*")(\d{4}-\d{2}-\d{2})(";)', re.M)


def advance_snapshot(machine: Machine) -> None:
    """Move the locked Arch Linux Archive date in configuration.nix to yesterday.

    Yesterday, in UTC, is the newest date that the archive has completed. A
    configuration without exactly one such line stays as it is.
    """
    path = machine.flake / "configuration.nix"
    text = path.read_text() if path.is_file() else ""
    found = SNAPSHOT.findall(text)
    date = (
        datetime.datetime.now(datetime.UTC).date() - datetime.timedelta(days=1)
    ).isoformat()
    if len(found) != 1 or found[0][1] >= date:
        return
    path.write_text(SNAPSHOT.sub(rf"\g<1>{date}\g<3>", text))
    print(
        f"arch.snapshot {found[0][1]} -> {date} in configuration.nix; commit it after the update",
        file=sys.stderr,
    )


def forget(machine: Machine, record: str) -> int:
    """Drop one receipt record; the native state stays as it is."""
    status, artifact = machine.build_deployment()
    if status != 0:
        return status
    return run_deployment(machine, artifact, "forget", ["--forget", record])


def run_deployment(
    machine: Machine, artifact: str, mode: str, flags: list[str] | None = None
) -> int:
    """Run the deployment program of `artifact` in `mode`."""
    args = (flags or FLAGS.get(mode, [])) + (["--verbose"] if machine.verbose else [])
    # The deployment's only program is named after the machine.
    (program,) = Path(artifact, "bin").iterdir()
    return subprocess.run([str(program), *args], check=False).returncode
