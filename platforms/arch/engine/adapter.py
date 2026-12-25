"""Privileged entrypoint of one resource group."""

from __future__ import annotations

import json
import sys
from pathlib import Path

# Runs as root from the read-only store: writing bytecode would modify it.
sys.dont_write_bytecode = True
# The engine is a package, so its parent directory must be on the path.
sys.path[0] = str(Path(__file__).resolve().parents[1])

from nix_adapter import run_adapter_cli, validate

from engine.group import GroupAdapter
from engine.schema import GroupRequest


def label() -> str:
    """The name of the group in messages, from the manifest argument."""
    try:
        return str(json.loads(Path(sys.argv[1]).read_text())["label"])
    except (IndexError, OSError, ValueError, KeyError, TypeError):
        return "Group"


if __name__ == "__main__":
    raise SystemExit(
        run_adapter_cli(
            lambda desired, context: GroupAdapter(
                validate(GroupRequest, desired, "group manifest"), context=context
            ),
            label(),
            allow_skip=True,
        )
    )
