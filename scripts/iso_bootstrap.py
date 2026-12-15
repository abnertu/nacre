"""Install the Arch base in the ISO and hand off to the selected login user."""

from __future__ import annotations

import fcntl
import json
import os
import pwd
import re
import shlex
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import TypedDict, cast
from urllib.parse import urlsplit

from rules import NAME, SNAPSHOT, newest_snapshot

# scripts/install.sh reads this state and runs nacre-continue
# (bootstrap_state and continue_command).
STATE = Path("/var/lib/nix-config/bootstrap")
MIRRORLIST = Path("/etc/pacman.d/mirrorlist")
# The saved live mirrorlist, restored once before the first plan.
SAVED_MIRRORLIST = STATE / "mirrorlist"
# The Arch Linux Archive and its official mirror. pacman tries the next server
# when one fails, so either serves each archive date.
ARCHIVES = (
    "https://archive.archlinux.org/repos",
    "https://umea.archive.pkgbuild.com/repos",
)
BLKGETDISKSEQ = 0x80081280
BLKRRPART = 0x125F
BLKSSZGET = 0x1268
LOOP_CONFIGURE = 0x4C0A
LOOP_CTL_GET_FREE = 0x4C82
LO_FLAGS_AUTOCLEAR = 4
LO_FLAGS_PARTSCAN = 8
REVISION = re.compile(r"[0-9a-f]{40}")
LAYOUT = """label: gpt

size=1GiB, type=uefi, name="EFI System"
type=linux, name="Arch root"
"""
BASE_PACKAGES = [
    "base",
    "linux",
    "linux-firmware",
    "mkinitcpio",
    "grub",
    "efibootmgr",
    "dosfstools",
    "networkmanager",
    "iptables",
    "nftables",
    "iw",
    "kbd",
    "sudo",
    "openssh",
    "python",
    "git",
    "nix",
    "zsh",
]


class BootstrapError(Exception):
    """The installer could not continue safely."""


@dataclass(frozen=True)
class Request:
    user: str
    hostname: str
    timezone: str
    locale: str
    repo: str
    revision: str
    # The Arch Linux Archive date of the base packages; provision sets it.
    snapshot: str = ""

    def verify(self, root: Path) -> None:
        if not NAME.fullmatch(self.user) or not NAME.fullmatch(self.hostname):
            raise BootstrapError(
                "user and hostname must use lowercase letters, digits, '-' or '_'"
            )
        for database in ("passwd", "group"):
            with (root / "etc" / database).open() as entries:
                if any(line.partition(":")[0] == self.user for line in entries):
                    raise BootstrapError(
                        "choose a regular login user with an unused name"
                    )
        if re.fullmatch(r"nixbld[0-9]*", self.user):
            raise BootstrapError("choose a regular login user with an unused name")
        zone = Path(self.timezone)
        if (
            zone.is_absolute()
            or ".." in zone.parts
            or not (root / "usr/share/zoneinfo" / zone).is_file()
        ):
            raise BootstrapError(
                "select an installed time zone such as UTC or Asia/Taipei"
            )
        supported = (root / "usr/share/i18n/SUPPORTED").read_text().splitlines()
        if not any(line.split() == [self.locale, "UTF-8"] for line in supported):
            raise BootstrapError("select a supported UTF-8 locale such as en_US.UTF-8")
        if self.repo:
            validate_repo(self.repo)
            if not REVISION.fullmatch(self.revision):
                raise BootstrapError(
                    "restore needs the full 40-character machine Git commit"
                )
        elif self.revision:
            raise BootstrapError("--revision requires a machine repository")


def validate_repo(value: str) -> None:
    if re.fullmatch(r"[A-Za-z0-9_.-]+@[A-Za-z0-9.-]+:[A-Za-z0-9_./-]+", value):
        return
    parsed = urlsplit(value)
    if (
        parsed.scheme not in {"https", "http", "ssh"}
        or not parsed.hostname
        or not parsed.path
        or parsed.password
        or parsed.query
        or parsed.fragment
        or (parsed.scheme != "ssh" and parsed.username)
        or not all(
            character.isprintable() and not character.isspace() for character in value
        )
    ):
        raise BootstrapError(
            "enter a machine HTTP or SSH repository URL without credentials"
        )


class Release(TypedDict):
    flake: str
    machineInput: str


def run(*command: str | Path, input: str | None = None) -> None:
    subprocess.run(command, input=input, text=True, check=True)


def read(*command: str | Path) -> str:
    return subprocess.check_output(command, text=True).strip()


def bundled_launcher() -> Path:
    launcher = Path(sys.argv[0]).resolve()
    if not zipfile.is_zipfile(launcher):
        raise BootstrapError(
            "download the bundled install.sh release asset to install the OS"
        )
    return launcher


def target_partitions(disk: str) -> tuple[str, str]:
    run("udevadm", "settle")
    lines = read("lsblk", "--noheadings", "--raw", "--output", "PATH,PARTN", disk)
    partitions: dict[str, str] = {}
    for line in lines.splitlines():
        fields = line.split()
        if len(fields) == 2:
            partitions[fields[1]] = fields[0]
    if set(partitions) != {"1", "2"} or len(set(partitions.values())) != 2:
        raise BootstrapError(
            "the target did not expose the expected two new partitions"
        )
    return partitions["1"], partitions["2"]


def disk_sequence(descriptor: int) -> int:
    value = fcntl.ioctl(descriptor, BLKGETDISKSEQ, bytes(8))
    return int.from_bytes(value, sys.byteorder)


@contextmanager
def format_device(path: str, sequence: int) -> Generator[str]:
    """Give the native formatters a loop device backed by the verified open disk."""
    target = os.open(path, os.O_RDWR | os.O_EXCL | os.O_NOFOLLOW)
    try:
        if disk_sequence(target) != sequence:
            raise BootstrapError("disk identity changed before opening the target")
        sector = fcntl.ioctl(target, BLKSSZGET, bytes(4))
        control = os.open("/dev/loop-control", os.O_RDWR)
        try:
            number = fcntl.ioctl(control, LOOP_CTL_GET_FREE)
        finally:
            os.close(control)
        device = f"/dev/loop{number}"
        loop = os.open(device, os.O_RDWR)
        try:
            # Linux struct loop_config: fd, block size, and the loop_info64 flags.
            settings = bytearray(304)
            struct.pack_into(
                "=II", settings, 0, target, int.from_bytes(sector, sys.byteorder)
            )
            struct.pack_into("=I", settings, 60, LO_FLAGS_AUTOCLEAR | LO_FLAGS_PARTSCAN)
            fcntl.ioctl(loop, LOOP_CONFIGURE, settings)
            yield device
            os.fsync(loop)
        finally:
            os.close(loop)
        fcntl.ioctl(target, BLKRRPART)
    finally:
        os.close(target)


def mount_partition(partition: str, root: Path, filesystem: str, sequence: int) -> None:
    """Verify a read-only mount before allowing system installation to write it."""
    options = "ro,noload" if filesystem == "ext4" else "ro"
    run("mount", "-t", filesystem, "-o", options, partition, root)
    try:
        number = read("findmnt", "-nro", "MAJ:MIN", "--mountpoint", root)
        if not re.fullmatch(r"[0-9]+:[0-9]+", number):
            raise BootstrapError("cannot verify the installed partition mount")
        descriptor = os.open(f"/dev/block/{number}", os.O_RDONLY)
        try:
            if disk_sequence(descriptor) != sequence:
                raise BootstrapError(
                    "the mounted partition belongs to a different disk"
                )
        finally:
            os.close(descriptor)
        run("mount", "-o", "remount,rw", root)
    except BaseException:
        run("umount", root)
        raise


def archive_mirrorlist(
    date: str, mirrors: Sequence[str] = (), archives: Sequence[str] = ARCHIVES
) -> str:
    """The mirrorlist of one archive date, as `arch.snapshot` and `arch.mirrors` write it."""
    cache = "".join(f"CacheServer = {url}\n" for url in mirrors)
    path = f"{date.replace('-', '/')}/$repo/os/$arch"
    return cache + "".join(f"Server = {archive}/{path}\n" for archive in archives)


@contextmanager
def pacman_config(
    snapshot: str,
    config: Path = Path("/etc/pacman.conf"),
    mirrorlist: Path = MIRRORLIST,
    archives: Sequence[str] = ARCHIVES,
    mirrors: bool = True,
) -> Generator[list[str]]:
    """pacstrap options that install from the archive date.

    The live mirrors serve package files as cache servers; only the archive
    date serves databases, so the versions stay those of that date.
    """
    from mirrors import live_mirrors

    server = archive_mirrorlist(
        snapshot, live_mirrors(mirrorlist) if mirrors else [], archives
    )
    lines = config.read_text().splitlines(keepends=True)
    include = re.compile(r"\s*Include\s*=\s*/etc/pacman\.d/mirrorlist\s*")
    replaced = [server if include.fullmatch(line) else line for line in lines]
    if replaced == lines:
        raise BootstrapError("the live pacman.conf has no mirrorlist repository")
    with tempfile.NamedTemporaryFile("w", suffix=".conf") as file:
        file.write("".join(replaced))
        file.flush()
        yield ["-C", file.name]


def rank_mirrors() -> None:
    """Rank the live mirrors by download rate; archiso ranks them by sync age.

    Ranking only speeds up downloads: on failure the live list stays, and the
    archive date still serves every package that no mirror has.
    """
    # The ISO's own reflector run would replace the ranked list when it ends.
    try:
        subprocess.run(["systemctl", "stop", "reflector.service"], check=False)
        ranked = subprocess.run(
            [
                "reflector",
                "--protocol",
                "https",
                "--latest",
                "20",
                "--sort",
                "rate",
                "--number",
                "5",
                "--save",
                str(MIRRORLIST),
            ],
            check=False,
        ).returncode
    except FileNotFoundError:
        ranked = 127
    if ranked != 0:
        print("warning: reflector failed; keeping the live mirrorlist", file=sys.stderr)


def provision(disk: str, sequence: int, request: Request, archive: Path) -> None:
    """Install a fresh GPT system after the caller confirms the target."""
    from hardware import cpu_microcode

    # The base and the first deployment then install the same package versions.
    request = replace(request, snapshot=newest_snapshot())
    rank_mirrors()
    root = Path(tempfile.mkdtemp(prefix="nix-config-install-", dir="/mnt"))
    mounted = False
    try:
        with format_device(disk, sequence) as device:
            run(
                "sfdisk",
                "--lock=yes",
                "--wipe",
                "always",
                "--wipe-partitions",
                "always",
                device,
                input=LAYOUT,
            )
            efi, system = target_partitions(device)
            run("mkfs.fat", "-F", "32", efi)
            run("mkfs.ext4", "-F", system)
            ids = [
                read("blkid", "-s", "PARTUUID", "-o", "value", partition)
                for partition in (efi, system)
            ]
        run("udevadm", "settle")
        efi, system = (f"/dev/disk/by-partuuid/{partuuid}" for partuuid in ids)
        mount_partition(system, root, "ext4", sequence)
        mounted = True
        (root / "efi").mkdir()
        mount_partition(efi, root / "efi", "vfat", sequence)
        vendor = cpu_microcode(Path("/"))
        packages = BASE_PACKAGES + ([f"{vendor}-ucode"] if vendor else [])
        try:
            with pacman_config(request.snapshot) as options:
                run("pacstrap", *options, "-K", root, *packages)
        except subprocess.CalledProcessError:
            # A mirror can serve a package without its signature, which pacman
            # fetches only from that mirror. The archive date serves the rest.
            print("A mirror failed; installing the rest from the archive date")
            with pacman_config(request.snapshot, mirrors=False) as options:
                run("pacstrap", *options, "-K", root, *packages)
        configure_base(root, request, archive)
    finally:
        if mounted:
            run("umount", "--recursive", root)
        root.rmdir()
    print(f"Arch is ready. Reboot from {disk} and sign in as {request.user}.")
    print("Run nacre-continue to finish the workstation.")


def configure_base(root: Path, request: Request, archive: Path) -> None:
    (root / "etc/fstab").write_text(read("genfstab", "-U", root) + "\n")
    (root / "etc/hostname").write_text(request.hostname + "\n")
    (root / "etc/locale.gen").write_text(f"{request.locale} UTF-8\n")
    (root / "etc/locale.conf").write_text(f"LANG={request.locale}\n")
    localtime = root / "etc/localtime"
    localtime.unlink(missing_ok=True)
    localtime.symlink_to(f"/usr/share/zoneinfo/{request.timezone}")
    run("arch-chroot", root, "locale-gen")
    run(
        "arch-chroot",
        root,
        "useradd",
        "-m",
        "-G",
        "wheel",
        "-s",
        "/usr/bin/bash",
        request.user,
    )
    print(f"Set the login password for {request.user}.", flush=True)
    run("arch-chroot", root, "passwd", request.user)
    sudoers = root / "etc/sudoers.d/60-nix-config-bootstrap"
    sudoers.write_text("%wheel ALL=(ALL:ALL) ALL\n")
    sudoers.chmod(0o440)
    run("systemctl", "--root", root, "enable", "NetworkManager.service")
    run(
        "arch-chroot",
        root,
        "grub-install",
        "--target=x86_64-efi",
        "--efi-directory=/efi",
        "--bootloader-id=Arch",
    )
    run("arch-chroot", root, "grub-mkconfig", "-o", "/boot/grub/grub.cfg")
    write_handoff(root, request, archive)


def write_handoff(root: Path, request: Request, archive: Path) -> None:
    from mirrors import live_mirrors

    state = root / STATE.relative_to("/")
    state.mkdir(parents=True)
    (state / "request.json").write_text(json.dumps(asdict(request)) + "\n")
    # pacstrap copied the live mirrorlist. Keep it for the first plan, and
    # install the prerequisites from the archive date until then.
    mirrorlist = root / MIRRORLIST.relative_to("/")
    shutil.copyfile(mirrorlist, state / SAVED_MIRRORLIST.name)
    mirrorlist.write_text(
        archive_mirrorlist(request.snapshot, live_mirrors(mirrorlist))
    )
    shutil.copyfile(archive, state / "launcher.pyz")
    with zipfile.ZipFile(archive) as bundle:
        (state / "install.sh").write_bytes(bundle.read("installed.sh"))
    command = root / "usr/local/bin/nacre-continue"
    command.parent.mkdir(parents=True, exist_ok=True)
    command.write_text(
        f'#!/bin/sh\nexec /usr/bin/python3 {STATE}/launcher.pyz --continue "$@"\n'
    )
    command.chmod(0o755)
    message = root / "etc/profile.d/60-nix-config-bootstrap.sh"
    message.write_text(
        f'if [ "$(id -un)" = {shlex.quote(request.user)} ] && [ -t 0 ] && '
        f"[ ! -f {STATE}/completed ]; then\n"
        "    printf '%s\\n' 'Run nacre-continue to finish this installation.'\nfi\n"
    )


def clone_machine(request: Request, machine: Path, home: Path) -> None:
    machine.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix=".nix-config-clone-", dir=machine.parent
    ) as staging:
        clone = Path(staging) / "machine"
        run("git", "init", "--quiet", clone)
        run("git", "-C", clone, "remote", "add", "origin", request.repo)
        run("git", "-C", clone, "fetch", "--no-tags", "origin", request.revision)
        run("git", "-C", clone, "checkout", "--detach", request.revision)
        check_machine(clone, request, home)
        clone.rename(machine)


def restored_configuration(machine: Path, request: Request) -> tuple[str, str] | None:
    """The committed and the expected configuration.nix of a restore.

    The expected file moves a single literal, older `arch.snapshot` to the
    date that the base came from. Any other revision keeps its declaration.
    """
    # Bytes keep the committed line endings, so only the date can differ.
    shown = subprocess.run(
        ["git", "-C", machine, "show", f"{request.revision}:configuration.nix"],
        capture_output=True,
        check=False,
    )
    if shown.returncode:
        return None
    committed = shown.stdout.decode()
    found = SNAPSHOT.findall(committed)
    if len(found) != 1 or found[0][1] >= request.snapshot:
        return None
    return committed, SNAPSHOT.sub(rf"\g<1>{request.snapshot}\g<3>", committed)


def check_machine(machine: Path, request: Request, home: Path) -> None:
    target = str(machine)
    if request.repo:
        if read("git", "-C", machine, "rev-parse", "HEAD") != request.revision:
            raise BootstrapError(
                "the checkout differs from the selected machine revision"
            )
        config = machine / "configuration.nix"
        restored = restored_configuration(machine, request)
        if restored and not config.is_symlink() and config.is_file():
            committed, expected = restored
            if config.read_bytes().decode() == committed:
                config.write_bytes(expected.encode())
        changed = read(
            "git", "-C", machine, "diff", "--name-only", "HEAD", "--"
        ).splitlines()
        if changed and not (
            restored
            and changed == ["configuration.nix"]
            and not config.is_symlink()
            and config.read_bytes().decode() == restored[1]
        ):
            raise BootstrapError(
                "restore the committed machine files before continuing"
            )
        lock = machine / "flake.lock"
        if (
            lock.is_symlink()
            or not lock.is_file()
            or not read(
                "git", "-C", machine, "ls-tree", "HEAD", "--", "flake.lock"
            ).startswith(("100644 blob ", "100755 blob "))
        ):
            raise BootstrapError("restore requires a committed flake.lock")
        target = f"git+{machine.as_uri()}?rev={request.revision}"
    read("nix", "flake", "metadata", "--no-update-lock-file", target)
    identity = cast(
        dict[str, str],
        json.loads(
            read(
                "nix",
                "eval",
                "--no-update-lock-file",
                "--json",
                f"{target}#lib.configuration",
                "--apply",
                "cfg: let user = cfg.deployment.username; in { inherit user; home = cfg.users.users.${user}.homeDirectory; }",
            )
        ),
    )
    if identity["user"] != request.user:
        raise BootstrapError(
            "the selected machine's deployment user differs from this login"
        )
    if identity["home"] != str(home):
        raise BootstrapError(
            f"the selected machine must declare {home} as the login home"
        )


def resume() -> None:
    request = Request(**json.loads((STATE / "request.json").read_text()))
    account = pwd.getpwuid(os.getuid())
    if os.geteuid() == 0 or account.pw_name != request.user:
        raise BootstrapError(f"sign in as {request.user} to continue the installation")
    if not sys.stdin.isatty():
        raise BootstrapError("continue the installation in a terminal")
    home = Path(account.pw_dir)
    if Path.home() != home:
        raise BootstrapError("continue from the target user's login home")
    state = home / ".local/state/nix-config"
    state.mkdir(parents=True, exist_ok=True)
    with (state / "bootstrap.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise BootstrapError(
                "another terminal is continuing this installation"
            ) from error
        complete_setup(request, home)


def restore_mirrorlist() -> None:
    """Put the live mirrorlist back once, before Nacre adopts it as the original."""
    if SAVED_MIRRORLIST.is_file():
        run("sudo", "install", "-m", "0644", SAVED_MIRRORLIST, MIRRORLIST)
        run("sudo", "rm", "--", SAVED_MIRRORLIST)


def require_running_kernel() -> None:
    if not (Path("/usr/lib/modules") / os.uname().release).is_dir():
        raise BootstrapError(
            "reboot into the installed kernel, then run nacre-continue again"
        )


def new_machine(machine: Path, request: Request, launcher: list[str], ref: str) -> None:
    machine.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix=".nix-config-create-", dir=machine.parent
    ) as staging:
        target = Path(staging) / "machine"
        run(
            *launcher,
            "--dir",
            target,
            "install",
            "--checkout-only",
            "--nacre-input",
            ref,
            "--yes",
            "--user",
            request.user,
            "--hostname",
            request.hostname,
            "--role",
            "workstation",
            "--timezone",
            request.timezone,
            "--locale",
            request.locale,
            "--snapshot",
            request.snapshot,
        )
        run("nix", "flake", "lock", target)
        # A new machine locks its AUR packages at head before its first plan.
        try:
            run(*launcher, "--dir", target, "upgrade", "aur", "--yes")
        except subprocess.CalledProcessError as error:
            raise BootstrapError(
                "nacre upgrade aur failed; run nacre-continue when the AUR answers"
            ) from error
        tracked = ["flake.lock", "configuration.nix"]
        if (target / "aur.lock").exists():
            tracked.append("aur.lock")
        run("git", "-C", target, "add", "--", *tracked)
        target.rename(machine)


def machine_checkout(home: Path) -> Path:
    """The machine checkout: `$XDG_CONFIG_HOME/nacre`, else `~/.config/nacre`."""
    config = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
    if not config.is_absolute():
        raise BootstrapError("XDG_CONFIG_HOME must be an absolute path")
    return config / "nacre"


def complete_setup(request: Request, home: Path) -> None:
    complete = STATE / "completed"
    if complete.is_file():
        print("This installation has already completed.")
        return
    with zipfile.ZipFile(bundled_launcher()) as bundle:
        release = cast(Release, json.loads(bundle.read("release.json")))
    require_running_kernel()
    run("bash", STATE / "install.sh", "--prepare-only")
    require_running_kernel()
    restore_mirrorlist()
    # The checkout rule of nacre's common.config_home and install.sh.
    machine = machine_checkout(home)
    ref = release["flake"]
    launcher = ["nix", "run", "--no-update-lock-file", f"{ref}#nacre", "--"]
    if request.repo and not (machine / "flake.nix").exists():
        # clone_machine checks the clone itself.
        clone_machine(request, machine, home)
    else:
        if not (machine / "flake.nix").exists():
            new_machine(machine, request, launcher, release["machineInput"])
        check_machine(machine, request, home)
    if (
        input(
            "Prepare any external state, then type CONTINUE to plan this deployment: "
        )
        != "CONTINUE"
    ):
        raise BootstrapError("setup is pending; run nacre-continue when ready")
    check_machine(machine, request, home)
    cli = [
        "env",
        "NACRE_NO_UPDATE_LOCK_FILE=1",
        # The first deployment keeps the date that the base came from.
        "NACRE_KEEP_SNAPSHOT=1",
        *launcher,
        "--dir",
        str(machine),
    ]
    run(*cli, "plan")
    if input("Apply this workstation deployment? [y/N] ").strip().lower() != "y":
        raise BootstrapError("setup is pending; run nacre-continue when ready")
    check_machine(machine, request, home)
    try:
        run(*cli, "upgrade", "system")
    except subprocess.CalledProcessError as error:
        if error.returncode == os.EX_TEMPFAIL:
            require_running_kernel()
        raise
    check_machine(machine, request, home)
    if request.repo and read("git", "-C", machine, "diff", "--name-only", "HEAD", "--"):
        print(
            f"The first deployment moved arch.snapshot to {request.snapshot}, "
            "the date of the base installation. Commit configuration.nix on a "
            "branch, then run nacre switch."
        )
    if (home / ".zprofile").is_file():
        run("sudo", "usermod", "--shell", "/usr/bin/zsh", request.user)
    run("sudo", "touch", complete)
