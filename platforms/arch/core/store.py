"""Converge and record the receipt store, markers and native queries of core Arch policy."""

from __future__ import annotations

import hashlib
import os
import stat
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal, cast

from nix_adapter import AdapterContext, BaseAdapter, Conflict, Files, Native
from receipts import (
    INTENT,
    NIX_CONF,
    RECEIPT,
    RECEIPT_LINE,
    STATE,
    VERSION,
    FileRecord,
    Intent,
    Receipt,
    load_json,
    load_receipt,
    save_json,
)
from schema import CoreRequest


def restart_action(unit: str) -> str:
    """The pending action that restarts `unit` after its file changed."""
    return f"restart-{unit}"


def upgrade_action(unit: str) -> str:
    """The pending action that restarts `unit` after an upgrade of its package.

    The marker holds the package version before the upgrade.
    """
    return f"upgrade-{unit}"


def reload_action(unit: str) -> str:
    """The pending action that reloads `unit` after its file changed."""
    return f"reload-{unit}"


# The content of a path: the bytes of a regular file, or a symlink target.
type Content = tuple[Literal["file"], bytes] | tuple[Literal["link"], str]

# A path state: content, mode, UID and GID. A link has LINK_MODE.
type FileState = tuple[Content, int, int, int]

# S_IFLNK and the permissions: no regular file has this mode.
LINK_MODE = stat.S_IFLNK | 0o777

STORE = "/nix/store"
# The shell of every system account that Nacre declares.
NOLOGIN = "/usr/bin/nologin"


def content_digest(content: Content) -> str:
    """The record digest: of the bytes of a file, or of the target of a link."""
    if content[0] == "file":
        return hashlib.sha256(content[1]).hexdigest()
    return hashlib.sha256(content[1].encode()).hexdigest()


class Store(BaseAdapter[CoreRequest]):
    def __init__(
        self,
        desired: Mapping[str, Any],
        files: Files | None = None,
        native: Native | None = None,
        context: AdapterContext | None = None,
    ):
        root = files.root if files else Path("/")
        super().__init__(
            desired=cast(CoreRequest, desired),
            root=root,
            native=native,
            files=files,
            context=context,
        )
        self._receipt: Receipt | None = None
        # A host whose nix.conf block marks receipts but whose receipt is gone.
        self.lost_receipt = False
        # The bytes of each source store file, read once.
        self.sources: dict[str, bytes] = {}

    def marker(self, action: str) -> str:
        return f"{STATE}/{action}.pending"

    def mark(self, action: str | None) -> None:
        if action and not self.pending(action):
            self.files.write(self.marker(action), "")

    def pending(self, action: str) -> bool:
        self.files.read(self.marker(action))
        return self.files.path(self.marker(action)).exists()

    def clear(self, action: str) -> None:
        self.remove(self.marker(action))

    def remove(self, name: str) -> bool:
        path = self.files.path(name, symlink_leaf=True)
        if not os.path.lexists(path):
            return False
        if not path.is_symlink() and not path.is_file():
            raise Conflict(f"managed path is not a regular file: {name}")
        path.unlink()
        self.files.sync_dir(path.parent)
        return True

    def put(self, name: str, text: str, action: str | None = None) -> None:
        if self.files.matches(name, text):
            return
        self.mark(action)
        self.files.write(name, text)
        self.updates += 1
        print(f"updated {name}")

    def group_id(self, group: str) -> int | None:
        """The GID of `group` in the target root's /etc/group, or None."""
        for line in self.files.read("/etc/group").splitlines():
            fields = line.split(":")
            if len(fields) >= 3 and fields[0] == group and fields[2].isdigit():
                return int(fields[2])
        return None

    @property
    def receipt(self) -> Receipt:
        if self._receipt is None:
            loaded = load_receipt(self.files)
            if loaded is None:
                lines = self.files.read(NIX_CONF).splitlines()
                self.lost_receipt = RECEIPT_LINE in lines
            self._receipt = loaded or {
                "version": VERSION,
                "records": {},
                "triggers": {},
                "reloads": {},
                "state": {},
            }
        return self._receipt

    @property
    def records(self) -> dict[str, FileRecord]:
        return self.receipt["records"]

    def save_receipt(self) -> None:
        save_json(self.files, RECEIPT, self.receipt)

    def intent(self) -> Intent | None:
        return cast("Intent | None", load_json(self.files, INTENT, "intent"))

    def state(self, name: str) -> FileState | None:
        """The content, mode, UID and GID of `name`, or None if nothing is there.

        A symlink is never followed. Raise `Conflict` for any other kind.
        """
        path = self.files.path(name, symlink_leaf=True)
        if not os.path.lexists(path):
            return None
        info = path.lstat()
        content: Content
        if stat.S_ISLNK(info.st_mode):
            content = ("link", os.readlink(path))
            mode = LINK_MODE
        elif stat.S_ISREG(info.st_mode):
            content = ("file", path.read_bytes())
            mode = stat.S_IMODE(info.st_mode)
        else:
            raise Conflict(f"{name} is not a regular file or symlink")
        return content, mode, info.st_uid, info.st_gid

    @property
    def state_records(self) -> dict[str, dict[str, Any]]:
        return self.receipt["state"]

    def record_state(self, key: str, value: dict[str, Any]) -> None:
        if self.state_records.get(key) != value:
            self.state_records[key] = dict(value)
            self.save_receipt()

    def drop_state(self, key: str) -> None:
        del self.state_records[key]
        self.save_receipt()

    def state_withdrawn(self, kind: str, declared: set[str], purge: bool) -> list[str]:
        """The keys of `kind` records whose name the manifest no longer declares."""
        return [
            key
            for key, record in self.state_records.items()
            if record["kind"] == kind and (purge or record["name"] not in declared)
        ]

    def systemctl_ok(self, *args: str) -> bool:
        return self.run("systemctl", *args, check=False).returncode == 0

    def database(self, name: str) -> dict[str, list[str]]:
        """The entries of /etc/passwd or /etc/group in the target root, by name."""
        entries: dict[str, list[str]] = {}
        for line in self.files.read(f"/etc/{name}").splitlines():
            fields = line.split(":")
            if len(fields) >= 3 and fields[2].isdigit():
                entries[fields[0]] = fields
        return entries

    def nonempty(self, name: str) -> bool:
        path = self.files.path(name)
        return path.is_file() and path.stat().st_size > 0

    def package_missing(self, package: str) -> bool:
        result = self.run("pacman", "-T", "--", package, check=False)
        return result.returncode == 127 and result.stdout.strip() == package

    def package_version(self, name: str, unit: str) -> str:
        """The installed package and version that supply the unit, or empty."""
        result = self.run("pacman", "-Q", name, check=False)
        if result.returncode == 0:
            return result.stdout.strip()
        if self.package_missing(name):
            return ""

        # `-T` also accepts a virtual package. Ask pacman who owns its unit.
        path = f"/usr/lib/systemd/system/{unit}"
        owner = self.run("pacman", "-Qqo", path, check=False)
        if owner.returncode != 0 and "@" in unit:
            template = unit.partition("@")[0] + "@" + Path(unit).suffix
            path = f"/usr/lib/systemd/system/{template}"
            owner = self.run("pacman", "-Qqo", path, check=False)
        if owner.returncode != 0:
            raise Conflict(
                f"cannot find the installed provider of {name} for {unit}: {owner.stderr.strip()}"
            )
        return self.run("pacman", "-Q", owner.stdout.strip()).stdout.strip()

    def package_installed(self, name: str) -> bool:
        return self.run("pacman", "-Q", name, check=False).returncode == 0
