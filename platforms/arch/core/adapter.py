"""Privileged Arch core adapter entrypoint."""

from __future__ import annotations

import sys
from pathlib import Path

# Runs as root from the read-only store: writing bytecode would modify it.
sys.dont_write_bytecode = True
# The engine is beside the directory of this adapter.
sys.path.insert(1, str(Path(__file__).resolve().parents[1]))

from nix_adapter import run_adapter_cli, validate
from runtime import Core
from schema import CoreRequest

if __name__ == "__main__":
    raise SystemExit(
        run_adapter_cli(
            lambda desired, context: Core(
                validate(CoreRequest, desired, "core manifest"), context=context
            ),
            "Core",
        )
    )
