"""Publish default Vesktop and Vencord settings only when absent."""

import os
import sys
import tempfile
from pathlib import Path


def seed(source: Path, target: Path) -> None:
    if target.exists(follow_symlinks=False):
        return

    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent) as staged:
        staged.write(source.read_bytes())
        staged.flush()
        os.fsync(staged.fileno())
        try:
            os.link(staged.name, target)
        except FileExistsError:
            # A concurrent application save owns the now-existing file.
            return


if __name__ == "__main__":
    defaults, destination = map(Path, sys.argv[1:])
    for settings in ("settings.json", "settings/settings.json"):
        seed(defaults / settings, destination / settings)
