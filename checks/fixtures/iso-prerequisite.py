# pyright: standard
"""Public preparation fixture for the exact-revision ISO restore."""

import json
import sys
from pathlib import Path
from typing import TypedDict

from nix_adapter import validate


class Manifest(TypedDict):
    required: str


if __name__ == "__main__":
    manifest = validate(
        Manifest, json.loads(Path(sys.argv[1]).read_text()), "ISO fixture"
    )
    if not Path(manifest["required"]).is_file():
        print("ISO fixture preparation is missing", file=sys.stderr)
        raise SystemExit(1)
