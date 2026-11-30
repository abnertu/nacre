"""Select and confirm an Arch ISO installation target."""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import NotRequired, TypedDict, cast

from iso_bootstrap import BootstrapError, Request, bundled_launcher, provision, resume

ISO_MOUNT = "/run/archiso/bootmnt"
GIB = 1024**3
MIN_SIZE = 32 * GIB
WHOLE_DISK = re.compile(r"/dev/[A-Za-z0-9][A-Za-z0-9._-]*")


class Refusal(Exception):
    """An installation prerequisite failed before disk setup."""


BlockDevice = TypedDict(
    "BlockDevice",
    {
        "path": str,
        "maj:min": str,
        "disk-seq": int | None,
        "type": str,
        "ro": bool,
        "size": int | None,
        "model": str | None,
        "serial": str | None,
        "wwn": str | None,
        "mountpoints": list[str | None] | None,
        "children": NotRequired[list["BlockDevice"]],
    },
)


def descendants(device: BlockDevice) -> list[BlockDevice]:
    return [
        child
        for direct in device.get("children", [])
        for child in [direct, *descendants(direct)]
    ]


@dataclass(frozen=True)
class Disk:
    path: str
    number: str
    sequence: int
    identity: str
    size: int
    model: str
    refusal: str | None

    @classmethod
    def from_device(cls, device: BlockDevice, media: str) -> Disk:
        chain = [device, *descendants(device)]
        identity = (device["wwn"] or device["serial"] or "").strip()
        size = device["size"] or 0
        reason = None
        if any(item["maj:min"] == media for item in chain):
            reason = "backs the installation media"
        elif any(any(item["mountpoints"] or []) for item in chain) or any(
            item["type"] != "part" for item in chain[1:]
        ):
            reason = "is in use"
        elif device["ro"]:
            reason = "is read-only"
        elif size < MIN_SIZE:
            reason = "is smaller than 32 GiB"
        elif (
            not WHOLE_DISK.fullmatch(device["path"])
            or not device["disk-seq"]
            or not identity
            or not identity.isprintable()
        ):
            reason = "has no usable device path or stable identity"
        return cls(
            device["path"],
            device["maj:min"],
            device["disk-seq"] or 0,
            identity,
            size,
            (device["model"] or "").strip(),
            reason,
        )

    def describe(self) -> str:
        return f"{self.path}  {self.size / GIB:.1f} GiB  {self.model}  {self.identity}"


class Live:
    """Read the live operating system, boot mount, and block topology."""

    def __init__(
        self,
        root: Path = Path("/"),
        bin_dir: Path = Path("/usr/bin"),
        uid: int | None = None,
    ):
        self.root = root
        self.bin = bin_dir
        self.uid = os.geteuid() if uid is None else uid

    def query(self, command: str, *args: str) -> str:
        result = subprocess.run(
            [self.bin / command, *args], capture_output=True, text=True, check=False
        )
        if result.returncode:
            raise Refusal(f"{command} failed: {result.stderr.strip()}")
        return result.stdout.strip()

    def media(self) -> str:
        release = self.root / "etc/os-release"
        if (
            platform.machine() != "x86_64"
            or not release.is_file()
            or not re.search(r'^ID=(arch|"arch")$', release.read_text(), re.MULTILINE)
        ):
            raise Refusal(
                "ISO installation requires the official Arch Linux x86_64 ISO"
            )
        if not (self.root / "sys/firmware/efi/efivars").is_dir():
            raise Refusal("boot the official Arch Linux ISO in UEFI mode")
        try:
            media = self.query(
                "findmnt",
                "--noheadings",
                "--raw",
                "--mountpoint",
                ISO_MOUNT,
                "--output",
                "MAJ:MIN",
            )
        except Refusal as error:
            raise Refusal(
                "boot the official Arch Linux ISO directly from its installation media"
            ) from error
        if not re.fullmatch(r"\d+:\d+", media):
            raise Refusal("cannot identify the Arch ISO installation media")
        return media

    def disks(self) -> list[Disk]:
        media = self.media()
        output = self.query(
            "lsblk",
            "--json",
            "--bytes",
            "--tree",
            "--output",
            "NAME,PATH,MAJ:MIN,DISK-SEQ,TYPE,RO,SIZE,MODEL,SERIAL,WWN,MOUNTPOINTS",
        )
        devices = cast(dict[str, list[BlockDevice]], json.loads(output))["blockdevices"]
        if not any(
            device["maj:min"] == media and device["type"] in {"disk", "part", "rom"}
            for top in devices
            for device in [top, *descendants(top)]
        ):
            raise Refusal("cannot identify a directly mounted Arch ISO medium")
        return [
            Disk.from_device(device, media)
            for device in devices
            if device["type"] == "disk"
        ]


def select_disk(disks: list[Disk], path: str) -> Disk:
    for disk in disks:
        if disk.path == path:
            if disk.refusal:
                raise Refusal(f"{path} {disk.refusal}")
            return disk
    raise Refusal(f"{path} is not an available whole disk")


def confirm(live: Live, disk: Disk, terminal: bool) -> Disk:
    if not terminal:
        raise Refusal("disk confirmation needs a terminal")
    if live.uid != 0:
        raise Refusal("run the ISO installer as root")
    phrase = f"ERASE {disk.path} {disk.identity}"
    if input(f"Type {phrase} to erase this disk: ") != phrase:
        raise Refusal("installation cancelled")
    if select_disk(live.disks(), disk.path) != disk:
        raise Refusal(
            "disk identity changed after the preview; start a new installation"
        )
    return disk


def main(
    argv: list[str], live: Live | None = None, terminal: bool | None = None
) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--plan",
        action="store_true",
        help="show the disk and layout without applying it",
    )
    parser.add_argument(
        "--disk", metavar="PATH", help="whole disk to select for the installation"
    )
    parser.add_argument("--user", help="login account to create")
    parser.add_argument("--hostname", help="hostname for the installed system")
    parser.add_argument("--timezone", default="UTC")
    parser.add_argument("--locale", default="en_US.UTF-8")
    parser.add_argument("--repo", default=os.environ.get("NACRE_REPO", ""))
    parser.add_argument("--revision", default=os.environ.get("NACRE_REVISION", ""))
    parser.add_argument(
        "--continue", action="store_true", dest="resume", help=argparse.SUPPRESS
    )
    args = parser.parse_args(argv)
    live = live if live is not None else Live()
    terminal = bool(sys.stdin.isatty()) if terminal is None else terminal
    try:
        if args.resume:
            resume()
            return 0
        disks = live.disks()
        for disk in disks:
            print(disk.describe() + (f" ({disk.refusal})" if disk.refusal else ""))
        print("Layout: GPT, FAT EFI system partition at /efi, and ext4 at /.")
        if args.plan and args.disk is None:
            return 0
        if args.disk is None and not terminal:
            raise Refusal("disk confirmation needs a terminal")
        disk = select_disk(
            disks, cast(str, args.disk) or input("Target disk path: ").strip()
        )
        print(f"Target: {disk.describe()}")
        if not args.plan:
            confirm(live, disk, terminal)
            request = Request(
                user=cast(str, args.user) or input("Login user: ").strip(),
                hostname=cast(str, args.hostname) or input("Hostname: ").strip(),
                timezone=cast(str, args.timezone),
                locale=cast(str, args.locale),
                repo=cast(str, args.repo),
                revision=cast(str, args.revision),
            )
            request.verify(live.root)
            archive = bundled_launcher()
            if live.root != Path("/") or os.geteuid() != 0:
                raise Refusal("base installation needs the live ISO root")
            if select_disk(live.disks(), disk.path) != disk:
                raise Refusal("disk identity changed after confirmation")
            provision(disk.path, disk.sequence, request, archive)
    except (
        Refusal,
        BootstrapError,
        OSError,
        EOFError,
        ValueError,
        subprocess.CalledProcessError,
    ) as error:
        print(f"error: {error or 'installation cancelled'}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("installation interrupted", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
