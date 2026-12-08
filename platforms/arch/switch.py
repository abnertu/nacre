"""arch-switch: converge Arch-native policy, then leave Home Manager to its stage.

Package operations run here because yay must run as the login user; the
privileged adapters own every file, unit and runtime change. package.nix
supplies every path and declared value as one JSON config; tests supply an
isolated filesystem and fake native commands the same way.
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Generator
from pathlib import Path
from typing import NoReturn, TypedDict

from nix_adapter import Progress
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
# An optional adapter exits 20 only while its preparation has never completed.
NOT_READY = 20


class Adapter(TypedDict):
    adapter: str
    manifest: str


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


class Failure(Exception):
    """A deployment stop: the message to print and the exit status."""

    def __init__(self, message: str, code: int = 1):
        super().__init__(message)
        self.code = code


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
        if status == NOT_READY:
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
        if status == NOT_READY:
            raise Failure(f"{description} changed after preflight; deployment stopped")
        if status != 0:
            raise Failure("", status)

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
        """Raise `Failure` (exit 75) if the running kernel has no installed modules."""
        if self.kernel_replaced():
            raise Failure(
                f"kernel modules do not match running kernel {self.kernel}; "
                "reboot, then rerun the deployment",
                75,
            )

    def installed(self) -> set[str]:
        """Names of every installed pacman package."""
        # One query for every installed name, instead of one per package.
        return set(
            self.native("pacman", "--query", "--quiet", capture=True).stdout.split()
        )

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

        Raise `Failure` with pacman's, the repository's or yay's diagnostics
        when a package does not resolve.
        """
        self.require_multilib()
        self.resolve_pacman()
        if self.config["lizardbyte"]:
            self.resolve_lizardbyte()
        if self.config["aur"]:
            self.resolve_aur()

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

    def resolve_aur(self) -> None:
        """Ask yay for each declared AUR package."""
        info = self.native(
            "yay",
            "--sync",
            "--info",
            "--",
            *self.config["aur"],
            capture=True,
            check=False,
        )
        if info.returncode != 0:
            self.report("AUR package resolution error", info.stderr)
            raise Failure("AUR package inventory did not resolve")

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
                raise Failure("another arch-switch is running", 75) from None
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
        for command in ("id", "sudo", "pacman", "pacman-conf", "yay", "systemctl"):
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

    def plan(self) -> None:
        """Print what a deployment would change; change nothing."""
        with self.progress.task("Plan Arch changes", total=1) as task:
            missing = self.missing_packages()
            for package in missing:
                self.plan_line(
                    "+",
                    f"package {package} (missing; installed by nacre upgrade system)",
                )
            if missing:
                noun = "package" if len(missing) == 1 else "packages"
                self.plan_line(
                    "!",
                    f"nacre switch stops until nacre upgrade system installs {len(missing)} missing {noun}",
                )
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
            ai_ready = self.optional_preflight(
                "ai",
                "ai",
                "llama.cpp build/model is not prepared; run 'nacre ai prepare'",
            )
            if ai_ready:
                self.require("ai", "plan")
            for name in self.extensions_preflight({"ai": ai_ready}):
                self.require(name, "plan")
            for service in self.config["userServices"]:
                if not self.user_service_enabled(service):
                    self.plan_line("~", f"enable user service {service}")
            task.update(1)

    def forget(self, record: str) -> None:
        """Drop one receipt record; the native state stays.

        Core owns its CORE_KINDS records, the AI adapter its `ai:` records,
        and the system adapter the others.
        """
        kind = record.partition(":")[0]
        name = "core" if kind in CORE_KINDS else "ai" if kind == "ai" else "system"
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
            # Uninstall is explicit: readiness cannot skip an opted-in hook.
            for extension in self.config["extensions"]:
                if extension["purge"]:
                    self.require(extension["name"], "purge")
            # Removed extensions run their recorded purge phase, before built-ins.
            self.require("core", "extensions")
            # Optional services first, then system drop-ins; core removes pending state.
            self.require("ai", "purge")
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

        with step("Validate Arch host, packages, and kernel"):
            self.validate_packages(update)
        # Read-only ownership preflight precedes package and configuration writes.
        with step("Preflight core and optional modules"):
            self.require("core", "preflight")
            self.require("system", "preflight")
            ai_ready = self.optional_preflight(
                "ai",
                "ai",
                "llama.cpp build/model is not prepared; run 'nacre ai prepare'",
            )
            extensions = self.extensions_preflight({"ai": ai_ready})
        self.native("sudo", "-v")
        if update:
            with step("Resolve and update native packages"):
                self.update_packages()
        else:
            self.require("core", "repositories")
        with step("Converge core files and services"):
            self.require("system", "converge")
            self.require("core", "converge")
        with step("Converge optional modules"):
            self.converge_optional(ai_ready, extensions)
        with step("Finish runtime convergence"):
            self.require("core", "finish")
            self.converge_user_services()

    def validate_packages(self, update: bool) -> None:
        """Stop with exit 3 when declared packages are missing, unless updating."""
        missing = self.missing_packages()
        if missing and not update:
            raise Failure(
                "declared Arch packages are missing; run nacre upgrade system to install them safely:\n"
                + "\n".join(f"  {package}" for package in missing),
                3,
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
        self.root_command("pacman", *transaction)
        self.check_kernel()
        aur = self.held_upgrade(c["aur"])
        # Nothing after "--": no AUR package left to install or upgrade.
        if aur[-1] != "--":
            # yay installs repository dependencies outside the download pass;
            # with a locked date, the archive alone serves them.
            archive = ["--config", str(self.archive_config())] if locked else []
            self.native(
                "yay",
                *archive,
                "--sync",
                "--needed",
                "--noconfirm",
                "--makepkgconf",
                str(self.makepkg_config()),
                *aur,
            )
        self.require("core", "patchedwithdraw")
        for patched in self.unbuilt_patched():
            self.build_patched(patched)
        self.require("core", "withdrawpackages")

    def download(self, transaction: list[str]) -> None:
        """Download the transaction's packages into the cache, the archive alone on a retry.

        A mirror can serve a package without its signature, and pacman fetches
        the signature only from the package's server. The retry drops the
        mirrors, so the archive date serves what is missing. Only this
        download repeats: the transaction itself never does.
        """
        if (
            self.native(
                "sudo",
                str(self.bin / "pacman"),
                "--downloadonly",
                *transaction,
                check=False,
            ).returncode
            == 0
        ):
            return
        self.say("A mirror failed; downloading the rest from the archive date")
        self.root_command(
            "pacman",
            "--config",
            str(self.archive_config()),
            "--downloadonly",
            *transaction,
        )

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
        """The system makepkg configuration with the debug option off.

        A debug package is no declaration, so its withdrawal would never
        remove it. An `any` package also lists a debug archive that its build
        never makes, so yay finds it unbuilt and builds it on every update.
        """
        config = self.work / "makepkg.conf"
        if not config.exists():
            etc = self.root / "etc"
            config.write_text(
                f"source {shlex.quote(str(etc / 'makepkg.conf'))}\n"
                f"for file in {shlex.quote(str(etc / 'makepkg.conf.d'))}/*.conf; do\n"
                '  [[ -r $file ]] && source "$file"\n'
                "done\n"
                "OPTIONS+=('!debug')\n"
            )
        return config

    def build_patched(self, patched: Patched) -> None:
        """Build a patched package as the login user, then install it over the repository one.

        A failed build installs nothing. A build that does not start gives the
        repository package back and stops the deployment.
        """
        name = patched["name"]
        cache = Path.home() / ".cache/nacre"
        # A run that was killed leaves its build directory behind.
        for leftover in cache.glob(f"{name}-*"):
            remove_tree(leftover)
        cache.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix=f"{name}-", dir=cache))
        try:
            for entry in Path(patched["pkgbuild"]).iterdir():
                shutil.copyfile(entry, work / entry.name)
            # The environment overrides any makepkg configuration of the user.
            # A clean environment: no tool or flag of a Nix profile or shell
            # may reach the build of a native package.
            environment = {
                "PATH": "/usr/local/sbin:/usr/local/bin:/usr/bin",
                "HOME": str(Path.home()),
                "USER": os.environ.get("USER", ""),
                "LANG": "C.UTF-8",
                "TERM": os.environ.get("TERM", "dumb"),
                "BUILDDIR": str(work / "build"),
                "PKGDEST": str(work / "out"),
                "PKGEXT": ".pkg.tar.zst",
            }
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
            package = work / "out" / f"{name}-{patched['version']}-x86_64.pkg.tar.zst"
            self.native("sudo", "-v")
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

    def converge_optional(self, ai_ready: bool, extensions: list[str]) -> None:
        """Converge the optional modules whose preflight found them ready."""
        if ai_ready:
            self.optional_converge("ai", "AI preparation")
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


def run_mode(switch: Switch, mode: str, record: str | None) -> None:
    """Run one arch-switch mode; the changing modes hold the deployment lock."""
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
