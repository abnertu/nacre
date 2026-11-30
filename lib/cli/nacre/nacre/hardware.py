"""Probe public hardware facts for a new machine declaration."""

import os
import posixpath
import re
import stat
import subprocess
import sys
from pathlib import Path

CPU_VENDORS = {"AuthenticAMD": "amd", "GenuineIntel": "intel"}
INITRAMFS_IMAGE = re.compile(r"initramfs-[A-Za-z0-9][A-Za-z0-9._+-]*\.img")


def cpu_microcode(root: Path) -> str | None:
    """Choose the microcode package family from the CPU vendor."""
    try:
        info = (root / "proc/cpuinfo").read_text()
    except OSError:
        return None
    for line in info.splitlines():
        field, _, value = line.partition(":")
        if field.strip() == "vendor_id":
            return CPU_VENDORS.get(value.strip())
    return None


def amd_graphics(root: Path) -> bool:
    """Recognize AMD PCI display controllers from their numeric identifiers."""
    for device in (root / "sys/bus/pci/devices").glob("*"):
        try:
            if (device / "class").read_text().startswith("0x03") and (
                device / "vendor"
            ).read_text().strip() == "0x1002":
                return True
        except OSError:
            # A device can disappear during enumeration.
            continue
    return False


def initramfs_images(root: Path) -> list[str]:
    """List native images with an executable init in the main archive."""
    images: list[str] = []
    for image in sorted((root / "boot").glob("initramfs-*.img")):
        if not INITRAMFS_IMAGE.fullmatch(image.name) or image.name.endswith(
            "-fallback.img"
        ):
            continue
        try:
            metadata = image.lstat()
        except OSError:
            continue
        if not stat.S_ISREG(metadata.st_mode) or not metadata.st_size:
            continue
        command = ["lsinitcpio", "--cpio", "--nocolor", "--verbose", str(image)]
        privileged = not os.access(image, os.R_OK)
        if privileged:
            sudo = ["sudo"] if sys.stdin.isatty() else ["sudo", "--non-interactive"]
            command = [*sudo, "--", *command]
        try:
            archive = subprocess.run(
                command,
                stdout=subprocess.PIPE,
                stderr=None if privileged else subprocess.PIPE,
                text=True,
                check=False,
            )
        except OSError:
            return []
        if archive.returncode == 0 and executable_init(archive.stdout):
            images.append(f"/boot/{image.name}")
    return images


def executable_init(listing: str) -> bool:
    """Check the init entry and any link targets inside the archive listing."""
    entries: dict[str, tuple[str, str]] = {}
    for line in listing.splitlines():
        fields = line.split(maxsplit=8)
        if len(fields) != 9 or len(fields[0]) != 10:
            continue
        mode, name = fields[0], fields[8]
        if mode[0] == "l":
            name, _, target = name.partition(" -> ")
        else:
            target = ""
        entries[posixpath.normpath(name).lstrip("/")] = (mode, target)
    name = "init"
    visited: set[str] = set()
    while name in entries and name not in visited:
        mode, target = entries[name]
        if not target:
            return mode[0] == "-" and any(mode[index] in "xst" for index in (3, 6, 9))
        visited.add(name)
        name = posixpath.normpath(
            posixpath.join(posixpath.dirname(name), target)
        ).lstrip("/")
    return False
