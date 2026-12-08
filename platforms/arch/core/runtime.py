"""Converge and purge core Arch policy from the Nix-generated manifest."""

from __future__ import annotations

import base64
import datetime
import hashlib
import json
import os
import shutil
import stat
import tempfile
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Literal, cast

import grub
from nix_adapter import AdapterContext, BaseAdapter, Change, Conflict, Files, Native
from receipts import (
    GCROOTS,
    INTENT,
    KINDS,
    RECEIPT,
    RECEIPT_LINE,
    STATE,
    SYSCTL_DIRS,
    VERSION,
    FileRecord,
    Intent,
    Original,
    Receipt,
    file_key,
    load_json,
    load_receipt,
    original_name,
    save_json,
)
from schema import Block, CoreRequest, EtcEntry, Repository, UnitEntry

__all__ = ["RECEIPT_LINE", "Core"]

# Units that carry the deploying session; purge stops them last.
NETWORK_UNITS = frozenset({"NetworkManager.service", "tailscaled.service"})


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
# Nacre's systemd-sysusers file: its nix-config name makes it Nacre's.
SYSUSERS = "/etc/sysusers.d/60-nix-config.conf"
# The shell of every system account that Nacre declares.
NOLOGIN = "/usr/bin/nologin"
# The mirrorlist that a locked Arch Linux Archive date replaces.
MIRRORLIST = "/etc/pacman.d/mirrorlist"
# The profile whose generations are the deployments (platforms/arch/deployment/package.nix).
SYSTEM_PROFILE = "nix-config-system"
# The shadow expiry day of a system account that withdrawal disabled.
DISABLED = "1"
# nobody and nogroup: system IDs above SYS_UID_MAX on every distribution.
NOBODY = 65534


def content_digest(content: Content) -> str:
    """The record digest: of the bytes of a file, or of the target of a link."""
    if content[0] == "file":
        return hashlib.sha256(content[1]).hexdigest()
    return hashlib.sha256(content[1].encode()).hexdigest()


def original_content(original: Original) -> Content:
    """The content that an adoption saved.

    Raise `Conflict` unless it holds exactly one of text, base64 and target.
    """
    if sum(key in original for key in ("text", "base64", "target")) != 1:
        raise Conflict(f"the saved original of {original['path']} is invalid")
    if "target" in original:
        return ("link", original["target"])
    if "base64" in original:
        return ("file", base64.b64decode(original["base64"]))
    return ("file", original.get("text", "").encode())


class Core(BaseAdapter[CoreRequest]):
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

    @property
    def phases(self) -> dict[str, Callable[[], None]]:
        """The extra phases arch-switch runs around package installation."""
        return {
            "repositories": self.repositories,
            "finish": self.finish,
            "forget": self.forget,
            "purgecheck": self.purge_check,
            "extensions": self.purge_extensions,
            "packages": self.record_packages,
            "withdrawpackages": self.withdraw_packages,
            "patchedrecord": self.record_patched,
            "patchedwithdraw": self.withdraw_patched,
            "patcheddrop": self.drop_unpatched,
        }

    def purge_check(self) -> None:
        """Check every record for drift before purge changes anything."""
        self.check_host()
        self.check_etc(converging=False, purge=True)
        self.check_runtime(purge=True)
        self.check_grub(purge=True)

    def purge_extensions(self) -> None:
        """Run the recorded purge phase of each removed extension."""
        self.withdraw_extensions(purge=True)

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

    def entry_files(self, entry: EtcEntry) -> Files:
        """Files that write `entry` as the adapter's user and the entry's group.

        Raise `Conflict` if the group does not exist in the target root.
        """
        gid = self.group_id(entry["group"])
        if gid is None:
            raise Conflict(f"group {entry['group']} of {entry['path']} does not exist")
        return Files(self.files.root, (self.files.identity[0], gid))

    # environment.etc: the receipt is the only proof that Nacre owns a file.

    @property
    def receipt(self) -> Receipt:
        if self._receipt is None:
            loaded = load_receipt(self.files)
            if loaded is None:
                lines = self.files.read("/etc/nix/nix.conf").splitlines()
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

    def check_host(self) -> None:
        """Refuse a host that a Nacre version without receipts deployed."""
        if load_receipt(self.files) is not None:
            return
        lines = self.files.read("/etc/nix/nix.conf").splitlines()
        if "# BEGIN nix-config settings" in lines and RECEIPT_LINE not in lines:
            raise Conflict(
                "this host was deployed by an older Nacre without receipts; "
                "run `nacre uninstall` with that version, then deploy this one"
            )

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

    def desired_content(self, entry: EtcEntry) -> Content:
        """What `entry` declares: its text, the bytes of its source, or its target."""
        if entry["target"] is not None:
            return ("link", entry["target"])
        if entry["source"] is not None:
            source = entry["source"]
            if source not in self.sources:
                try:
                    info = os.stat(source)
                    if not stat.S_ISREG(info.st_mode):
                        raise OSError
                    self.sources[source] = Path(source).read_bytes()
                except OSError:
                    raise Conflict(
                        f"the source of {entry['path']} is not a readable file: {source}"
                    ) from None
            return ("file", self.sources[source])
        return ("file", (entry["text"] or "").encode())

    @staticmethod
    def entry_mode(entry: EtcEntry) -> int:
        return LINK_MODE if entry["target"] is not None else int(entry["mode"], 8)

    def matches(self, entry: EtcEntry, files: Files) -> bool:
        """Whether the path holds `entry` with its mode and identity."""
        current = self.state(entry["path"])
        return current == (
            self.desired_content(entry),
            self.entry_mode(entry),
            *files.identity,
        )

    def write_content(self, entry: EtcEntry, files: Files) -> bool:
        kind, value = self.desired_content(entry)
        if kind == "link":
            return files.write_link(entry["path"], cast(str, value))
        return files.write_bytes(
            entry["path"], cast(bytes, value), self.entry_mode(entry)
        )

    def check_target(self, entry: EtcEntry) -> None:
        """Raise `Conflict` if a target resolves into the Nix store."""
        if entry["target"] is None:
            return
        resolved = Path(os.path.realpath(self.files.root / entry["target"].lstrip("/")))
        stores = (Path(STORE), self.files.root / STORE.lstrip("/"))
        if any(resolved == store or resolved.is_relative_to(store) for store in stores):
            raise Conflict(
                f"{entry['path']} links to {entry['target']}, which resolves into "
                "the Nix store; link to a native path"
            )

    @staticmethod
    def recorded(record: FileRecord, current: FileState) -> bool:
        """Whether `current` is the state that `record` left."""
        content, mode, uid, gid = current
        return (content_digest(content), mode, uid, gid) == (
            record["sha256"],
            int(record["mode"], 8),
            record["uid"],
            record["gid"],
        )

    def desired_entries(self) -> dict[str, EtcEntry]:
        return {file_key(entry["name"]): entry for entry in self.desired["etc"]}

    def withdrawn(self, purge: bool = False) -> list[FileRecord]:
        """The records that the manifest no longer declares; all of them on purge."""
        desired = {} if purge else self.desired_entries()
        return [record for key, record in self.records.items() if key not in desired]

    def package_owner(self, name: str) -> tuple[str, str] | None:
        """The pacman package that owns `name`, and its version."""
        owner = self.run("pacman", "-Qqo", name, check=False)
        if owner.returncode != 0:
            return None
        package = owner.stdout.strip()
        query = self.run("pacman", "-Q", package, check=False).stdout.split()
        return package, query[1] if len(query) > 1 else ""

    def check_withdrawn(self, record: FileRecord) -> None:
        """Raise `Conflict` if a withdrawn file changed since Nacre wrote it."""
        current = self.state(record["path"])
        if current is not None and not self.recorded(record, current):
            key = file_key(record["name"])
            raise Conflict(
                f"{record['path']} changed since Nacre wrote it; restore or delete it, "
                f"or run `nacre forget {key}` to leave it unmanaged"
            )

    def check_declared(self, entry: EtcEntry, converging: bool) -> None:
        """Raise `Conflict` if an unrecorded existing file may not be replaced."""
        self.check_target(entry)
        if file_key(entry["name"]) in self.records:
            return
        current = self.state(entry["path"])
        if (
            current is None
            or current[0] == self.desired_content(entry)
            or entry["adopt"]
        ):
            return
        if not converging:
            raise Conflict(
                f"{entry['path']} exists, differs from environment.etc."
                f'"{entry["name"]}" and Nacre does not manage it; set adopt = true '
                "to replace it (Nacre saves the original)"
            )
        # Preflight passed, so the file appeared or changed since then.
        if self.package_owner(entry["path"]) is None:
            raise Conflict(
                f"{entry['path']} changed after preflight; deployment stopped"
            )

    def check_etc(self, converging: bool, purge: bool = False) -> None:
        self.check_host()
        intent = self.intent()
        busy = intent["key"] if intent and intent["op"] == "withdraw" else None
        for record in self.withdrawn(purge):
            if file_key(record["name"]) != busy:
                self.check_withdrawn(record)
        if not purge:
            for entry in self.desired["etc"]:
                self.check_declared(entry, converging)

    def clear_intent(self) -> None:
        self.remove(INTENT)

    def recover_intent(self) -> None:
        """Complete the record of a change that an earlier run interrupted."""
        intent = self.intent()
        if intent is None:
            return
        key = intent["key"]
        if intent["op"] == "write" and "record" in intent:
            record = intent["record"]
            current = self.state(record["path"])
            if current is not None and content_digest(current[0]) == record["sha256"]:
                self.records[key] = record
                self.save_receipt()
        elif (record := self.records.get(key)) is not None:
            current = self.state(record["path"])
            original = self.saved_original(record)
            if current is None or (
                original and current[0] == original_content(original)
            ):
                self.drop(key)
        self.clear_intent()

    def saved_original(self, record: FileRecord) -> Original | None:
        if record["original"] is None:
            return None
        return cast(
            "Original | None", load_json(self.files, record["original"], "original")
        )

    def save_original(self, name: str, current: FileState) -> str:
        """Save the file that an adoption replaces; return where it went."""
        content, mode, uid, gid = current
        owner = self.package_owner(name)
        original: Original = {
            "path": name,
            "mode": f"{mode:04o}",
            "uid": uid,
            "gid": gid,
            "package": owner[0] if owner else None,
            "version": owner[1] if owner else None,
            "date": datetime.date.today().isoformat(),
        }
        kind, value = content
        if kind == "link":
            original["target"] = cast(str, value)
        else:
            try:
                original["text"] = cast(bytes, value).decode()
            except UnicodeDecodeError:
                original["base64"] = base64.b64encode(cast(bytes, value)).decode()
        saved = original_name(name)
        save_json(self.files, saved, original)
        return saved

    def drop(self, key: str) -> None:
        record = self.records.pop(key)
        if record["original"] is not None:
            self.remove(record["original"])
        self.save_receipt()

    def forget(self) -> None:
        """Drop one record and its original; leave the native state as it is."""
        record = self.desired.get("forget", "")
        kind, _, name = record.partition(":")
        if kind not in KINDS or not name:
            raise Conflict(f"unknown record {record}; see `nacre forget` in the guide")
        if kind == "extension" and record in self.receipt["state"]:
            self.drop_extension(record)
        elif kind != "file" and record in self.receipt["state"]:
            self.drop_state(record)
        elif kind == "file" and record in self.records:
            self.drop(record)
        else:
            raise Conflict(f"Nacre has no record {record}")
        print(f"forgot {record}; the native state stays as it is, unmanaged")

    # Runtime state: groups, capabilities, sysctl keys, modules and the
    # repository, recorded when Nacre changes them.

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

    def check_runtime(self, purge: bool = False) -> None:
        """Raise `Conflict` if withdrawn runtime state changed since Nacre set it."""
        d = self.desired
        for key in self.state_withdrawn("sysctl", set(d["sysctl"]), purge):
            record = self.state_records[key]
            query = self.run("sysctl", "-n", record["name"], check=False)
            # A missing key, the value before Nacre or the boot value is no edit.
            expected = {
                record["applied"],
                record["previous"],
                self.boot_value(record["name"]),
            }
            if query.returncode == 0 and query.stdout.strip() not in expected:
                raise Conflict(
                    f"sysctl {record['name']} changed since Nacre set it; restore it, "
                    f"or run `nacre forget {key}` to leave it unmanaged"
                )
        declared = {entry["path"] for entry in d["fileCapabilities"]}
        for key in self.state_withdrawn("capability", declared, purge):
            record = self.state_records[key]
            current = self.run("getcap", record["target"]).stdout.strip()
            if current and current != f"{record['target']} {record['capability']}":
                raise Conflict(
                    f"the capability of {record['target']} changed since Nacre set "
                    f"it; run `nacre forget {key}` to leave it unmanaged"
                )

    def boot_value(self, key: str) -> str | None:
        """The value that the sysctl.d files give `key` at boot, if any.

        A file that the manifest declares counts with its declared text, so a
        plan sees the file that convergence writes.
        """
        declared = {
            entry["path"]: entry["text"]
            for entry in self.desired["etc"]
            if entry["text"] is not None
        }
        chosen: dict[str, str] = {}
        for directory in reversed(SYSCTL_DIRS):  # Higher precedence overrides.
            path = self.files.path(directory)
            if path.is_dir():
                for file in sorted(path.glob("*.conf")):
                    chosen[file.name] = self.files.system_name(file)
        value = None
        for name in sorted(chosen):
            text = declared.get(chosen[name])
            if text is None:
                text = self.files.read(chosen[name])
            for line in text.splitlines():
                setting, separator, assigned = line.partition("=")
                setting = setting.strip().lstrip("-")
                if separator and setting == key:
                    value = assigned.strip()
        return value

    def withdraw_groups(self, purge: bool = False) -> None:
        user = self.desired["user"]
        current = set(self.run("id", "-nG", user).stdout.split())
        for key in self.state_withdrawn("group", set(self.desired["groups"]), purge):
            group = self.state_records[key]["name"]
            # wheel keeps the deployment user an administrator: never remove it.
            if group != "wheel" and group in current:
                self.run("gpasswd", "--delete", user, group)
                self.actions += 1
            self.drop_state(key)

    def withdraw_runtime(self, purge: bool = False) -> None:
        """Withdraw capabilities, sysctl keys and modules that Nacre set."""
        d = self.desired
        declared = {entry["path"] for entry in d["fileCapabilities"]}
        for key in self.state_withdrawn("capability", declared, purge):
            target = self.state_records[key]["target"]
            if self.run("getcap", target).stdout.strip():
                self.run("setcap", "-r", target)
                self.actions += 1
            self.drop_state(key)
        for key in self.state_withdrawn("sysctl", set(d["sysctl"]), purge):
            record = self.state_records[key]
            query = self.run("sysctl", "-n", record["name"], check=False)
            value = self.boot_value(record["name"]) or record["previous"]
            if query.returncode == 0 and value not in (None, query.stdout.strip()):
                self.run("sysctl", "-w", f"{record['name']}={value}")
                self.actions += 1
            self.drop_state(key)
        for key in self.state_withdrawn("module", set(d["kernelModules"]), purge):
            self.withdraw_module(key)

    def withdraw_module(self, key: str) -> None:
        """Unload a module that Nacre loaded, unless something still uses it."""
        module = self.state_records[key]["name"]
        directory = self.root / "sys/module" / module
        refcnt = directory / "refcnt"
        users = refcnt.read_text().strip() if refcnt.is_file() else "0"
        if not directory.is_dir():
            self.drop_state(key)
        elif users == "0":
            self.run("modprobe", "-r", module)
            self.actions += 1
            self.drop_state(key)
        else:
            print(
                f"kernel module {module} is in use; {module} stays loaded until reboot"
            )

    # Extensions: each deployment records the adapter, manifest and Python
    # that ran, under GC roots, so a removed extension can still run its purge phase.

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

    def withdraw_repository(self) -> None:
        """Drop a repository that the manifest no longer declares."""
        for key in self.state_withdrawn("repository", set(), purge=True):
            record = self.state_records[key]
            self.purge_repository(cast(Repository, record))
            self.drop_state(key)

    def nacre_created(self, entry: EtcEntry, current: FileState) -> bool:
        """Whether an unrecorded file is Nacre's own, so withdrawal removes it.

        A nix-config file is Nacre's by name. On a lost-receipt host, a file
        identical to its declaration is Nacre's too.
        """
        return "nix-config" in Path(entry["path"]).name or (
            self.lost_receipt and current[0] == self.desired_content(entry)
        )

    def write_entry(self, entry: EtcEntry) -> None:
        key = file_key(entry["name"])
        record = self.records.get(key)
        files = self.entry_files(entry)
        if record is not None and self.matches(entry, files):
            return
        current = self.state(entry["path"])
        drifted = (
            record is not None
            and current is not None
            and not self.recorded(record, current)
        )
        if record is not None:
            original = record["original"]
        elif current is None or self.nacre_created(entry, current):
            original = None
        else:
            original = self.save_original(entry["path"], current)
        new: FileRecord = {
            "kind": "file",
            "name": entry["name"],
            "path": entry["path"],
            "sha256": content_digest(self.desired_content(entry)),
            "mode": f"{self.entry_mode(entry):04o}",
            "uid": files.identity[0],
            "gid": files.identity[1],
            "unit": entry["unit"],
            "dropin": entry["dropin"],
            "original": original,
        }
        save_json(self.files, INTENT, {"op": "write", "key": key, "record": new})
        if entry["path"] == grub.DROPIN:
            self.mark("grub")
        if self.write_content(entry, files):
            if entry["unit"] is not None:
                self.mark("units")
                # A new unit starts with its file; a changed one restarts,
                # or reloads when it has reload triggers and must not restart.
                if record is not None and not entry["dropin"]:
                    if entry["restartIfChanged"]:
                        self.mark(restart_action(entry["unit"]))
                    elif self.reloadable(entry["unit"]):
                        self.mark(reload_action(entry["unit"]))
            self.updates += 1
            print(f"{'overwrote drifted' if drifted else 'updated'} {entry['path']}")
        self.records[key] = new
        self.save_receipt()
        self.clear_intent()

    def reloadable(self, name: str) -> bool:
        return any(
            unit["name"] == name and unit["reloads"] is not None
            for unit in self.desired["units"]
        )

    def withdraw(self, record: FileRecord) -> None:
        """Restore the adopted original of a withdrawn file, or remove the file."""
        key = file_key(record["name"])
        save_json(self.files, INTENT, {"op": "withdraw", "key": key})
        if record["path"] == grub.DROPIN:
            self.mark("grub")
        unit = record["unit"]
        if (
            unit is not None
            and not record["dropin"]
            and (
                self.systemctl_ok("is-enabled", "--quiet", unit)
                or self.systemctl_ok("is-active", "--quiet", unit)
            )
        ):
            # An authored unit stops before its file goes away; a drop-in only reloads.
            self.systemd.disable(unit, now=True)
            self.actions += 1
        if self.state(record["path"]) is not None:
            if record["original"] is None:
                self.remove(record["path"])
                print(f"removed {record['path']}")
            else:
                self.restore(record)
            if unit is not None:
                self.mark("units")
            self.updates += 1
        self.drop(key)
        self.clear_intent()

    def restore(self, record: FileRecord) -> None:
        original = self.saved_original(record)
        if original is None:
            raise Conflict(f"the saved original of {record['path']} is missing")
        files = Files(self.files.root, (self.files.identity[0], original["gid"]))
        kind, value = original_content(original)
        if kind == "link":
            files.write_link(original["path"], cast(str, value))
        else:
            files.write_bytes(
                original["path"], cast(bytes, value), int(original["mode"], 8)
            )
        if original["uid"] != self.files.identity[0]:
            os.chown(
                files.path(original["path"], symlink_leaf=True),
                original["uid"],
                original["gid"],
                follow_symlinks=False,
            )
        print(f"restored {record['path']}")
        if original["package"]:
            owner = self.package_owner(record["path"])
            if owner and owner[1] != original["version"]:
                print(
                    f"warning: the restored {record['path']} predates "
                    f"{owner[0]} {owner[1]}; merge the package changes by hand"
                )

    def plan_etc(self) -> list[Change]:
        """The etc writes, adoptions, restores and removals, without content."""
        changes: list[Change] = []
        for record in self.withdrawn():
            if self.state(record["path"]) is None:
                continue
            original = self.saved_original(record)
            stops = record["unit"] is not None and not record["dropin"]
            removal = (
                "withdrawn, stop, disable and remove" if stops else "withdrawn, remove"
            )
            note = f"restore original from {original['date']}" if original else removal
            changes.append(Change("~", f"{record['path']} ({note})"))
        for entry in self.desired["etc"]:
            changes.append(self.plan_entry(entry))
        return changes

    def plan_entry(self, entry: EtcEntry) -> Change:
        path = entry["path"]
        record = self.records.get(file_key(entry["name"]))
        current = self.state(path)
        try:
            files = self.entry_files(entry)
        except Conflict:
            return Change("~", f"{path} (group {entry['group']} does not exist yet)")
        if current is None:
            return Change("+", path)
        if record is None:
            note = (
                "adopt as Nacre's"
                if self.nacre_created(entry, current)
                else "adopt, save original"
            )
        elif self.matches(entry, files):
            return Change("=", path)
        elif not self.recorded(record, current):
            note = "drifted, overwrite"
        else:
            note = "content differs"
        return Change("~", f"{path} ({note})")

    @staticmethod
    def block_lines(name: str) -> tuple[str, str]:
        return f"# BEGIN nix-config {name}", f"# END nix-config {name}"

    def without_block(self, block: Block) -> str | None:
        """Return the file without its managed block, or None if it is absent."""
        path = self.files.path(block["path"])
        if not path.exists():
            if block["create"]:
                return None
            raise Conflict(f"required configuration is missing: {block['path']}")
        begin, end = self.block_lines(block["name"])
        kept: list[str] = []
        inside = False
        for line in self.files.read(block["path"]).splitlines(keepends=True):
            stripped = line.rstrip("\n")
            if stripped == begin:
                if inside:
                    raise Conflict(f"nested managed block in {block['path']}")
                inside = True
            elif stripped == end:
                if not inside:
                    raise Conflict(f"unmatched managed block end in {block['path']}")
                inside = False
            elif not inside:
                kept.append(line)
        if inside:
            raise Conflict(f"unterminated managed block in {block['path']}")
        return "".join(kept)

    def with_block(self, block: Block) -> str:
        begin, end = self.block_lines(block["name"])
        return (self.without_block(block) or "") + f"{begin}\n{block['text']}{end}\n"

    def repository_server(self, *config: str) -> str | None:
        repository = self.desired["repository"]
        if repository is None:
            raise Conflict("no repository is declared")
        name = repository["name"]
        result = self.run("pacman-conf", *config, "--repo", name, "Server", check=False)
        return result.stdout.strip() if result.returncode == 0 else None

    def required_commands(self) -> set[str]:
        d = self.desired
        commands = {"systemctl", "sysctl", "gpasswd", "id", "modprobe", "pacman"}
        if d["initramfsImages"]:
            commands.add("mkinitcpio")
        if d["fileCapabilities"]:
            commands |= {"getcap", "setcap"}
        if d["repository"]:
            commands.add("pacman-conf")
        if d["systemUsers"] or d["systemGroups"]:
            commands.add("systemd-sysusers")
        accounts = [r for r in self.state_records.values() if r["kind"] == "account"]
        if d["systemUsers"] or accounts:
            commands.add("usermod")
        return commands

    def preflight(self) -> bool:
        d = self.desired
        missing = sorted(
            c for c in self.required_commands() if not self.native.available(c)
        )
        if missing:
            raise Conflict(
                "required native core commands are missing: " + " ".join(missing)
            )
        self.check_etc(converging=False)
        self.check_runtime()
        self.check_grub()
        self.check_accounts()
        for block in d["blocks"]:
            self.without_block(block)
        repository = d["repository"]
        if repository:
            self.files.read(repository["path"])
            included = (
                repository["include"]
                in self.files.read("/etc/pacman.conf").splitlines()
            )
            if not included and self.repository_server() is not None:
                raise Conflict(
                    f"an unmanaged [{repository['name']}] repository already exists in pacman.conf"
                )
        return True

    def repositories(self) -> None:
        """The package sources, before a transaction: the mirrorlist and the repository."""
        self.converge_mirrorlist()
        repository = self.desired["repository"]
        if not repository:
            self.withdraw_repository()
            return
        self.record_state(
            f"repository:{repository['name']}",
            {
                "kind": "repository",
                "name": repository["name"],
                "path": repository["path"],
                "include": repository["include"],
            },
        )
        self.put(repository["path"], repository["text"])
        pacman = self.files.read("/etc/pacman.conf")
        if repository["include"] not in pacman.splitlines():
            self.put("/etc/pacman.conf", pacman + f"\n{repository['include']}\n")
        expected = self.repository_server("--config", repository["source"])
        if expected is None or self.repository_server() != expected:
            raise Conflict(
                f"managed [{repository['name']}] repository did not load as expected"
            )

    def converge_mirrorlist(self) -> None:
        """Write or withdraw the locked archive mirrorlist before any transaction."""
        entry = next((e for e in self.desired["etc"] if e["path"] == MIRRORLIST), None)
        record = self.records.get(file_key(MIRRORLIST.removeprefix("/etc/")))
        if entry is not None:
            self.write_entry(entry)
        elif record is not None:
            self.withdraw(record)

    def systemctl_ok(self, *args: str) -> bool:
        return self.run("systemctl", *args, check=False).returncode == 0

    def converge(self) -> None:
        d = self.desired
        self.recover_intent()
        self.check_etc(converging=True)
        self.check_grub()
        if load_receipt(self.files) is None:
            # Before any other change: an interrupted first run is then a
            # lost-receipt host, never a fresh one.
            self.save_receipt()
        self.withdraw_extensions()
        for record in self.withdrawn():
            self.withdraw(record)
        # Before the etc entries, which may name a system group.
        self.converge_accounts()
        for entry in d["etc"]:
            self.write_entry(entry)
        for block in d["blocks"]:
            self.put(block["path"], self.with_block(block), block["action"])
        self.initramfs()
        self.regenerate_grub()
        groups_changed = self.groups()
        self.withdraw_groups()
        self.record_extensions()
        if self.pending("units"):
            self.systemd.daemon_reload()
            self.clear("units")
            self.actions += 1
        self.converge_modules()
        self.withdraw_units()
        self.reload_withdrawn({unit["name"] for unit in d["units"]})
        for unit in d["units"]:
            if unit["start"]:
                self.start_unit(unit)
        print(
            f"Core converged: {self.updates} files updated, {self.actions} runtime actions."
        )
        if groups_changed:
            print("Group membership changed; log out and back in.")

    def start_unit(self, unit: UnitEntry) -> None:
        """Enable and start a unit; a unit started now needs no trigger restart."""
        name = unit["name"]
        running = self.systemctl_ok("is-active", "--quiet", name)
        key = f"unit:{name}"
        if self.packaged(name) and key not in self.state_records:
            # Record its state before Nacre, which withdrawal restores.
            enabled = self.systemctl_ok("is-enabled", "--quiet", name)
            self.record_state(
                key,
                {"kind": "unit", "name": name, "enabled": enabled, "active": running},
            )
        self.converge_unit(name)
        # A socket restart that stopped after its stops still has units to start.
        if not running and self.saved_triggered(name) is None:
            self.settle(unit)

    def restart_units(self) -> None:
        """Restart or reload running units whose file, triggers or package changed.

        A restart also applies changed reload triggers. Record the applied
        hashes and clear the markers before a restart: systemd finishes a
        restart job even when it ends the session that runs the deployment,
        such as SSH over Tailscale, so a rerun must not restart again. A
        restart that fails stays pending.
        """
        declared = {unit["name"]: unit for unit in self.desired["units"]}
        for name, unit in declared.items():
            restart = (
                self.changed("triggers", name, unit["triggers"])
                or self.pending(restart_action(name))
                or self.upgraded(unit)
            )
            reload = self.changed("reloads", name, unit["reloads"])
            running = self.systemctl_ok("is-active", "--quiet", name)
            saved = self.saved_triggered(name)
            if saved is not None:
                self.start_socket(name, saved)
                self.actions += 1
            elif restart and running:
                self.restart_and_settle(unit)
                self.actions += 1
                continue
            elif (reload or self.pending(reload_action(name))) and running:
                self.systemd.reload(name)
                self.actions += 1
            self.settle(unit)
        self.forget_withdrawn_units(declared)

    def restart_and_settle(self, unit: UnitEntry) -> None:
        """Settle before restarting and restore the reason if the command fails."""
        name = unit["name"]
        triggers = self.receipt["triggers"].get(name)
        reloads = self.receipt["reloads"].get(name)
        markers = {
            action: self.files.read(self.marker(action))
            for action in (
                restart_action(name),
                reload_action(name),
                upgrade_action(name),
            )
            if self.pending(action)
        }
        self.settle(unit)
        try:
            self.restart_unit(name)
        except Conflict:
            for action, contents in markers.items():
                # A socket restart can leave a newer list of units to start.
                if not self.pending(action):
                    self.files.write(self.marker(action), contents)
            self.apply("triggers", name, triggers)
            self.apply("reloads", name, reloads)
            raise
        self.clear(restart_action(name))

    def forget_withdrawn_units(self, declared: dict[str, UnitEntry]) -> None:
        """Withdrawn units keep no hashes and have nothing left to restart or reload."""
        for name in set(self.receipt["triggers"]) | set(self.receipt["reloads"]):
            if name not in declared:
                self.apply("triggers", name, None)
                self.apply("reloads", name, None)
        for prefix in ("restart-", "reload-", "upgrade-"):
            for marker in self.files.path(STATE).glob(f"{prefix}*.pending"):
                unit = marker.name.removeprefix(prefix).removesuffix(".pending")
                if unit not in declared:
                    marker.unlink()

    def settle(self, unit: UnitEntry) -> None:
        """Record the hashes of `unit` and clear its pending markers."""
        name = unit["name"]
        self.apply("triggers", name, unit["triggers"])
        self.apply("reloads", name, unit["reloads"])
        self.clear(restart_action(name))
        self.clear(reload_action(name))
        self.clear(upgrade_action(name))

    def changed(
        self, kind: Literal["triggers", "reloads"], name: str, wanted: str | None
    ) -> bool:
        return wanted is not None and self.receipt[kind].get(name) != wanted

    def apply(
        self, kind: Literal["triggers", "reloads"], name: str, wanted: str | None
    ) -> None:
        """Record the applied trigger hash of `name`, or drop it without triggers."""
        applied = self.receipt[kind]
        if applied.get(name) == wanted:
            return
        if wanted is None:
            del applied[name]
        else:
            applied[name] = wanted
        self.save_receipt()

    def stopping_triggers(self, name: str) -> list[str] | None:
        """The units that a restart of `name` must stop, or None for a plain restart.

        systemd refuses to restart an Accept=no socket while its service
        runs. An Accept=yes socket restarts and keeps its connections.
        """
        if not name.endswith(".socket"):
            return None
        props = self.systemd.show(name, properties=["Accept", "Triggers"])
        if props.get("Accept") == "yes":
            return None
        return props.get("Triggers", "").split()

    def restart_unit(self, name: str) -> None:
        triggered = self.stopping_triggers(name)
        if triggered is None:
            self.systemd.restart(name)
            return
        active = [
            unit
            for unit in triggered
            if self.systemctl_ok("is-active", "--quiet", unit)
        ]
        # Record the units to start again before the first stop.
        self.files.write(self.marker(restart_action(name)), json.dumps(active) + "\n")
        self.systemd.stop(name)
        for unit in triggered:
            self.systemd.stop(unit)
        self.start_socket(name, active)

    def saved_triggered(self, name: str) -> list[str] | None:
        """The units that an interrupted socket restart still has to start."""
        text = self.files.read(self.marker(restart_action(name))).strip()
        if not text:
            return None
        try:
            saved = json.loads(text)
        except json.JSONDecodeError:
            saved = None
        if not isinstance(saved, list) or not all(
            isinstance(unit, str) for unit in cast(list[Any], saved)
        ):
            raise Conflict(f"invalid restart marker of {name}")
        return cast(list[str], saved)

    def start_socket(self, name: str, triggered: list[str]) -> None:
        self.systemd.start(name)
        for unit in triggered:
            self.systemd.start(unit)

    # System accounts and groups: systemd-sysusers creates them from Nacre's
    # own file; withdrawal keeps them.

    def database(self, name: str) -> dict[str, list[str]]:
        """The entries of /etc/passwd or /etc/group in the target root, by name."""
        entries: dict[str, list[str]] = {}
        for line in self.files.read(f"/etc/{name}").splitlines():
            fields = line.split(":")
            if len(fields) >= 3 and fields[2].isdigit():
                entries[fields[0]] = fields
        return entries

    def system_limits(self) -> tuple[int, int]:
        """SYS_UID_MAX and SYS_GID_MAX from /etc/login.defs, 999 by default."""
        limits = {"SYS_UID_MAX": 999, "SYS_GID_MAX": 999}
        for line in self.files.read("/etc/login.defs").splitlines():
            fields = line.split()
            if len(fields) == 2 and fields[0] in limits and fields[1].isdigit():
                limits[fields[0]] = int(fields[1])
        return limits["SYS_UID_MAX"], limits["SYS_GID_MAX"]

    def check_accounts(self) -> None:
        """Raise `Conflict` for a declared name that Nacre may not adopt.

        A name without a record must have a system ID if it exists. Every
        existing declared account must have its declared primary group.
        """
        d = self.desired
        users, groups = self.database("passwd"), self.database("group")
        uid_max, gid_max = self.system_limits()
        for name in d["systemGroups"]:
            found = groups.get(name)
            if found and f"system-group:{name}" not in self.state_records:
                gid = int(found[2])
                if gid > gid_max and gid != NOBODY:
                    raise Conflict(
                        f"system group {name} exists with GID {gid}, which is not a "
                        f"system ID (SYS_GID_MAX {gid_max}); rename the declaration"
                    )
        for user in d["systemUsers"]:
            name = user["name"]
            found = users.get(name)
            if not found:
                continue
            uid = int(found[2])
            if (
                f"account:{name}" not in self.state_records
                and uid > uid_max
                and uid != NOBODY
            ):
                raise Conflict(
                    f"system account {name} exists with UID {uid}, which is not a "
                    f"system ID (SYS_UID_MAX {uid_max}); rename the declaration"
                )
            primary = groups.get(user["group"])
            if primary is None or primary[2] != found[3]:
                raise Conflict(
                    f"system account {name} has another primary group than "
                    f"{user['group']}; fix the account or the declaration"
                )
            # systemd-sysusers never changes an existing account.
            declared = (user["description"], user["home"], NOLOGIN)
            fields = [*found, "", "", ""][4:7]
            differ = [
                f"{label} {actual or '(empty)'}, declared {wanted or '(empty)'}"
                for label, actual, wanted in zip(
                    ("description", "home", "shell"), fields, declared, strict=True
                )
                if actual != wanted
            ]
            if differ:
                raise Conflict(
                    f"system account {name} has {'; '.join(differ)}; "
                    "fix the account or the declaration"
                )

    def sysusers_text(self) -> str:
        """Nacre's sysusers.d file, or an empty string when nothing is declared."""
        d = self.desired
        lines = [f"g {name} -" for name in d["systemGroups"]]
        for user in d["systemUsers"]:
            description = f'"{user["description"]}"' if user["description"] else "-"
            lines.append(
                f"u {user['name']} -:{user['group']} {description} {user['home']} "
                f"{NOLOGIN}"
            )
        if not lines:
            return ""
        return (
            "# Managed by Nacre: system accounts and groups.\n"
            + "\n".join(lines)
            + "\n"
        )

    def account_expiry(self, name: str) -> str | None:
        """The shadow expiry field of `name`. Never read the password field."""
        for line in self.files.read("/etc/shadow").splitlines():
            fields = line.split(":")
            if fields[0] == name and len(fields) >= 8:
                return fields[7]
        return None

    def withdraw_accounts(
        self, users: set[str], groups: set[str], purge: bool = False
    ) -> None:
        """Disable withdrawn accounts and stop managing them and their groups.

        An account and its UID stay, so a later account never reuses the UID.
        """
        for key in self.state_withdrawn("account", users, purge):
            name = self.state_records[key]["name"]
            if (
                name in self.database("passwd")
                and self.account_expiry(name) != DISABLED
            ):
                self.run("usermod", "--expiredate", DISABLED, name)
                self.actions += 1
                print(f"disabled system account {name}; it stays")
            self.drop_state(key)
        for key in self.state_withdrawn("system-group", groups, purge):
            self.drop_state(key)

    def enable_accounts(self) -> None:
        """Enable a declared account that a withdrawal disabled."""
        for user in self.desired["systemUsers"]:
            name = user["name"]
            if self.account_expiry(name) == DISABLED:
                self.run("usermod", "--expiredate", "", name)
                self.actions += 1
                print(f"enabled system account {name}")

    def converge_accounts(self) -> None:
        """Record, then create the declared accounts and groups, then save their IDs."""
        d = self.desired
        users = {user["name"] for user in d["systemUsers"]}
        groups = set(d["systemGroups"])
        self.withdraw_accounts(users, groups)
        text = self.sysusers_text()
        if not text:
            if self.remove(SYSUSERS):
                self.updates += 1
                print(f"removed {SYSUSERS}")
            return
        # Again at convergence: package hooks can run after preflight.
        self.check_accounts()
        existing = {
            "account": self.database("passwd"),
            "system-group": self.database("group"),
        }
        wanted = [("system-group", name) for name in sorted(groups)] + [
            ("account", name) for name in sorted(users)
        ]
        # Record before the native change, as for every receipt record.
        for kind, name in wanted:
            key = f"{kind}:{name}"
            if key not in self.state_records:
                created = name not in existing[kind]
                self.record_state(
                    key, {"kind": kind, "name": name, "created": created, "id": None}
                )
        changed = self.files.write(SYSUSERS, text)
        if changed:
            self.updates += 1
            print(f"updated {SYSUSERS}")
        missing = [name for kind, name in wanted if name not in existing[kind]]
        if changed or missing:
            self.run("systemd-sysusers", SYSUSERS)
            self.actions += 1
        found = {
            "account": self.database("passwd"),
            "system-group": self.database("group"),
        }
        for kind, name in wanted:
            if name not in found[kind]:
                raise Conflict(
                    f"systemd-sysusers did not create {name}; another user database "
                    "may already define it"
                )
        self.check_accounts()
        for kind, name in wanted:
            key = f"{kind}:{name}"
            record = dict(self.state_records[key])
            record["id"] = int(found[kind][name][2])
            self.record_state(key, record)
        self.enable_accounts()

    def initramfs(self) -> None:
        images = self.desired["initramfsImages"]
        if not images:
            return
        if any(not self.nonempty(image) for image in images):
            self.mark("initramfs")
        if self.pending("initramfs"):
            self.run("mkinitcpio", "-P")
            for image in images:
                if not self.nonempty(image):
                    raise Conflict(f"initramfs was not generated: {image}")
            self.clear("initramfs")
            self.actions += 1

    def check_grub(self, purge: bool = False) -> None:
        """Check the native layout, current drop-in owner, and argument agreement."""
        parameters = [] if purge else self.desired["grubKernelParams"]
        key = file_key(grub.DROPIN.removeprefix("/etc/"))
        record = self.records.get(key)
        if not (parameters or record or self.pending("grub")):
            return
        grub.check_layout(self.files)
        for command in ("grub-mkconfig", "grub-script-check"):
            if not self.native.available(command):
                raise Conflict(f"GRUB policy needs {command}")
        current = self.state(grub.DROPIN)
        if (
            record is not None
            and current is not None
            and not self.recorded(record, current)
        ):
            intent = self.intent()
            if not (
                intent
                and intent["key"] == key
                and "record" in intent
                and self.recorded(intent["record"], current)
            ):
                raise Conflict(
                    f"{grub.DROPIN} changed since Nacre wrote it; restore it"
                )
        grub.check_arguments(self.files, parameters)
        entry = next(
            (entry for entry in self.desired["etc"] if entry["path"] == grub.DROPIN),
            None,
        )
        if (
            entry is not None
            and record is not None
            and not self.pending("grub")
            and self.matches(entry, self.entry_files(entry))
        ):
            grub.check_menu(self.files.path(grub.MENU), parameters)

    def regenerate_grub(self) -> None:
        """Validate a candidate before changing the installed GRUB menu."""
        if not self.pending("grub"):
            return
        grub.check_layout(self.files)
        before = self.state(grub.MENU)
        if before is None or before[0][0] != "file":
            raise Conflict("the installed GRUB menu changed after preflight")
        content, mode, uid, gid = before
        with tempfile.TemporaryDirectory(
            prefix=".nix-config-grub-", dir=self.files.path(grub.MENU).parent
        ) as work:
            candidate = Path(work) / "grub.cfg"
            self.run("grub-mkconfig", "-o", str(candidate))
            if (
                candidate.is_symlink()
                or not candidate.is_file()
                or not candidate.stat().st_size
            ):
                raise Conflict("GRUB did not generate a usable menu")
            self.run("grub-script-check", str(candidate))
            parameters = (
                self.desired["grubKernelParams"]
                if self.files.path(grub.DROPIN).is_file()
                else []
            )
            grub.check_menu(candidate, parameters)
            if self.state(grub.MENU) != before:
                raise Conflict("the installed GRUB menu changed during generation")
            generated = candidate.read_bytes()
            if generated != content[1]:
                Files(self.files.root, (uid, gid)).write_bytes(
                    grub.MENU, generated, mode
                )
                self.updates += 1
                print(f"updated {grub.MENU}")
        self.clear("grub")
        self.actions += 1

    def nonempty(self, name: str) -> bool:
        path = self.files.path(name)
        return path.is_file() and path.stat().st_size > 0

    def groups(self) -> bool:
        user = self.desired["user"]
        current = set(self.run("id", "-nG", user).stdout.split())
        changed = False
        for group in self.desired["groups"]:
            if group not in current:
                # Record first: a crash after the change still leaves its record.
                self.record_state(f"group:{group}", {"kind": "group", "name": group})
                self.run("gpasswd", "--add", user, group)
                changed = True
        return changed

    def finish(self) -> None:
        d = self.desired
        for restart in d["restarts"]:
            if not self.pending(restart["action"]):
                continue
            self.systemd.restart(restart["unit"])
            self.clear(restart["action"])
            self.actions += 1
        # Compare runtime values too: unchanged files must not conceal drift.
        self.converge_sysctl()
        self.converge_capabilities()
        self.withdraw_runtime()
        # Last: a restart of a network service can end the session.
        self.restart_units()
        print(
            f"Core runtime converged: 0 files updated, {self.actions} runtime actions."
        )

    def converge_modules(self) -> None:
        """Load declared modules before the services that use them."""
        for module in self.desired["kernelModules"]:
            if not (self.root / "sys/module" / module).is_dir():
                self.record_state(
                    f"module:{module}", {"kind": "module", "name": module}
                )
                self.run("modprobe", module)
                self.actions += 1

    def converge_sysctl(self) -> None:
        """Record each runtime setting before writing it."""
        for key, value in self.desired["sysctl"].items():
            current = self.run("sysctl", "-n", key).stdout.strip()
            record = self.state_records.get(f"sysctl:{key}")
            if current != value or record is not None:
                previous = record["previous"] if record else current
                self.record_state(
                    f"sysctl:{key}",
                    {
                        "kind": "sysctl",
                        "name": key,
                        "applied": value,
                        "previous": previous,
                    },
                )
            if current != value:
                self.run("sysctl", "-w", f"{key}={value}")
                self.actions += 1

    def converge_capabilities(self) -> None:
        """Set the declared file capabilities, each recorded before its change."""
        d = self.desired
        for entry in d["fileCapabilities"]:
            target = self.resolve(entry["path"])
            expected = f"{target} {entry['capability']}"
            if self.run("getcap", target).stdout.strip() != expected:
                self.record_state(
                    f"capability:{entry['path']}",
                    {
                        "kind": "capability",
                        "name": entry["path"],
                        "target": target,
                        "capability": entry["capability"],
                    },
                )
                self.run("setcap", entry["capability"].replace("=", "+"), target)
                self.actions += 1

    def resolve(self, name: str) -> str:
        real = Path(os.path.realpath(self.root / name.lstrip("/")))
        if not real.is_relative_to(self.root) or not real.is_file():
            raise Conflict(f"executable is missing: {name}")
        return "/" + str(real.relative_to(self.root))

    def plan(self) -> list[Change]:
        """What converge and finish would change; nothing is changed."""
        self.preflight()
        return (
            self.plan_files()
            + self.plan_accounts()
            + self.plan_runtime()
            + self.plan_packages()
        )

    # Packages: `nacre upgrade system` records each declared package before
    # its transaction, and withdraws the packages that Nacre installed after it.

    def package_installed(self, name: str) -> bool:
        return self.run("pacman", "-Q", name, check=False).returncode == 0

    def package_dependency(self, name: str) -> bool:
        """Whether `name` is installed as a dependency of another package."""
        return self.run("pacman", "-Qqd", name, check=False).returncode == 0

    def requirers(self, name: str) -> set[str]:
        """The installed packages that depend on `name`."""
        info = self.run("pacman", "-Qi", name).stdout
        for line in info.splitlines():
            key, _, value = line.partition(":")
            if key.strip() == "Required By":
                return set() if value.strip() == "None" else set(value.split())
        return set()

    def removal(self, names: set[str]) -> tuple[set[str], set[str]]:
        """Split `names` into packages to remove and packages that stay as dependencies.

        A package stays when a package outside the removal still requires it.
        """
        required = {name: self.requirers(name) for name in names}
        remove = set(names)
        while kept := {n for n in remove if required[n] - remove}:
            remove -= kept
        return remove, names - remove

    def record_packages(self) -> None:
        """Record each declared package before the transaction installs it.

        Also record the version of each package that supplies a unit, so
        finish can restart the unit after an upgrade. A retry keeps the
        version before the first transaction.
        """
        for name in self.desired["packages"]:
            key = f"package:{name}"
            if key not in self.state_records:
                created = not self.package_installed(name)
                self.record_state(
                    key, {"kind": "package", "name": name, "created": created}
                )
            # A declared package that pacman holds as a dependency would go
            # with its last requirer in a -Rs; mark it explicit while declared.
            key = f"dependency:{name}"
            if key not in self.state_records and self.package_dependency(name):
                self.record_state(key, {"kind": "dependency", "name": name})
                self.run("pacman", "-D", "--asexplicit", name)
        for unit in self.desired["units"]:
            action = upgrade_action(unit["name"])
            if (
                unit["package"] is not None
                and unit["restartIfChanged"]
                and not self.pending(action)
            ):
                version = self.package_version(unit["package"], unit["name"])
                self.files.write(self.marker(action), version + "\n")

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

    def upgraded(self, unit: UnitEntry) -> bool:
        """Whether the package of `unit` changed since its upgrade marker."""
        package = unit["package"]
        action = upgrade_action(unit["name"])
        if package is None or not unit["restartIfChanged"] or not self.pending(action):
            return False
        before = self.files.read(self.marker(action)).strip()
        return before != self.package_version(package, unit["name"])

    def login_shell_packages(self) -> set[str]:
        """The packages that own a login shell of an account: purge keeps them."""
        shells = {
            fields[6]
            for fields in self.database("passwd").values()
            if len(fields) > 6 and fields[6] and fields[6] != NOLOGIN
        }
        owners: set[str] = set()
        for shell in shells:
            owner = self.run("pacman", "-Qqo", shell, check=False)
            if owner.returncode == 0:
                owners.add(owner.stdout.strip())
        return owners

    def withdrawn_packages(
        self, purge: bool, report: bool = True
    ) -> tuple[list[str], set[str]]:
        """The withdrawn package records, and the installed packages that Nacre created."""
        declared = set(self.desired["packages"])
        keys = self.state_withdrawn("package", declared, purge)
        shells: set[str] = self.login_shell_packages() if purge else set()
        created: set[str] = set()
        for key in keys:
            record = self.state_records[key]
            name = record["name"]
            if name in shells:
                if report:
                    print(f"kept package {name}: it owns the login shell of an account")
            elif record["created"] and self.package_installed(name):
                created.add(name)
        return keys, created

    def withdraw_packages(self, purge: bool = False) -> None:
        """Remove withdrawn packages that Nacre installed, in one transaction.

        A package that another package needs stays as a dependency. Purge
        withdraws every package, but keeps the owner of a login shell.
        """
        keys, created = self.withdrawn_packages(purge)
        remove, keep = self.removal(created)
        if keep:
            self.run("pacman", "-D", "--asdeps", *sorted(keep))
            print("kept as dependencies: " + " ".join(sorted(keep)))
        if remove:
            self.run("pacman", "-Rs", "--noconfirm", *sorted(remove))
            print("removed packages: " + " ".join(sorted(remove)))
        self.actions += bool(keep) + bool(remove)
        for key in keys:
            self.drop_state(key)
        # A package that was a dependency before Nacre becomes one again.
        dependencies = self.withdrawn_dependencies(purge)
        restore = sorted(
            {self.state_records[key]["name"] for key in dependencies}
            & self.installed_of(dependencies)
        )
        if restore:
            self.run("pacman", "-D", "--asdeps", *restore)
            print("marked as dependencies: " + " ".join(restore))
            self.actions += 1
        for key in dependencies:
            self.drop_state(key)

    def withdrawn_dependencies(self, purge: bool) -> list[str]:
        """The dependency records whose package is no longer declared."""
        return self.state_withdrawn("dependency", set(self.desired["packages"]), purge)

    def installed_of(self, keys: list[str]) -> set[str]:
        """The names of the records `keys` whose package is installed."""
        return {
            self.state_records[key]["name"]
            for key in keys
            if self.package_installed(self.state_records[key]["name"])
        }

    # Patched packages: arch-switch builds them from a rendered PKGBUILD and
    # installs them over the repository package, which withdrawal restores.

    def record_patched(self) -> None:
        """Record each declared patched package and its state before Nacre."""
        for name in self.desired["patched"]:
            key = f"patchedpackage:{name}"
            if key not in self.state_records:
                query = self.run("pacman", "-Q", name, check=False)
                before = query.stdout.strip() if query.returncode == 0 else None
                self.record_state(
                    key, {"kind": "patchedpackage", "name": name, "before": before}
                )

    def drop_unpatched(self) -> None:
        """Drop the record of each patched package whose build went back to the repository."""
        for key, record in list(self.state_records.items()):
            if record["kind"] != "patchedpackage":
                continue
            marker = self.root / "usr/share" / record["name"] / "nacre-source"
            if not marker.exists():
                self.drop_state(key)

    def patched_restores(self, purge: bool) -> tuple[list[str], list[str]]:
        """The withdrawn patched records, and the packages that go back to the repository.

        A package that stays declared, or existed before Nacre, returns to the
        repository build; package withdrawal removes one that Nacre created.
        """
        keys = self.state_withdrawn(
            "patchedpackage", set(self.desired["patched"]), purge
        )
        declared: set[str] = set() if purge else set(self.desired["packages"])
        _, removable = self.withdrawn_packages(purge, report=False)
        # A created package that another package needs stays as a dependency.
        _, kept = self.removal(removable)
        restore: list[str] = []
        for key in keys:
            name = self.state_records[key]["name"]
            package = self.state_records.get(f"package:{name}")
            created = bool(package and package["created"])
            stays = name in declared or not created or name in kept
            if self.package_installed(name) and stays:
                restore.append(name)
        return keys, restore

    def withdraw_patched(self, purge: bool = False) -> None:
        """Reinstall the repository build of each withdrawn patched package."""
        keys, restore = self.patched_restores(purge)
        if restore:
            self.run("pacman", "-S", "--noconfirm", *restore)
            print("restored repository packages: " + " ".join(restore))
            self.actions += 1
        for key in keys:
            self.drop_state(key)

    def plan_packages(self) -> list[Change]:
        _, restore = self.patched_restores(purge=False)
        _, created = self.withdrawn_packages(purge=False)
        remove, keep = self.removal(created)
        return (
            [
                Change(
                    "~", f"restore repository package {name} (by nacre upgrade system)"
                )
                for name in restore
            ]
            + [
                Change("~", f"remove package {name} (by nacre upgrade system)")
                for name in sorted(remove)
            ]
            + [
                Change(
                    "~",
                    f"keep package {name} as a dependency (by nacre upgrade system)",
                )
                for name in sorted(keep)
            ]
            + [
                Change(
                    "~",
                    f"mark package {name} as a dependency (by nacre upgrade system)",
                )
                for name in sorted(
                    self.installed_of(self.withdrawn_dependencies(purge=False))
                )
            ]
        )

    def plan_files(self) -> list[Change]:
        """The managed file, managed block and repository changes."""
        d = self.desired
        changes = self.plan_etc()
        changes += [
            self.plan_file(block["path"], self.with_block(block))
            for block in d["blocks"]
        ]
        if repository := d["repository"]:
            changes.append(self.plan_file(repository["path"], repository["text"]))
            if (
                repository["include"]
                not in self.files.read("/etc/pacman.conf").splitlines()
            ):
                changes.append(Change("~", "/etc/pacman.conf (add repository Include)"))
        return changes

    def plan_accounts(self) -> list[Change]:
        """System accounts and groups to create, adopt or stop managing."""
        d = self.desired
        users, groups = self.database("passwd"), self.database("group")
        changes: list[Change] = []
        for kind, label, names, existing in (
            ("system-group", "system group", d["systemGroups"], groups),
            ("account", "system account", [u["name"] for u in d["systemUsers"]], users),
        ):
            for name in names:
                if kind == "account" and self.account_expiry(name) == DISABLED:
                    changes.append(Change("~", f"enable {label} {name}"))
                if f"{kind}:{name}" in self.state_records:
                    if name not in existing:
                        changes.append(Change("+", f"{label} {name} (recreate)"))
                    continue
                adopt = name in existing
                changes.append(
                    Change(
                        "~" if adopt else "+",
                        f"{'adopt ' if adopt else ''}{label} {name}",
                    )
                )
            for key in self.state_withdrawn(kind, set(names), purge=False):
                name = self.state_records[key]["name"]
                action = "disable" if kind == "account" else "stop managing"
                changes.append(Change("~", f"{action} {label} {name} (kept)"))
        text = self.sysusers_text()
        if text:
            changes.append(self.plan_file(SYSUSERS, text))
        elif self.files.path(SYSUSERS).exists():
            changes.append(Change("~", f"{SYSUSERS} (withdrawn, remove)"))
        return changes

    def plan_runtime(self) -> list[Change]:
        """The initramfs, group, unit, kernel and capability changes."""
        d = self.desired
        changes: list[Change] = []
        images = d["initramfsImages"]
        if images and (
            self.pending("initramfs") or not all(map(self.nonempty, images))
        ):
            changes.append(Change("~", "rebuild initramfs images"))
        if self.pending("grub"):
            changes.append(Change("~", "regenerate the GRUB menu (pending)"))
        current = set(self.run("id", "-nG", d["user"]).stdout.split())
        changes += [
            Change("~", f"add {d['user']} to group {g}")
            for g in d["groups"]
            if g not in current
        ]
        if self.pending("units"):
            changes.append(Change("~", "reload systemd units"))
        for unit in d["units"]:
            changes += self.plan_restart(unit)
        changes += [
            Change("~", f"restart {restart['unit']} (pending)")
            for restart in d["restarts"]
            if self.pending(restart["action"])
        ]
        return (
            changes
            + self.plan_kernel()
            + self.plan_capabilities()
            + self.plan_runtime_withdrawals()
        )

    def plan_runtime_withdrawals(self) -> list[Change]:
        """The runtime state that withdrawal returns to its state before Nacre."""
        d = self.desired
        changes: list[Change] = []
        for key in self.state_withdrawn("group", set(d["groups"]), purge=False):
            group = self.state_records[key]["name"]
            if group != "wheel":
                changes.append(Change("~", f"remove {d['user']} from group {group}"))
        declared = {entry["path"] for entry in d["fileCapabilities"]}
        for key in self.state_withdrawn("capability", declared, purge=False):
            record = self.state_records[key]
            note = f"clear {record['capability']} on {record['target']}"
            changes.append(Change("~", note))
        for key in self.state_withdrawn("sysctl", set(d["sysctl"]), purge=False):
            record = self.state_records[key]
            value = self.boot_value(record["name"]) or record["previous"]
            if value is not None and value != record["applied"]:
                note = f"sysctl {record['name']}: {record['applied']} -> {value}"
                changes.append(Change("~", note))
        for key in self.state_withdrawn("module", set(d["kernelModules"]), purge=False):
            changes.append(
                Change("~", f"unload kernel module {self.state_records[key]['name']}")
            )
        started = {unit["name"] for unit in d["units"] if unit["start"]}
        for key in self.state_withdrawn("unit", started, purge=False):
            name = self.state_records[key]["name"]
            changes += [
                Change("~", f"{verb} {name}, as before Nacre")
                for verb in self.unit_changes(key)
            ]
        changes += [
            Change("~", f"reload {name}, as before Nacre")
            for name in self.reloads_withdrawn({unit["name"] for unit in d["units"]})
        ]
        declared_extensions = {extension["name"] for extension in d["extensions"]}
        for key in self.state_withdrawn("extension", declared_extensions, purge=False):
            record = self.state_records[key]
            action = "run the purge phase of" if record["purge"] else "forget"
            changes.append(Change("~", f"{action} removed extension {record['name']}"))
        if d["repository"] is None:
            changes += [
                Change("~", f"remove repository {self.state_records[key]['name']}")
                for key in self.state_withdrawn("repository", set(), purge=True)
            ]
        return changes

    def plan_restart(self, unit: UnitEntry) -> list[Change]:
        """The start, enable and restart changes of one unit."""
        name = unit["name"]
        authored = {
            entry["unit"]: entry["path"]
            for entry in self.desired["etc"]
            if entry["unit"] is not None and not entry["dropin"]
        }
        if name in authored and self.state(authored[name]) is None:
            # systemd cannot know a unit whose file convergence writes first.
            return [Change("+", f"enable and start {name}")] if unit["start"] else []
        if (
            unit["start"]
            and (package := unit["package"])
            and self.package_missing(package)
        ):
            state = self.unit(name)
            if state.get("LoadState") == "not-found" and not state.get(
                "UnitFileState", ""
            ).startswith("masked"):
                return [
                    Change("+", f"enable and start {name} after installing {package}")
                ]
        changes = self.plan_unit(name) if unit["start"] else []
        if not self.systemctl_ok("is-active", "--quiet", name):
            return changes
        if self.pending(restart_action(name)):
            changes.append(Change("~", f"{self.restart_label(name)} (pending)"))
        elif self.changed("triggers", name, unit["triggers"]):
            changes.append(
                Change("~", f"{self.restart_label(name)} (triggers changed)")
            )
        elif self.upgraded(unit):
            changes.append(
                Change(
                    "~",
                    f"{self.restart_label(name)} (after the upgrade of {unit['package']})",
                )
            )
        elif self.pending(reload_action(name)):
            changes.append(Change("~", f"reload {name} (pending)"))
        elif self.changed("reloads", name, unit["reloads"]):
            changes.append(Change("~", f"reload {name} (reload triggers changed)"))
        return changes

    def restart_label(self, name: str) -> str:
        triggered = self.stopping_triggers(name) or []
        if any(self.systemctl_ok("is-active", "--quiet", unit) for unit in triggered):
            return f"restart {name} and its service"
        return f"restart {name}"

    def plan_kernel(self) -> list[Change]:
        """The kernel modules to load and the sysctl values to set."""
        d = self.desired
        pending = [
            module
            for module in d["kernelModules"]
            if not (self.root / "sys/module" / module).is_dir()
        ]
        changes = [Change("~", f"load kernel module {module}") for module in pending]
        for key, value in d["sysctl"].items():
            module = d["sysctlModules"].get(key)
            if (
                module in pending
                and not (self.root / "proc/sys" / key.replace(".", "/")).exists()
            ):
                changes.append(
                    Change("~", f"sysctl {key}: set to {value} after loading {module}")
                )
                continue
            current = self.run("sysctl", "-n", key).stdout.strip()
            if current != value:
                changes.append(Change("~", f"sysctl {key}: {current} -> {value}"))
        return changes

    def plan_capabilities(self) -> list[Change]:
        """The file capabilities to set."""
        changes: list[Change] = []
        for entry in self.desired["fileCapabilities"]:
            path, capability, package = (
                entry["path"],
                entry["capability"],
                entry["package"],
            )
            if not self.files.path(path).exists(
                follow_symlinks=False
            ) and self.package_missing(package):
                changes.append(
                    Change(
                        "+", f"set {capability} on {path} after installing {package}"
                    )
                )
                continue
            target = self.resolve(path)
            if self.run("getcap", target).stdout.strip() != f"{target} {capability}":
                changes.append(Change("~", f"set {capability} on {target}"))
        return changes

    def package_missing(self, package: str) -> bool:
        result = self.run("pacman", "-T", "--", package, check=False)
        return result.returncode == 127 and result.stdout.strip() == package

    def purge(self) -> None:
        """Uninstall: withdraw every record, then Nacre's own prerequisite state.

        Every record is checked for drift before any change. Units other than
        network units stop first. Recorded files, runtime state
        and the repository are withdrawn, then the nix.conf and initramfs
        blocks, with a rebuild of the images. systemd reloads after unit files
        went away. Network units stop last, so a purge over SSH completes its
        boot work first. Packages that Nacre installed go last. System accounts
        are disabled. Accounts and mutable data stay.
        """
        self.recover_intent()
        self.check_etc(converging=False, purge=True)
        self.check_runtime(purge=True)
        self.check_grub(purge=True)
        self.withdraw_extensions(purge=True)
        self.purge_units(network=False)
        # Before the mirrorlist returns: the databases of the locked date name
        # the repository files that the restore downloads.
        self.withdraw_patched(purge=True)
        self.withdraw_repository()
        for record in self.withdrawn(purge=True):
            self.withdraw(record)
        self.withdraw_groups(purge=True)
        self.withdraw_runtime(purge=True)
        # Uninstall removes the initramfs block too, then rebuilds the images.
        for block in self.desired["blocks"]:
            self.purge_block(block)
        self.regenerate_grub()
        if self.pending("units"):
            self.systemd.daemon_reload()
        self.reload_withdrawn(set())
        self.purge_units(network=True)
        # Last: removing a package can remove the network that a session uses.
        self.withdraw_packages(purge=True)
        self.withdraw_accounts(set(), set(), purge=True)
        if self.remove(SYSUSERS):
            print(f"removed {SYSUSERS}; system accounts are disabled and stay")
        # The system generations are Nacre's too; their GC roots go with them.
        profiles = self.root / "nix/var/nix/profiles"
        for link in profiles.glob(f"{SYSTEM_PROFILE}*"):
            if link.is_symlink():
                link.unlink()
        state = self.files.path(STATE)
        if state.exists():
            shutil.rmtree(state)
        print(
            "Nacre is uninstalled; packages from before Nacre, accounts and user data stay."
        )

    def purge_units(self, network: bool) -> None:
        """Disable the authored units of one group; restore its packaged units."""
        d = self.desired
        for unit in d["units"]:
            name = unit["name"]
            if (
                unit["start"]
                and not self.packaged(name)
                and (name in NETWORK_UNITS) == network
                and self.systemctl_ok("is-enabled", "--quiet", name)
            ):
                self.systemd.disable(name, now=True)
        for key in self.state_withdrawn("unit", set(), purge=True):
            if (self.state_records[key]["name"] in NETWORK_UNITS) == network:
                self.restore_unit(key)

    def packaged(self, name: str) -> bool:
        """Whether a package supplies the whole unit file of `name`."""
        return not any(
            entry["unit"] == name and not entry["dropin"]
            for entry in self.desired["etc"]
        )

    def unit_changes(self, key: str) -> list[str]:
        """The systemctl verbs that return a packaged unit to its state before Nacre."""
        record = self.state_records[key]
        name = record["name"]
        verbs: list[str] = []
        if not record["enabled"] and self.systemctl_ok("is-enabled", "--quiet", name):
            verbs.append("disable")
        if not record["active"] and self.systemctl_ok("is-active", "--quiet", name):
            verbs.append("stop")
        return verbs

    def restore_unit(self, key: str) -> None:
        name = self.state_records[key]["name"]
        for verb in self.unit_changes(key):
            if verb == "disable":
                self.systemd.disable(name)
            else:
                self.systemd.stop(name)
            self.actions += 1
            print(
                f"{verb}d {name}, as before Nacre"
                if verb == "disable"
                else f"stopped {name}, as before Nacre"
            )
        self.drop_state(key)

    def withdraw_units(self) -> None:
        """Return each withdrawn packaged unit to its state before Nacre."""
        declared = {unit["name"] for unit in self.desired["units"] if unit["start"]}
        for key in self.state_withdrawn("unit", declared, purge=False):
            self.restore_unit(key)

    def reloads_withdrawn(self, declared: set[str]) -> list[str]:
        """The withdrawn packaged units with reload triggers that keep running."""
        return [
            name
            for name in sorted(self.receipt["reloads"])
            if name not in declared
            # An authored unit file stops before it goes away.
            and not any(
                record["unit"] == name and not record["dropin"]
                for record in self.records.values()
            )
            and self.systemctl_ok("is-active", "--quiet", name)
            and (
                f"unit:{name}" not in self.state_records
                or "stop" not in self.unit_changes(f"unit:{name}")
            )
        ]

    def reload_withdrawn(self, declared: set[str]) -> None:
        """Reload each withdrawn unit that keeps running, after its files went.

        It then drops the configuration that Nacre withdrew. A unit without
        reload triggers is never reloaded.
        """
        for name in self.reloads_withdrawn(declared):
            self.systemd.reload(name)
            self.actions += 1
            print(f"reloaded {name}, as before Nacre")
        for name in set(self.receipt["reloads"]) - declared:
            self.apply("reloads", name, None)

    def purge_repository(self, repository: Repository) -> None:
        """Drop the repository's Include, then its file."""
        # Drop the Include before its target: pacman cannot load a missing include.
        lines = self.files.read("/etc/pacman.conf").splitlines(keepends=True)
        kept = [line for line in lines if line.rstrip("\n") != repository["include"]]
        if kept != lines:
            self.files.write("/etc/pacman.conf", "".join(kept))
        self.remove(repository["path"])

    def purge_block(self, block: Block) -> None:
        """Remove a managed block; restart nix-daemon after its block changes."""
        text = self.without_block(block)
        if text is None or text == self.files.read(block["path"]):
            # A purge that stopped before its rebuild resumes the rebuild.
            if block["action"] == "initramfs" and self.pending("initramfs"):
                self.initramfs()
            return
        if block["action"] == "initramfs":
            self.mark("initramfs")  # Record the intent before the boot change.
        self.files.write(block["path"], text)
        if block["action"] == "initramfs":
            self.initramfs()
        if block["action"] == "nix-daemon" and self.systemctl_ok(
            "is-active", "--quiet", "nix-daemon.service"
        ):
            self.systemd.restart("nix-daemon.service")
