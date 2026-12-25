"""Converge the initramfs and GRUB arguments."""

from __future__ import annotations

import tempfile
from pathlib import Path

import grub
from engine.receipts import file_key
from nix_adapter import Conflict, Files
from schema import Block
from store import CoreStore


class Boot(CoreStore):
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
