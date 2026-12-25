"""Record extensions under GC roots and withdraw removed ones."""

from __future__ import annotations

import os
from pathlib import Path

from nix_adapter import Conflict
from receipts import (
    GCROOTS,
)
from store import CoreStore


# Extensions: each deployment records the adapter, manifest and Python
# that ran, under GC roots, so a removed extension can still run its purge phase.
class Extensions(CoreStore):
    def gc_root(self, name: str, part: str) -> Path:
        return self.files.path(f"{GCROOTS}/{name}-{part}", symlink_leaf=True)

    def record_extensions(self) -> None:
        for extension in self.desired["extensions"]:
            name = extension["name"]
            self.record_state(f"extension:{name}", {"kind": "extension", **extension})
            for part in ("adapter", "manifest", "python"):
                link, target = self.gc_root(name, part), extension[part]
                if link.is_symlink() and os.readlink(link) == target:
                    continue
                link.parent.mkdir(parents=True, exist_ok=True)
                link.unlink(missing_ok=True)
                link.symlink_to(target)

    def drop_extension(self, key: str) -> None:
        name = self.state_records[key]["name"]
        for part in ("adapter", "manifest", "python"):
            self.gc_root(name, part).unlink(missing_ok=True)
        self.drop_state(key)

    def withdraw_extensions(self, purge: bool = False) -> None:
        """Withdraw each recorded extension that the manifest no longer declares.

        On purge, arch-switch has already run the hooks of declared extensions.
        """
        declared = {extension["name"] for extension in self.desired["extensions"]}
        for key in self.state_withdrawn("extension", declared, purge):
            record = self.state_records[key]
            name = record["name"]
            if record["purge"] and name not in declared:
                hook = (
                    record["python"],
                    record["adapter"],
                    record["manifest"],
                    "purge",
                )
                if self.run("env", *hook, check=False).returncode != 0:
                    raise Conflict(
                        f"the purge phase of extension {name} failed; fix its cause, "
                        f"or run `nacre forget {key}` to drop it without its purge phase"
                    )
                self.actions += 1
            self.drop_extension(key)
