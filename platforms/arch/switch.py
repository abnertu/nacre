"""arch-switch: converge Arch-native policy, then leave Home Manager to its stage.

Package operations and AUR builds run here because makepkg must run as the
login user; the privileged adapters own every file, unit and runtime change. package.nix
supplies every path and declared value as one JSON config; tests supply an
isolated filesystem and fake native commands the same way.
"""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import threading
from collections.abc import Callable, Generator
from pathlib import Path
from typing import NamedTuple, NoReturn, TypedDict, cast

from nix_adapter import Progress
from nix_adapter.cli import OPTIONAL_NOT_READY
from nix_adapter.plan import STYLES

USAGE = (
    "usage: arch-switch [--plan | --update | --uninstall | --forget RECORD] [--verbose]"
)
# Record kinds of the core adapter (core/receipts.py); the others are system's.
CORE_KINDS = (
    "file",
    "repository",
    "group",
    "capability",
    "sysctl",
    "module",
    "extension",
    "account",
    "system-group",
    "package",
    "dependency",
    "patchedpackage",
    "aurbuild",
    "unit",
)
# `nacre switch` offers `nacre upgrade system` on this status (lib/cli upgrade.py).
MISSING_PACKAGES = 3
# Where arch-switch fetches a locked AUR commit: the AUR, else its GitHub mirror.
AUR_SOURCES = (
    "https://aur.archlinux.org/{base}.git",
    "https://github.com/archlinux/aur.git",
)
# The seconds a `sudo -n -v` of the timestamp refresh may run. A renewal
# can block while another sudo waits at its prompt.
SUDO_RENEW_LIMIT = 10
# The archive-alone download runs after a mirror failure. A stall of the
# archive ends every transfer in flight; each run resumes from the cache.
ARCHIVE_DOWNLOADS = 3
# The directory under the XDG cache home that holds Nacre's builds.
CACHE = "nacre"
# The native package builds: their PATH, package file suffix and architecture.
NATIVE_PATH = "/usr/local/sbin:/usr/local/bin:/usr/bin"
PKGEXT = ".pkg.tar.zst"
ARCH = "x86_64"
# The core adapter's pending markers (core/receipts.py STATE), and the
# marker of a queued AUR build (core/packages.py AUR_ACTION).
STATE = "var/lib/nix-config/arch"
AUR_MARKER = "aurbuild-{name}.pending"
# The `.SRCINFO` fields that the review flags, the lock version and the
# dependency download read, with their `_<arch>` forms.
SRCINFO_FIELDS = re.compile(
    r"(?:source|depends|makedepends|checkdepends"
    r"|(?:ck|md5|sha1|sha224|sha256|sha384|sha512|b2)sums)(?:_\w+)?"
    r"|pkgver|pkgrel|epoch|install|validpgpkeys"
)
# The checksum arrays of makepkg that Nacre verifies, in the order it picks
# one, with their hashlib names: b2sum prints the 64-byte BLAKE2b digest.
CHECKSUMS = {
    "sha512": "sha512",
    "b2": "blake2b",
    "sha384": "sha384",
    "sha256": "sha256",
    "sha224": "sha224",
    "sha1": "sha1",
    "md5": "md5",
}
# makepkg's VCS protocols: their sources are clones, never verifiable files.
VCS_PROTOCOLS = frozenset({"bzr", "fossil", "git", "hg", "svn"})


class Source(NamedTuple):
    """A verifiable source of a `.SRCINFO`: its file name in SRCDEST, the
    hashlib name of its checksum, and the checksum in lowercase."""

    name: str
    hasher: str
    checksum: str


class Adapter(TypedDict):
    adapter: str
    manifest: str


class Group(TypedDict):
    """A resource group of the engine; `declared` is false when it is empty."""

    name: str
    label: str
    declared: bool
    notReady: str


class Extension(TypedDict):
    """A feature or machine adapter: platforms/arch/module.nix."""

    name: str
    label: str
    requires: list[str]
    notReady: str
    purge: bool


class Patched(TypedDict):
    """A native package that arch-switch builds from a rendered PKGBUILD."""

    name: str
    version: str
    # The store name of the patched source, which the package installs.
    marker: str
    pkgbuild: str


class AurEntry(TypedDict):
    """The aur.lock entry of a declared AUR package, with its hold state."""

    base: str
    commit: str
    version: str
    maintainer: str | None
    hold: bool


class Config(TypedDict):
    fsRoot: str
    nativeBin: str
    adapterPython: str
    adapters: dict[str, Adapter]
    groups: list[Group]
    extensions: list[Extension]
    lizardbyteConf: str
    curl: str
    tar: str
    expectedUser: str
    pacman: list[str]
    lizardbyte: list[str]
    aur: list[str]
    hold: list[str]
    patched: list[Patched]
    userServices: list[str]
    # The locked Arch Linux Archive date, or None to follow the mirrors.
    snapshot: str | None
    # The aur.lock entry of each declared AUR package that has one.
    aurLock: dict[str, AurEntry]
    # The makepkg lines that wrap the download agents with this generation's
    # makepkg_download.py.
    makepkgAgents: str
    # The name of the makepkg.conf.d drop-in that holds the lines of the last
    # deployed generation, for other makepkg runs.
    makepkgDropin: str
    # The seconds between two renewals of the sudo timestamp in a deployment.
    sudoRefresh: float


class Failure(Exception):
    """A deployment stop: the message to print and the exit status."""

    def __init__(self, message: str, code: int = 1):
        super().__init__(message)
        self.code = code


def renew_sudo(sudo: str) -> subprocess.Popen[bytes]:
    """Start `sudo -n -v`, which renews a valid timestamp and never asks.

    arch-switch is its parent, as for every stage, so the renewal serves
    each sudo `timestamp_type`. Nothing reaches the terminal.
    """
    return subprocess.Popen(
        [sudo, "-n", "-v"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def kill_renewal(process: subprocess.Popen[bytes]) -> None:
    """Kill and reap a renewal. sudo runs with real uid 0 and can refuse
    the signal; it then ends by itself, and nothing waits for it."""
    try:
        process.kill()
    except (PermissionError, ProcessLookupError):
        return
    process.wait()


def renewed(process: subprocess.Popen[bytes]) -> bool:
    """Wait for a renewal; kill it at its limit, as a refusal."""
    try:
        return process.wait(SUDO_RENEW_LIMIT) == 0
    except subprocess.TimeoutExpired:
        kill_renewal(process)
        return False


class SudoRefresh:
    """Renew the sudo timestamp at an interval, so a deployment asks once.

    The refresh only extends a timestamp that the operator opened at sudo's
    own prompt. One refusal ends it without a message, so a policy without
    a timestamp logs no refusal for each interval. A later successful
    validation starts it again.
    """

    def __init__(self, sudo: str, interval: float):
        self.sudo = sudo
        self.interval = interval
        self.lock = threading.Lock()
        # The stop event of the running refresh, and its command in flight.
        self.stopping: threading.Event | None = None
        self.running: subprocess.Popen[bytes] | None = None

    def start(self) -> None:
        """Start the refresh unless one runs."""
        with self.lock:
            if self.stopping is None:
                self.stopping = threading.Event()
                threading.Thread(
                    target=self.run, args=(self.stopping,), daemon=True
                ).start()

    def run(self, stopping: threading.Event) -> None:
        """Renew after each interval until a refusal or the stop.

        An error, such as a failed start of sudo, counts as a refusal and
        prints nothing over the progress display.
        """
        while not stopping.wait(self.interval):
            try:
                with self.lock:
                    if stopping.is_set():
                        return
                    process = self.running = renew_sudo(self.sudo)
                ok = renewed(process)
            except Exception:
                ok = False
            with self.lock:
                self.running = None
                if not ok and self.stopping is stopping:
                    self.stopping = None
            if not ok:
                return

    def stop(self) -> None:
        """End the refresh at once: kill and reap a command in flight."""
        with self.lock:
            if self.stopping is not None:
                self.stopping.set()
            self.stopping = None
            process, self.running = self.running, None
        if process is not None:
            kill_renewal(process)


class Switch:
    """One arch-switch run: its configuration, terminal and work directory."""

    def __init__(self, config: Config, verbose: bool, progress: Progress):
        self.config = config
        self.verbose = verbose
        self.progress = progress
        self.root = Path(config["fsRoot"] or "/")
        self.bin = Path(config["nativeBin"])
        self.kernel = os.uname().release
        self.work = Path(tempfile.mkdtemp(prefix="arch-switch-"))
        self.refresh = SudoRefresh(str(self.bin / "sudo"), config["sudoRefresh"])
        # Plan markers keep the adapters' colors on an interactive terminal.
        self.color = (
            not verbose
            and sys.stdout.isatty()
            and sys.stderr.isatty()
            and os.environ.get("TERM", "dumb") != "dumb"
            and "NO_COLOR" not in os.environ
            and not os.environ.get("CI")
        )

    # Native commands own the terminal while they run.
    def native(
        self, command: str, *args: str, capture: bool = False, check: bool = True
    ) -> subprocess.CompletedProcess[str]:
        """Run `/usr/bin/<command>` with the terminal released to it.

        Raise `Failure` with the command's exit status when it fails and
        `check` is set; the command has already printed its own diagnostics.
        """
        with self.progress.external_output():
            result = subprocess.run(
                [str(self.bin / command), *args],
                text=True,
                capture_output=capture,
                check=False,
            )
        if check and result.returncode != 0:
            raise Failure("", result.returncode)
        return result

    def root_command(self, command: str, *args: str) -> None:
        """Run a native command through sudo."""
        self.native("sudo", str(self.bin / command), *args)

    def validate_sudo(self) -> None:
        """Run the checked `sudo -v`, then keep its timestamp alive."""
        self.native("sudo", "-v")
        self.refresh.start()

    def say(self, line: str, *, error: bool = False) -> None:
        """Print one line, to stderr when `error` is set."""
        with self.progress.external_output():
            print(line, file=sys.stderr if error else sys.stdout, flush=True)

    def plan_line(self, kind: str, text: str) -> None:
        """Print a plan line, colored by its kind on a terminal."""
        line = f"{kind} {text}"
        self.say(f"\033[{STYLES[kind]}m{line}\033[0m" if self.color else line)

    def skip(self, name: str, reason: str) -> None:
        """Report that optional module `name` is skipped, and why."""
        line = f"SKIP optional module {name}: {reason}"
        self.say(f"\033[1;33m{line}\033[0m" if self.color else line, error=True)

    def report(self, title: str, details: str) -> None:
        """Print `details` under the heading `title` on stderr, if there are any."""
        if details.strip():
            heading = f"\033[1;31m{title}:\033[0m" if self.color else f"{title}:"
            self.say(heading + "\n" + details.rstrip("\n"), error=True)

    def adapter(self, name: str, phase: str, manifest: str | None = None) -> int:
        """Run phase `phase` of adapter `name` as root; return its exit status.

        `manifest` replaces the packaged manifest, for a request such as forget.
        """
        entry = self.config["adapters"][name]
        args = [
            self.config["adapterPython"],
            entry["adapter"],
            manifest or entry["manifest"],
            phase,
        ]
        if self.verbose:
            args.append("--verbose")
        if phase == "plan" and self.color:
            args.append("--color")
        return self.native("sudo", *args, check=False).returncode

    def require(self, name: str, phase: str) -> None:
        """Run an adapter phase; raise `Failure` with its status when it fails."""
        status = self.adapter(name, phase)
        if status != 0:
            raise Failure("", status)

    def optional_preflight(self, name: str, label: str, reason: str) -> bool:
        """Preflight an optional module; return whether it is ready.

        Report a skip when its preparation never completed; raise `Failure`
        on any other failure.
        """
        status = self.adapter(name, "preflight")
        if status == OPTIONAL_NOT_READY:
            self.skip(label, reason)
            return False
        if status != 0:
            raise Failure("", status)
        return True

    def optional_converge(self, name: str, description: str) -> None:
        """Converge a module that preflight found ready.

        Raise `Failure` if it became not ready since preflight, or if it fails.
        """
        status = self.adapter(name, "converge")
        if status == OPTIONAL_NOT_READY:
            raise Failure(f"{description} changed after preflight; deployment stopped")
        if status != 0:
            raise Failure("", status)

    def groups_preflight(self) -> dict[str, bool]:
        """Preflight each group; return whether each is declared and prepared.

        An undeclared group is checked too: its withdrawal can meet a conflict.
        """
        ready: dict[str, bool] = {}
        for group in self.config["groups"]:
            name = group["name"]
            ready[name] = (
                self.optional_preflight(name, name, group["notReady"])
                and group["declared"]
            )

        return ready

    def active_groups(self, ready: dict[str, bool]) -> list[Group]:
        """The groups that have work: all but a declared one that is not prepared."""
        return [
            group
            for group in self.config["groups"]
            if ready[group["name"]] or not group["declared"]
        ]

    def extensions_preflight(self, ready: dict[str, bool]) -> list[str]:
        """Preflight each extension whose requirements are ready; return the ready ones."""
        prepared: list[str] = []
        for extension in self.config["extensions"]:
            missing = [name for name in extension["requires"] if not ready[name]]
            if missing:
                self.skip(extension["label"], f"{', '.join(missing)} is not ready")
            elif self.optional_preflight(
                extension["name"], extension["label"], extension["notReady"]
            ):
                prepared.append(extension["name"])
        return prepared

    def kernel_replaced(self) -> bool:
        """Whether the running kernel has no installed modules, so it needs a reboot."""
        return not (self.root / "usr/lib/modules" / self.kernel).is_dir()

    def check_kernel(self) -> None:
        """Raise `Failure` (`os.EX_TEMPFAIL`) if the running kernel has no installed modules."""
        if self.kernel_replaced():
            raise Failure(
                f"kernel modules do not match running kernel {self.kernel}; "
                "reboot, then rerun the deployment",
                os.EX_TEMPFAIL,
            )

    def installed(self) -> set[str]:
        """Names of every installed pacman package."""
        # One query for every installed name, instead of one per package.
        return set(
            self.native("pacman", "--query", "--quiet", capture=True).stdout.split()
        )

    def nix_version(self) -> str:
        """The installed `nix` package and its version, or nothing without it."""
        return self.native(
            "pacman", "--query", "nix", capture=True, check=False
        ).stdout.strip()

    def missing_packages(self) -> list[str]:
        """Declared packages that are not installed, in declaration order."""
        c = self.config
        installed = self.installed()
        unbuilt = [patched["name"] for patched in self.unbuilt_patched()]
        # A patched package is one install: its build replaces the repository one.
        return [
            package
            for package in (*c["pacman"], *c["lizardbyte"], *c["aur"])
            if package not in installed and package not in unbuilt
        ] + [f"{name} (patched build)" for name in unbuilt]

    def unbuilt_patched(self) -> list[Patched]:
        """Declared patched packages whose build is not installed or does not start."""
        unbuilt: list[Patched] = []
        for patched in self.config["patched"]:
            name = patched["name"]
            query = self.native("pacman", "--query", name, capture=True, check=False)
            marker = self.root / "usr/share" / name / "nacre-source"
            current = (
                query.stdout.strip() == f"{name} {patched['version']}"
                and marker.is_file()
                and marker.read_text().strip() == patched["marker"]
                and self.native(name, "--version", capture=True, check=False).returncode
                == 0
            )
            if not current:
                unbuilt.append(patched)
        return unbuilt

    def held_upgrade(self, names: list[str]) -> list[str]:
        """Options and targets for an upgrade that keeps held packages.

        Naming a target overrides --ignore, so installed held packages are left
        out of the targets; missing ones still install.
        """
        # Nacre's own builds of patched packages stay out of the repository upgrade.
        hold = [*self.config["hold"], *(p["name"] for p in self.config["patched"])]
        if not hold:
            return ["--", *names]
        held = set(hold) & self.installed()
        targets = [name for name in names if name.split("/")[-1] not in held]
        return ["--ignore", ",".join(hold), "--", *targets]

    def require_multilib(self) -> None:
        """Raise `Failure` if lib32 packages are declared without multilib."""
        for package in self.config["pacman"]:
            if package.startswith("lib32-"):
                multilib = self.native(
                    "pacman-conf",
                    "--repo",
                    "multilib",
                    "Server",
                    capture=True,
                    check=False,
                )
                if multilib.returncode != 0:
                    raise Failure(
                        f"declared package {package} requires the [multilib] "
                        "repository in /etc/pacman.conf"
                    )
                return

    def resolve_inventory(self) -> None:
        """Check that every declared package resolves; change nothing.

        Raise `Failure` with pacman's or the repository's diagnostics when a
        package does not resolve. The AUR lock resolves the AUR packages.
        """
        self.require_multilib()
        self.resolve_pacman()
        if self.config["lizardbyte"]:
            self.resolve_lizardbyte()

    def resolve_pacman(self) -> None:
        """Resolve the repository packages as the update transaction would."""
        # Simulate the transaction update performs: a full upgrade with the
        # inventory. Resolving it alone would fail on pending upgrades of deps.
        result = self.native(
            "pacman",
            "--sync",
            "--sysupgrade",
            "--print",
            "--print-format",
            "%n",
            "--needed",
            *self.held_upgrade(self.config["pacman"]),
            capture=True,
            check=False,
        )
        if result.returncode != 0:
            # pacman prints the unsatisfied dependencies on stdout.
            self.report("Package resolution error", result.stderr + result.stdout)
            raise Failure(
                "Arch package inventory did not resolve; check for package conflicts"
            )

    def resolve_lizardbyte(self) -> None:
        """Find each declared LizardByte package in the repository database."""
        names = self.lizardbyte_names()
        for package in self.config["lizardbyte"]:
            if package not in names:
                raise Failure(f"LizardByte package did not resolve: {package}")

    def lizardbyte_names(self) -> set[str]:
        """The package names in the LizardByte repository database."""
        c = self.config
        server = self.native(
            "pacman-conf",
            "--config",
            c["lizardbyteConf"],
            "--repo",
            "lizardbyte",
            "Server",
            capture=True,
        ).stdout.strip()
        database = self.work / "lizardbyte.db"
        with self.progress.external_output():
            fetched = subprocess.run(
                [
                    c["curl"],
                    "--fail",
                    "--location",
                    "--show-error",
                    "--silent",
                    "--connect-timeout",
                    "10",
                    "--max-time",
                    "60",
                    "--output",
                    str(database),
                    f"{server}/lizardbyte.db",
                ],
                check=False,
            )
            # Each package has a desc file whose %NAME% field holds its name.
            listing = subprocess.run(
                [c["tar"], "-xOf", str(database), "*/desc"],
                capture_output=True,
                text=True,
                check=False,
            )
        if fetched.returncode != 0 or listing.returncode != 0:
            raise Failure("LizardByte repository database could not be read")
        lines = listing.stdout.splitlines()
        return {
            lines[index + 1]
            for index, line in enumerate(lines[:-1])
            if line == "%NAME%"
        }

    @contextlib.contextmanager
    def lock(self) -> Generator[None]:
        """Serialize deployments in the login user's runtime directory.

        The lock file is never removed, so its inode stays the same.
        """
        uid = self.native("id", "-u", capture=True).stdout.strip()
        runtime = self.root / "run/user" / uid
        if not runtime.is_dir() or runtime.is_symlink():
            raise Failure("login runtime directory is unavailable")
        with open(runtime / "nacre-arch.lock", "w") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Failure(
                    "another arch-switch is running", os.EX_TEMPFAIL
                ) from None
            yield

    def validate_host(self) -> None:
        """Raise `Failure` unless this is Arch and the expected login user runs it."""
        if not (self.root / "etc/arch-release").exists():
            raise Failure("arch-switch only supports Arch Linux")
        if self.native("id", "-u", capture=True).stdout.strip() == "0":
            raise Failure("run arch-switch as the login user, not root")
        user = self.native("id", "--user", "--name", capture=True).stdout.strip()
        expected = self.config["expectedUser"]
        if user != expected:
            raise Failure(f"arch-switch must run as {expected}, not {user}")
        groups = self.native("id", "-nG", user, capture=True).stdout.split()
        if "wheel" not in groups:
            raise Failure(
                "deployment user is not in required administrator group: wheel"
            )
        # The adapters check their own commands; these are the orchestration's.
        commands = ["id", "sudo", "pacman", "pacman-conf", "systemctl"]
        if self.config["aur"]:
            commands += ["git", "makepkg"]
        for command in commands:
            if not os.access(self.bin / command, os.X_OK):
                raise Failure(f"required command is missing: {self.bin / command}")

    def user_service_enabled(self, service: str) -> bool:
        """Whether user unit `service` is enabled."""
        return (
            self.native(
                "systemctl", "--user", "is-enabled", "--quiet", service, check=False
            ).returncode
            == 0
        )

    def plan_packages(self) -> None:
        """Plan lines for missing and unlocked packages."""
        missing = self.missing_packages()
        for package in missing:
            self.plan_line(
                "+",
                f"package {package} (missing; installed by nacre upgrade system)",
            )
        for name in self.unlocked():
            self.plan_line(
                "!",
                f"AUR package {name} has no aur.lock entry; run nacre upgrade aur",
            )
        for base in self.split_bases():
            self.plan_line(
                "!",
                f"aur.lock gives AUR base {base} more than one commit; nacre upgrade system stops",
            )
        if missing:
            noun = "package" if len(missing) == 1 else "packages"
            self.plan_line(
                "!",
                f"nacre switch stops until nacre upgrade system installs {len(missing)} missing {noun}",
            )

    def plan(self) -> None:
        """Print what a deployment would change; change nothing."""
        with self.progress.task("Plan Arch changes", total=1) as task:
            self.plan_packages()
            if (self.bin / "checkupdates").exists():
                result = self.native("checkupdates", capture=True, check=False)
                upgrades = (
                    len(result.stdout.splitlines()) if result.returncode == 0 else 0
                )
                if upgrades:
                    self.plan_line(
                        "~",
                        f"{upgrades} repository package upgrades available (installed by nacre upgrade system)",
                    )
            if self.kernel_replaced():
                self.plan_line(
                    "!",
                    f"kernel modules do not match running kernel {self.kernel}; reboot first",
                )
            self.require("core", "plan")
            self.require("system", "plan")
            ready = self.groups_preflight()
            for group in self.active_groups(ready):
                self.require(group["name"], "plan")
            for name in self.extensions_preflight(ready):
                self.require(name, "plan")
            for service in self.config["userServices"]:
                if not self.user_service_enabled(service):
                    self.plan_line("~", f"enable user service {service}")
            task.update(1)

    def forget(self, record: str) -> None:
        """Drop one receipt record; the native state stays.

        Core owns its CORE_KINDS records, a group the records with its name in
        front, and the system adapter the others.
        """
        kind = record.partition(":")[0]
        groups = {group["name"] for group in self.config["groups"]}
        name = "core" if kind in CORE_KINDS else kind if kind in groups else "system"
        packaged = Path(self.config["adapters"][name]["manifest"])
        manifest = json.loads(packaged.read_text())
        manifest["forget"] = record
        request = self.work / f"{name}-forget.json"
        request.write_text(json.dumps(manifest))
        self.native("sudo", "-v")
        status = self.adapter(name, "forget", str(request))
        if status != 0:
            raise Failure("", status)

    def uninstall(self) -> None:
        """Withdraw the managed Arch state: optional services, drop-ins, then core."""
        with self.progress.task("Uninstall managed Arch state", total=1) as task:
            self.native("sudo", "-v")
            # Every record is checked before any change, so drift stops uninstall first.
            self.require("core", "purgecheck")
            self.require("system", "purgecheck")
            for group in self.config["groups"]:
                self.require(group["name"], "purgecheck")
            # Uninstall is explicit: readiness cannot skip an opted-in hook.
            for extension in self.config["extensions"]:
                if extension["purge"]:
                    self.require(extension["name"], "purge")
            # Removed extensions run their recorded purge phase, before built-ins.
            self.require("core", "extensions")
            # Groups first, then system drop-ins; core removes pending state.
            for group in self.config["groups"]:
                self.require(group["name"], "purge")
            self.require("system", "purge")
            self.require("core", "purge")
            task.update(1)

    def deploy(self, update: bool) -> None:
        """Converge the host in stages; with --update, upgrade packages too.

        Read-only checks precede every change: host and package validation,
        then the preflight of every adapter. Only then do packages, core
        files, optional modules and runtime state converge, in that order.
        """
        total = 6 if update else 5
        steps = iter(range(1, total + 1))

        def step(label: str) -> contextlib.AbstractContextManager[object]:
            return self.progress.task(f"[{next(steps)}/{total}] {label}")

        # The refresh holds the timestamp of the first prompt for every stage.
        try:
            with step("Validate Arch host, packages, and kernel"):
                self.validate_packages(update)
            # Read-only ownership preflight precedes package and configuration writes.
            with step("Preflight core and optional modules"):
                self.require("core", "preflight")
                self.require("system", "preflight")
                ready = self.groups_preflight()
                extensions = self.extensions_preflight(ready)
            self.validate_sudo()
            # Before packages and core: a withdrawal can need a package that
            # goes away, and core can take over a unit that a group releases.
            for group in self.active_groups(ready):
                self.require(group["name"], "withdraw")
            if update:
                with step("Resolve and update native packages"):
                    self.update_packages()
            else:
                self.require("core", "repositories")
            with step("Converge core files and services"):
                self.require("system", "converge")
                self.require("core", "converge")
            with step("Converge optional modules"):
                self.converge_optional(ready, extensions)
            with step("Finish runtime convergence"):
                self.require("core", "finish")
                self.converge_user_services()
        finally:
            self.refresh.stop()

    def unlocked(self) -> list[str]:
        """Declared AUR packages without an aur.lock entry."""
        return [
            name for name in self.config["aur"] if name not in self.config["aurLock"]
        ]

    def split_bases(self) -> list[str]:
        """AUR bases that the lock gives more than one commit."""
        commits: dict[str, set[str]] = {}
        for entry in self.config["aurLock"].values():
            commits.setdefault(entry["base"], set()).add(entry["commit"])
        return sorted(base for base, found in commits.items() if len(found) > 1)

    def validate_lock(self, update: bool) -> None:
        """Stop an update when the lock lacks entries or gives one base two commits."""
        if not update:
            return
        split = self.split_bases()
        if split:
            raise Failure(
                f"aur.lock gives AUR base {split[0]} more than one commit; "
                "give its packages one commit in aur.lock"
            )
        unlocked = self.unlocked()
        if unlocked:
            raise Failure(
                "declared AUR packages have no aur.lock entry; run nacre upgrade aur, "
                "and declare arch.aurLock = ./aur.lock with the file in Git:\n"
                + "\n".join(f"  {name}" for name in unlocked)
            )

    def validate_packages(self, update: bool) -> None:
        """Stop with exit 3 when declared packages are missing, unless updating."""
        self.validate_lock(update)
        missing = self.missing_packages()
        if missing and not update:
            raise Failure(
                "declared Arch packages are missing; run nacre upgrade system to install them safely:\n"
                + "\n".join(f"  {package}" for package in missing),
                MISSING_PACKAGES,
            )
        self.check_kernel()

    def update_packages(self) -> None:
        """Refresh, resolve and upgrade the repository and AUR packages."""
        c = self.config
        # Declared repositories first, then one refresh, so resolution and the
        # upgrade both see the databases the transaction uses.
        self.require_multilib()
        self.require("core", "repositories")
        # A locked date can move: refresh fully, and allow downgrades to it.
        locked = self.config["snapshot"] is not None
        refresh = ["--refresh", "--refresh"] if locked else ["--refresh"]
        upgrade = ["--sysupgrade", "--sysupgrade"] if locked else ["--sysupgrade"]
        self.root_command("pacman", "--sync", *refresh)
        self.resolve_inventory()
        # Record each declared package before the transaction installs it.
        self.require("core", "packages")
        # Mark the AUR builds, then fetch their commits before any upgrade:
        # a commit that no server has stops the update with nothing changed.
        self.require("core", "aurqueue")
        queue = self.aur_queue()
        sources = {
            base: self.fetch_commit(base, commit) for base, commit in queue.items()
        }
        for base, commit in queue.items():
            self.check_srcinfo(base, commit, sources[base])
        repository = [*c["pacman"], *(f"lizardbyte/{name}" for name in c["lizardbyte"])]
        transaction = [
            "--sync",
            *upgrade,
            "--needed",
            "--noconfirm",
            *self.held_upgrade(repository),
        ]
        if locked:
            self.download(transaction)
        nix = self.nix_version()
        self.root_command("pacman", *transaction)
        # The old daemon cannot load the replaced libraries. Restart it before
        # any stop, because nacre evaluates the checkout after a failure too.
        if self.nix_version() != nix:
            self.root_command("systemctl", "try-restart", "nix-daemon.service")
        self.check_kernel()
        # A host build links against the upgraded libraries: build after it.
        if queue:
            self.build_aur(queue, sources)
        self.require("core", "patchedwithdraw")
        for patched in self.unbuilt_patched():
            self.build_patched(patched)
        self.require("core", "withdrawpackages")

    def queued(self, name: str) -> bool:
        """Whether core marked the AUR package `name` for a build."""
        return aur_marker(self.root, name).exists()

    def aur_queue(self) -> dict[str, str]:
        """The base and locked commit of each AUR build that core marked."""
        lock = self.config["aurLock"]
        return {
            lock[name]["base"]: lock[name]["commit"]
            for name in sorted(lock)
            if self.queued(name)
        }

    def git(self, clone: Path, *args: str) -> subprocess.CompletedProcess[str]:
        return self.native("git", "-C", str(clone), *args, capture=True, check=False)

    def fetch_commit(self, base: str, commit: str) -> str:
        """Fetch the locked commit of `base` by id; return its `.SRCINFO` text.

        Stop when no server has the commit, or when its version is not the
        locked one.
        """
        clone = aur_clones() / base
        clone.mkdir(parents=True, exist_ok=True)
        if self.git(clone, "cat-file", "-e", f"{commit}^{{commit}}").returncode != 0:
            if self.git(clone, "init", "--quiet", "--bare").returncode != 0:
                raise Failure(f"cannot create the AUR clone of {base} in {clone}")
            errors: list[str] = []
            for url in AUR_SOURCES:
                fetched = self.git(
                    clone,
                    "fetch",
                    "--quiet",
                    "--no-tags",
                    url.format(base=base),
                    commit,
                )
                if fetched.returncode == 0:
                    break
                errors.append(fetched.stderr.strip())
            else:
                self.report(f"AUR fetch error for {base}", "\n".join(errors))
                raise Failure(f"no AUR server has commit {commit} of {base}")
        shown = self.git(clone, "show", f"{commit}:.SRCINFO")
        if shown.returncode != 0:
            raise Failure(f"commit {commit} of {base} has no .SRCINFO")
        try:
            version = srcinfo_version(shown.stdout)
        except (KeyError, IndexError):
            raise Failure(
                f"the .SRCINFO of {base} at {commit} names no version"
            ) from None
        locked = {
            entry["version"]
            for entry in self.config["aurLock"].values()
            if entry["base"] == base
        }
        if version not in locked:
            raise Failure(
                f"commit {commit} of {base} builds {version}, not the locked "
                + ", ".join(sorted(locked))
            )
        return shown.stdout

    def check_srcinfo(self, base: str, commit: str, srcinfo: str) -> None:
        """Stop when the PKGBUILD of the commit does not generate its `.SRCINFO`,
        or when a verifiable source has no file name in the source cache.

        The flags of the review, the locked version and the dependency
        download read `.SRCINFO`; the build reads the PKGBUILD.
        """
        for named in srcinfo_sources(srcinfo):
            if not file_name(named.name):
                raise Failure(
                    f"the AUR package {base} at {commit[:12]} names the source "
                    f'"{named.name}", which is not one file name in its source '
                    "directory; nacre upgrade system stops"
                )
        cache = aur_cache()
        cache.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix=f"build-{base}-", dir=cache))
        try:
            source = self.export(base, commit, work)
            with self.progress.external_output():
                generated = subprocess.run(
                    [
                        str(self.bin / "makepkg"),
                        "--config",
                        str(self.makepkg_config()),
                        "--printsrcinfo",
                    ],
                    cwd=source,
                    env=makepkg_environment(work),
                    capture_output=True,
                    text=True,
                    check=False,
                )
        finally:
            remove_tree(work)
        if generated.returncode != 0:
            # Keep both streams: makepkg prints some errors to stdout.
            self.report(
                f"makepkg --printsrcinfo error for {base}",
                "\n".join(
                    text.rstrip("\n")
                    for text in (generated.stdout, generated.stderr)
                    if text.strip()
                ),
            )
            raise Failure(
                f"makepkg --printsrcinfo failed for the AUR package {base} at "
                f"{commit[:12]}; nacre upgrade system stops"
            )
        fields = srcinfo_differences(srcinfo, generated.stdout)
        if fields:
            raise Failure(
                f"the PKGBUILD of the AUR package {base} at {commit[:12]} does not "
                f"generate its .SRCINFO: {', '.join(fields)}; nacre upgrade system stops"
            )

    def build_aur(self, queue: dict[str, str], sources: dict[str, str]) -> None:
        """Build each queued base, then install the declared packages in one transaction.

        A failed build installs no AUR package; the build directories go either way.
        """
        lock = self.config["aurLock"]
        cache = aur_cache()
        cache.mkdir(parents=True, exist_ok=True)
        # A run that was killed leaves its build directories behind.
        for leftover in cache.glob("build-*"):
            remove_tree(leftover)
        works: list[Path] = []
        try:
            files: list[str] = []
            for base, commit in queue.items():
                names = sorted(n for n, e in lock.items() if e["base"] == base)
                work = Path(tempfile.mkdtemp(prefix=f"build-{base}-", dir=cache))
                works.append(work)
                self.build_base(base, commit, names, sources[base], work)
                # A held, installed sibling that core did not queue stays.
                for name in (n for n in names if self.queued(n)):
                    # A PKGBUILD may set its own PKGEXT, so any package suffix counts.
                    built = sorted(
                        (work / "out").glob(
                            f"{name}-{lock[name]['version']}-*.pkg.tar*"
                        )
                    )
                    if not built:
                        raise Failure(f"the AUR build of {base} made no {name} package")
                    files.append(str(built[0]))
            self.validate_sudo()
            self.root_command("pacman", "--upgrade", "--noconfirm", *files)
            self.require("core", "aurrecord")
        finally:
            for work in works:
                remove_tree(work)

    def build_base(
        self, base: str, commit: str, names: list[str], srcinfo: str, work: Path
    ) -> None:
        """Export the locked commit of `base` and build it with makepkg."""
        source = self.export(base, commit, work)
        # With a locked date, the archive serves the dependencies that
        # makepkg installs; download them first, as for the transaction.
        if self.config["snapshot"] is not None:
            needed = srcinfo_dependencies(srcinfo, names)
            if needed:
                result = self.native(
                    "pacman", "-T", "--", *needed, capture=True, check=False
                )
                missing = result.stdout.split() if result.returncode == 127 else []
                if missing:
                    self.download(["--sync", "--needed", "--noconfirm", "--", *missing])
        sources = self.source_cache(base, commit, srcinfo)
        self.validate_sudo()
        # The configuration applies it unless the system files set SRCDEST.
        environment = makepkg_environment(work) | {"NACRE_SRCDEST": str(sources)}
        with self.progress.external_output():
            built = subprocess.run(
                [
                    str(self.bin / "makepkg"),
                    "--config",
                    str(self.makepkg_config()),
                    "--syncdeps",
                    "--rmdeps",
                    "--noconfirm",
                ],
                cwd=source,
                env=environment,
                check=False,
            )
        if built.returncode != 0:
            raise Failure(f"the AUR package {base} did not build")

    def source_cache(self, base: str, commit: str, srcinfo: str) -> Path:
        """The source cache of `commit` of `base`, without the other commits of
        `base` and without partial downloads of an earlier run.

        A verifiable source of the `.SRCINFO` text `srcinfo` stays only when
        its content matches its checksum. A matching file in the directory of
        another commit moves in before that directory goes.
        """
        sources = aur_sources() / base / commit
        expected: dict[str, list[Source]] = {}
        for named in srcinfo_sources(srcinfo):
            if file_name(named.name):
                expected.setdefault(named.name, []).append(named)
        try:
            sources.mkdir(parents=True, exist_ok=True)
            for partial in sources.glob("*.part"):
                partial.unlink()
            for name, checks in expected.items():
                path = sources / name
                if regular_file(path) and not verified(path, checks):
                    path.unlink()
            for entry in sources.parent.iterdir():
                if entry.name == commit:
                    continue
                if entry.is_dir() and not entry.is_symlink():
                    move_verified(entry, sources, expected)
                    remove_tree(entry)
                else:
                    entry.unlink()
        except OSError as error:
            raise Failure(
                f"cannot prepare the source directory {sources} of the AUR "
                f"package {base}: {error.strerror}; nacre upgrade system stops"
            ) from None
        return sources

    def export(self, base: str, commit: str, work: Path) -> Path:
        """Unpack `commit` of `base` into `work/source`; return that directory."""
        clone = aur_clones() / base
        archive = work / "source.tar"
        if self.git(clone, "archive", f"--output={archive}", commit).returncode != 0:
            raise Failure(f"cannot export commit {commit} of {base}")
        source = work / "source"
        try:
            with tarfile.open(archive) as tar:
                tar.extractall(source, filter="data")
        except (tarfile.TarError, OSError) as error:
            raise Failure(f"cannot unpack commit {commit} of {base}: {error}") from None
        archive.unlink()
        return source

    def download(self, transaction: list[str]) -> None:
        """Download the transaction's packages into the cache, the archive alone on a retry.

        A mirror can serve a package without its signature, and pacman fetches
        the signature only from the package's server. The retry drops the
        mirrors, so the archive date serves what is missing. The archive can
        stall every connection at once, so a failed archive run repeats, up to
        `ARCHIVE_DOWNLOADS` runs; pacman keeps the files that completed. A run
        that a signal ended stops the download. Only this download repeats:
        the transaction itself never does.
        """
        status = self.download_run(transaction)
        if status == 0:
            return
        self.say("A mirror failed; downloading the rest from the archive date")
        for run in range(1, ARCHIVE_DOWNLOADS + 1):
            if run > 1:
                self.say(
                    "The archive download failed; downloading the rest again "
                    f"({run} of {ARCHIVE_DOWNLOADS})"
                )
            status = self.download_run(
                transaction, "--config", str(self.archive_config())
            )
            if status == 0:
                return
        raise Failure("", status)

    def download_run(self, transaction: list[str], *options: str) -> int:
        """Run one `pacman --downloadonly` of `transaction` with `options`;
        return its status.

        Raise `Failure` with the shell's signal status when a signal ended it.
        """
        status = self.native(
            "sudo",
            str(self.bin / "pacman"),
            *options,
            "--downloadonly",
            *transaction,
            check=False,
        ).returncode
        if status < 0:
            raise Failure("", 128 - status)
        return status

    def archive_config(self) -> Path:
        """The pacman configuration without the mirrors, so the archive serves each file.

        It keeps the databases, cache and signature levels of the system configuration.
        """
        archive = self.work / "archive-pacman.conf"
        if not archive.exists():
            config = self.native("pacman-conf", capture=True).stdout
            archive.write_text(
                "".join(
                    line
                    for line in config.splitlines(keepends=True)
                    if not line.startswith("CacheServer")
                )
            )
        return archive

    def makepkg_config(self) -> Path:
        """The system makepkg configuration with the debug option off, the
        curl download agents wrapped by this generation's makepkg_download.py,
        and the source cache of `NACRE_SRCDEST` where the system files set no
        SRCDEST. The deployed drop-in names the program of the last deployed
        generation, so the build skips it.

        A debug package is no declaration, so its withdrawal would never
        remove it, and its build costs time on every update.
        """
        config = self.work / "makepkg.conf"
        if not config.exists():
            etc = self.root / "etc"
            dropin = shlex.quote(self.config["makepkgDropin"])
            config.write_text(
                f"source {shlex.quote(str(etc / 'makepkg.conf'))}\n"
                f"for file in {shlex.quote(str(etc / 'makepkg.conf.d'))}/*.conf; do\n"
                f'  [[ ${{file##*/}} != {dropin} && -r $file ]] && source "$file"\n'
                "done\n"
                "OPTIONS+=('!debug')\n"
                f"source {shlex.quote(self.config['makepkgAgents'])}\n"
                "[[ -v SRCDEST || ! -v NACRE_SRCDEST ]]"
                " || SRCDEST=$NACRE_SRCDEST\n"
            )
        return config

    def build_patched(self, patched: Patched) -> None:
        """Build a patched package as the login user, then install it over the repository one.

        A failed build installs nothing. A build that does not start gives the
        repository package back and stops the deployment.
        """
        name = patched["name"]
        cache = cache_home()
        # A run that was killed leaves its build directory behind.
        for leftover in cache.glob(f"{name}-*"):
            remove_tree(leftover)
        cache.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix=f"{name}-", dir=cache))
        try:
            for entry in Path(patched["pkgbuild"]).iterdir():
                shutil.copyfile(entry, work / entry.name)
            environment = makepkg_environment(work)
            # Renew without a prompt; a refusal leaves the prompts as they were.
            if renewed(renew_sudo(str(self.bin / "sudo"))):
                self.refresh.start()
            with self.progress.external_output():
                built = subprocess.run(
                    [
                        str(self.bin / "makepkg"),
                        "--config",
                        str(work / "makepkg.conf"),
                        "--check",
                        "--cleanbuild",
                        "--noconfirm",
                    ],
                    cwd=work,
                    env=environment,
                    check=False,
                )
            if built.returncode != 0:
                raise Failure(f"the patched {name} package did not build")
            package = work / "out" / f"{name}-{patched['version']}-{ARCH}{PKGEXT}"
            self.validate_sudo()
            self.require("core", "patchedrecord")
            self.root_command("pacman", "--upgrade", "--noconfirm", str(package))
            if self.native(name, "--version", check=False).returncode != 0:
                self.root_command("pacman", "--sync", "--noconfirm", name)
                self.require("core", "patcheddrop")
                raise Failure(
                    f"the patched {name} package does not start; the repository package is back"
                )
            self.native(
                "systemctl", "--user", "try-restart", f"{name}.service", check=False
            )
        finally:
            remove_tree(work)

    def converge_optional(self, ready: dict[str, bool], extensions: list[str]) -> None:
        """Converge the optional modules whose preflight found them ready."""
        for group in self.config["groups"]:
            if ready[group["name"]]:
                self.optional_converge(group["name"], f"{group['label']} preparation")

        labels = {e["name"]: e["label"] for e in self.config["extensions"]}
        for name in extensions:
            self.optional_converge(name, labels[name])
            # An extension reports no counts, but each one names its stage.
            self.say(f"{labels[name]} converged.")

    def converge_user_services(self) -> None:
        """Enable the declared user units in the login user's manager."""
        # User units belong to the login user's manager: stay unprivileged.
        actions = 0
        for service in self.config["userServices"]:
            if not self.user_service_enabled(service):
                self.native("systemctl", "--user", "enable", service)
                actions += 1
        self.say(
            f"User services converged: 0 files updated, {actions} runtime actions."
        )


def srcinfo_sections(
    text: str,
) -> tuple[dict[str, list[str]], dict[str, dict[str, list[str]]]]:
    """The base fields of a `.SRCINFO`, and the fields of each pkgname.

    An empty value, such as `depends = ` in a pkgname section, is an
    override of its own and stays as an empty string.
    """
    base: dict[str, list[str]] = {}
    packages: dict[str, dict[str, list[str]]] = {}
    section = base
    for line in text.splitlines():
        key, separator, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if not separator or not key or key.startswith("#"):
            continue
        if key == "pkgname":
            section = packages.setdefault(value, {})
            continue
        section.setdefault(key, []).append(value)
    return base, packages


def srcinfo_sources(text: str) -> list[Source]:
    """The verifiable sources of a `.SRCINFO`, in `source`, then `source_<arch>`.

    A source is verifiable when its URL has `://` without a VCS protocol, the
    part before the first `+` as makepkg's get_protocol reads it, and
    an array of CHECKSUMS holds an entry other than SKIP at its index. A
    checksum array shorter than its source array makes no source verifiable:
    makepkg refuses that build. The name follows makepkg's get_filename.
    """
    base, _ = srcinfo_sections(text)
    found: list[Source] = []
    for suffix in ("", f"_{ARCH}"):
        entries = base.get(f"source{suffix}", [])
        arrays = {
            algorithm: base.get(f"{algorithm}sums{suffix}", [])
            for algorithm in (*CHECKSUMS, "ck")
        }
        if any(array and len(array) < len(entries) for array in arrays.values()):
            return []
        for index, entry in enumerate(entries):
            name, separator, url = entry.partition("::")
            if not separator:
                name, url = entry.rpartition("/")[2], entry
            protocol, separator, _ = url.partition("://")
            if not separator or protocol.partition("+")[0] in VCS_PROTOCOLS:
                continue
            for algorithm, hasher in CHECKSUMS.items():
                array = arrays[algorithm]
                if array and array[index] != "SKIP":
                    found.append(Source(name, hasher, array[index].lower()))
                    break
    return found


def file_name(name: str) -> bool:
    """Whether `name` is one path component, so it stays in its directory."""
    return name not in ("", ".", "..") and "/" not in name


def regular_file(path: Path) -> bool:
    """Whether `path` is a regular file; a symbolic link is not."""
    try:
        return stat.S_ISREG(path.lstat().st_mode)
    except FileNotFoundError:
        return False


def move_verified(
    directory: Path, target: Path, expected: dict[str, list[Source]]
) -> None:
    """Move each file of `expected` from `directory` into `target` when it
    matches its checksums and `target` has no entry of its name."""
    for name, checks in expected.items():
        cached = directory / name
        if (
            regular_file(cached)
            and not os.path.lexists(target / name)
            and verified(cached, checks)
        ):
            cached.rename(target / name)


def verified(path: Path, sources: list[Source]) -> bool:
    """Whether the content of `path` matches the checksum of each source."""
    for source in sources:
        with path.open("rb") as file:
            digest = hashlib.file_digest(file, source.hasher).hexdigest()
        if digest != source.checksum:
            return False
    return True


def srcinfo_differences(committed: str, generated: str) -> list[str]:
    """The fields of `SRCINFO_FIELDS` that differ between two `.SRCINFO` texts.

    Each section compares on its own, each field as an ordered list. Other
    fields, such as `pkgdesc`, and the order of the keys may differ: another
    makepkg version prints them in another way.
    """
    one, two = srcinfo_sections(committed), srcinfo_sections(generated)
    found: list[str] = []
    if list(one[1]) != list(two[1]):
        found.append("pkgname")
    names = dict.fromkeys([*one[1], *two[1]])
    pairs = [(one[0], two[0])] + [(one[1].get(n, {}), two[1].get(n, {})) for n in names]
    for first, second in pairs:
        for key in dict.fromkeys([*first, *second]):
            if (
                SRCINFO_FIELDS.fullmatch(key)
                and first.get(key) != second.get(key)
                and key not in found
            ):
                found.append(key)
    return found


def aur_marker(root: Path, name: str) -> Path:
    """The marker that core writes under `root` to queue the AUR build of `name`."""
    return root / STATE / AUR_MARKER.format(name=name)


def makepkg_environment(work: Path) -> dict[str, str]:
    """The clean environment of a native package build in `work`.

    It overrides any makepkg configuration of the user, and no tool or flag
    of a Nix profile or shell reaches the build.
    """
    return {
        "PATH": NATIVE_PATH,
        "HOME": str(Path.home()),
        "USER": os.environ.get("USER", ""),
        "LANG": "C.UTF-8",
        "TERM": os.environ.get("TERM", "dumb"),
        "BUILDDIR": str(work / "build"),
        "PKGDEST": str(work / "out"),
        "PKGEXT": PKGEXT,
    }


def cache_home() -> Path:
    """Nacre's cache directory under the XDG cache home."""
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / CACHE


def aur_cache() -> Path:
    """Where the AUR clones and builds live, as `nacre upgrade aur` keeps them."""
    return cache_home() / "aur"


def aur_clones() -> Path:
    """The bare clone of each AUR base, shared with `nacre upgrade aur`."""
    return aur_cache() / "clones"


def aur_sources() -> Path:
    """The source cache of each AUR base, by locked commit."""
    return aur_cache() / "sources"


def srcinfo_version(text: str) -> str:
    """The full version that a `.SRCINFO` builds: [epoch:]pkgver-pkgrel."""
    base, _ = srcinfo_sections(text)
    epoch = base.get("epoch", [""])[0]
    return f"{epoch + ':' if epoch else ''}{base['pkgver'][0]}-{base['pkgrel'][0]}"


def srcinfo_dependencies(text: str, names: list[str]) -> list[str]:
    """What makepkg --syncdeps installs to build and run `names`."""
    base, packages = srcinfo_sections(text)
    found: list[str] = []
    for key in ("depends", "makedepends", "checkdepends"):
        for field in (key, f"{key}_{ARCH}"):
            found += base.get(field, [])
            if key == "depends":
                for name in names:
                    found += packages.get(name, {}).get(field, [])
    return [name for name in dict.fromkeys(found) if name]


def remove_tree(path: Path) -> None:
    """Remove a build directory, including read-only copies of store files."""

    def writable(
        function: Callable[[str], object], target: str, _: BaseException
    ) -> None:
        os.chmod(target, 0o700)
        function(target)

    if path.exists():
        shutil.rmtree(path, onexc=writable)


def parse(args: list[str]) -> tuple[str, bool, str | None]:
    """The mode, verbosity and forget record from arch-switch's own arguments.

    Print usage and exit 0 on `--help`; raise `Failure` (exit 2) on any
    unknown or conflicting argument.
    """
    modes = {"--plan", "--update", "--uninstall", "--forget"}
    if "--help" in args:
        print(USAGE)
        raise SystemExit(0)
    record = None
    if "--forget" in args:
        index = args.index("--forget")
        if index + 1 >= len(args) or args[index + 1].startswith("--"):
            raise Failure(USAGE, 2)
        record = args[index + 1]
        args = args[: index + 1] + args[index + 2 :]
    if any(arg not in modes | {"--verbose"} for arg in args):
        raise Failure(USAGE, 2)
    chosen = [arg for arg in args if arg in modes]
    if len(chosen) > 1:
        raise Failure(USAGE, 2)
    mode = chosen[0].removeprefix("--") if chosen else "deploy"
    return mode, "--verbose" in args, record


def check_lock_entries(config: Config) -> None:
    """Stop when a hand-edited aur.lock entry lacks a field or has a wrong type."""
    for name, entry in config["aurLock"].items():
        fields = cast(dict[str, object], entry)
        if not (
            all(
                isinstance(fields.get(key), str)
                for key in ("base", "commit", "version")
            )
            and re.fullmatch(r"[0-9a-f]{40}", str(fields["commit"]))
            and isinstance(fields.get("maintainer"), (str, type(None)))
        ):
            raise Failure(
                f"the aur.lock entry of {name} is malformed; restore it from Git "
                "or remove it and run nacre upgrade aur"
            )


def run_mode(switch: Switch, mode: str, record: str | None) -> None:
    """Run one arch-switch mode; the changing modes hold the deployment lock."""
    if mode in ("plan", "deploy", "update"):
        check_lock_entries(switch.config)
    if mode == "plan":
        switch.plan()
    else:
        with switch.lock():
            if mode == "uninstall":
                switch.uninstall()
            elif mode == "forget" and record is not None:
                switch.forget(record)
            else:
                switch.deploy(update=mode == "update")


def main(argv: list[str]) -> int:
    """Run arch-switch with the packaged `--config FILE` and the operator's
    arguments; return its exit status."""
    if argv[:1] != ["--config"] or len(argv) < 2:
        print("arch-switch must be started through its package", file=sys.stderr)
        return 2
    config: Config = json.loads(Path(argv[1]).read_text())
    try:
        mode, verbose, record = parse(argv[2:])
    except Failure as failure:
        print(str(failure), file=sys.stderr)
        return failure.code
    with Progress("arch", verbose=verbose) as progress:
        switch = Switch(config, verbose, progress)
        try:
            switch.validate_host()
            run_mode(switch, mode, record)
            return 0
        except Failure as failure:
            if str(failure):
                switch.say(str(failure), error=True)
            return failure.code
        except KeyboardInterrupt:
            return 130
        finally:
            for path in switch.work.glob("*"):
                path.unlink()
            switch.work.rmdir()


def entry() -> NoReturn:
    """Console entry point."""
    raise SystemExit(main(sys.argv[1:]))


if __name__ == "__main__":
    entry()
