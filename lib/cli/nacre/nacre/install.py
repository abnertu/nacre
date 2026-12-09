"""install: write configuration.nix for this machine, then plan and upgrade system."""

from __future__ import annotations

import json
import os
import pwd
import re
import shutil
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

from . import hardware, releases
from .aur import ReviewStopped, require_locked, unlocked, upgrade_aur
from .common import Refusal, Usage, on_nixos, query, stage_without_commit
from .deploy import deploy
from .machine import Machine
from .mirrors import live_mirrors
from .rules import NAME, newest_snapshot, valid_date
from .upgrade import pin_newest

# The machine flake template: flake.nix and configuration.nix. Packaging
# substitutes the store path.
TEMPLATES = Path("@templates@")
RUNNER_PUBLIC_FILES = Path("@runner-public-files@")
VALUE_OPTIONS = (
    "--user",
    "--hostname",
    "--role",
    "--timezone",
    "--locale",
    "--snapshot",
    "--runner-config",
    "--repo",
    "--nacre-input",
)
# Packaging substitutes the VERSION file and, for Nacre's own #nacre, the
# source revision; tests override the revision.
VERSION = "@version@"
REVISION = os.environ.get("NACRE_TEST_REVISION") or "@revision@"
# glibc's list of locale names and charsets, below the install root.
SUPPORTED_LOCALES = "usr/share/i18n/SUPPORTED"
FALLBACK_LOCALE = "en_US.UTF-8"
# The syntax that the i18n options accept (modules/system/options.nix).
LOCALE_SYNTAX = re.compile(r"C\.UTF-8|[a-z]{2,3}(_[A-Z]{2})?(\.UTF-8)?(@[a-z0-9]+)?")


def supported_locales(root: Path) -> list[str] | None:
    """The UTF-8 names of glibc's list under `root` that the options accept.

    None when the list is missing.
    """
    path = root / SUPPORTED_LOCALES
    if not path.is_file():
        return None
    return [
        fields[0]
        for line in path.read_text().splitlines()
        if (fields := line.split())[1:] == ["UTF-8"]
        and LOCALE_SYNTAX.fullmatch(fields[0])
    ]


def default_locale(lang: str, supported: list[str] | None) -> tuple[str, str]:
    """The locale for `lang`, and `lang` itself when it gave the fallback.

    Without the list, `lang` stays as it is, with `.utf8` written as `.UTF-8`.
    A list without a name gives the fallback silently; `render` refuses it.
    """
    if not lang:
        return FALLBACK_LOCALE, ""
    if supported is None:
        return lang.replace(".utf8", ".UTF-8"), ""
    if not supported:
        return FALLBACK_LOCALE, ""
    if locale := locale_from_lang(lang, supported):
        return locale, ""
    return FALLBACK_LOCALE, lang


def locale_from_lang(lang: str, supported: list[str]) -> str | None:
    """The supported UTF-8 locale for `lang`, or None.

    A UTF-8 codeset maps to the entry with the same language, territory and
    modifier. A name without a codeset maps only to itself.
    """
    match = re.fullmatch(r"([^.@]+)(?:\.([^@]*))?(@.+)?", lang)
    if match is None:
        return None
    name, codeset, modifier = match[1], match[2], match[3] or ""
    if codeset is None:
        candidates = [lang]
    # glibc compares a codeset without case and dashes.
    elif codeset.lower().replace("-", "") == "utf8":
        candidates = [f"{name}.UTF-8{modifier}", name + modifier]
    else:
        return None
    return next((c for c in candidates if c in supported), None)


class Installer:
    """Write configuration.nix for this machine, then plan and upgrade system."""

    def __init__(self, machine: Machine, args: Sequence[str]):
        self.machine = machine
        self.root = Path(os.environ.get("NACRE_INSTALL_ROOT") or "/")
        hostname_file = self.root / "etc/hostname"
        self.values = {
            # USER is unset under podman exec, cron and su without a login.
            "user": os.environ.get("USER") or pwd.getpwuid(os.getuid()).pw_name,
            "hostname": (
                hostname_file.read_text().strip()
                if hostname_file.is_file()
                else os.uname().nodename
            ),
            "role": "workstation",
            "timezone": query("timedatectl", "show", "--property=Timezone", "--value")
            or "UTC",
            "snapshot": newest_snapshot(),
        }
        self.supported = supported_locales(self.root)
        # A set LANG that gives no supported UTF-8 locale; run reports it
        # unless the operator gives or enters a locale.
        self.values["locale"], self.unsupported_lang = default_locale(
            os.environ.get("LANG", ""), self.supported
        )
        self.yes = self.force = self.checkout_only = False
        self.repo = ""
        self.input_ref = ""
        self.given: set[str] = set()
        self.runner_configs: list[Path] = []
        self.runner_source: Path | None = None
        self.runner_markers: list[Path] = []
        rest = list(args)
        while rest:
            option = rest.pop(0)
            if option in VALUE_OPTIONS:
                if not rest:
                    raise Usage
                self.option(option[2:], rest.pop(0))
            elif option == "--yes":
                self.yes = True
            elif option == "--force":
                self.force = True
                self.given.add("force")
            elif option == "--checkout-only":
                self.checkout_only = True
                self.given.add("checkout-only")
            else:
                raise Usage
        # A cloned machine brings its own configuration.
        if (self.repo and self.given) or (self.input_ref and not self.checkout_only):
            raise Usage

    def option(self, name: str, value: str) -> None:
        """Record one option that takes a value."""
        if name == "repo":
            self.repo = value
            return
        self.given.add(name)
        if name == "runner-config":
            self.runner_configs.append(Path(value).absolute())
        elif name == "nacre-input":
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9:._+/@%?=&-]*", value):
                raise Refusal("invalid Nacre flake input")
            self.input_ref = value
        else:
            self.values[name] = value

    def run(self) -> int:
        """Ask for missing values, write the files, plan, and upgrade on consent."""
        interactive = sys.stdin.isatty()
        if self.repo:
            self.clone()
            # A restored machine keeps its committed lock.
            if not on_nixos():
                require_locked(self.machine)
            return self.apply(interactive)
        # Look the release up first: a failure must stop before any write.
        url = (
            self.input_ref or self.nacre_url()
            if not (self.machine.flake / "flake.nix").exists()
            else ""
        )
        if not self.yes and interactive:
            self.ask()
        if self.unsupported_lang and "locale" not in self.given:
            print(
                f"LANG={self.unsupported_lang} is not a supported UTF-8 locale; "
                f"the locale is {FALLBACK_LOCALE}",
                file=sys.stderr,
            )
        content = self.render()
        runner = self.capture_runner_files()
        self.write_configuration(content.replace("  # @runner@", runner), url)
        if self.checkout_only:
            return 0
        if not on_nixos():
            self.lock_aur(interactive)
        return self.apply(interactive)

    def lock_aur(self, interactive: bool) -> None:
        """Lock each AUR package without an entry at head, after a review or
        with --yes; no entry moves. Refuse while a package stays unlocked."""
        way_on = "; run nacre upgrade aur, then nacre upgrade system"
        try:
            upgrade_aur(self.machine, add_only=True, yes=self.yes)
        except ReviewStopped:
            names = " ".join(unlocked(self.machine))
            if names:
                print(f"nacre: {names} stay unlocked{way_on}", file=sys.stderr)
            raise
        names = " ".join(unlocked(self.machine))
        if names and not (self.yes or interactive):
            raise Refusal(
                f"declared AUR packages have no aur.lock entry: {names}; "
                "review them on a terminal, or lock them at the AUR head with "
                "nacre install --yes"
            )
        if names:
            raise Refusal(
                f"declared AUR packages have no aur.lock entry: {names}{way_on}"
            )

    def apply(self, interactive: bool) -> int:
        """Plan, then upgrade system on consent: a new host lacks the packages."""
        status = deploy(self.machine, "plan")
        if status != 0:
            return status
        if not self.yes and not self.confirmed(interactive):
            print("Not applied. Run nacre upgrade system when ready.", file=sys.stderr)
            return 0
        return deploy(self.machine, "update")

    def ask(self) -> None:
        """Let the operator replace each detected value."""
        for key in ("user", "hostname", "role", "timezone", "locale"):
            answer = input(f"{key} [{self.values[key]}]: ").strip()
            if answer:
                self.values[key] = answer
                if key == "locale":
                    # An entered locale is the operator's choice, not a fallback.
                    self.unsupported_lang = ""

    @staticmethod
    def confirmed(interactive: bool) -> bool:
        """Whether the operator agrees to apply the plan; never without a terminal."""
        if not interactive:
            return False
        answer = input("Apply this plan with nacre upgrade system? [y/N] ")
        return answer.lower().startswith("y")

    def clone(self) -> None:
        """Clone the machine repository and pin the newest Nacre, or write nothing."""
        flake = self.machine.flake
        if flake.exists() and (not flake.is_dir() or any(flake.iterdir())):
            raise Refusal(
                f"{flake} is not empty; --repo clones only into a new checkout"
            )
        flake.parent.mkdir(parents=True, exist_ok=True)
        staging = flake.with_name(f".{flake.name}.nacre-clone")
        shutil.rmtree(staging, ignore_errors=True)
        try:
            result = subprocess.run(
                ["git", "clone", "--quiet", self.repo, str(staging)], check=False
            )
            if result.returncode != 0:
                raise Refusal(f"git clone {self.repo} failed")
            if not (staging / "flake.nix").is_file():
                raise Refusal(f"{self.repo} has no flake.nix at its root")
            pin_newest(Machine(staging, self.machine.verbose, self.machine.overrides))
        except BaseException:
            shutil.rmtree(staging, ignore_errors=True)
            raise
        if flake.exists():
            flake.rmdir()
        staging.rename(flake)

    @staticmethod
    def nacre_url() -> str:
        """The nacre input of a new machine flake.

        A release build follows its tag. Any other revision follows the
        branch, because its template may use options newer than the tag.
        """
        tag = f"v{VERSION}"
        if (
            REVISION
            and not REVISION.startswith("@")
            and releases.tags().get(tag) == REVISION
        ):
            return f"{releases.URL}/{tag}"
        print(
            f"This nacre is not the {tag} release; the machine flake follows "
            f"{releases.URL} (main).",
            file=sys.stderr,
        )
        return releases.URL

    def write_configuration(self, content: str, url: str = "") -> None:
        """Write configuration.nix, and create the machine flake if it is new.

        Raise `Refusal` instead of overwriting uncommitted changes, unless
        `--force` was given.
        """
        flake = self.machine.flake
        target = flake / "configuration.nix"
        created = not (flake / "flake.nix").exists()
        if not created and target.exists() and not self.force and self.uncommitted():
            raise Refusal(
                "configuration.nix has uncommitted changes; commit them or pass --force"
            )
        self.check_runner_destination()
        if created:
            # A new machine flake that follows Nacre; Git tracks it so Nix sees it.
            flake.mkdir(parents=True, exist_ok=True)
            template = (TEMPLATES / "flake.nix").read_text()
            (flake / "flake.nix").write_text(template.replace("@url@", url))
        runner_files = self.copy_runner_files()
        target.write_text(content + "\n")
        if created:
            for args in (
                ["init", "--quiet"],
                ["add", "flake.nix", "configuration.nix"],
            ):
                subprocess.run(["git", "-C", str(flake), *args], check=True)
        else:
            stage_without_commit(flake, "configuration.nix")
        if runner_files:
            subprocess.run(
                [
                    "git",
                    "--literal-pathspecs",
                    "-C",
                    str(flake),
                    "add",
                    "--",
                    "configuration.nix",
                    *runner_files,
                ],
                check=True,
            )
        print(f"Wrote {target}:\n\n{content}\n", file=sys.stderr)

    def copy_runner_files(self) -> list[str]:
        """Copy absent public files and retain lookup directories in Git."""
        if self.runner_source is None:
            return []
        destination = self.machine.flake / "runners"
        destination.mkdir(exist_ok=True)
        files: list[Path] = []
        for source in sorted(self.runner_source.rglob("*")):
            relative = source.relative_to(self.runner_source)
            target = destination / relative
            if source.is_dir():
                target.mkdir(exist_ok=True)
            else:
                if not target.exists():
                    shutil.copyfile(source, target)
                files.append(relative)
        for marker in self.runner_markers:
            target = destination / marker
            if not target.exists():
                target.touch()
        return [str(Path("runners") / file) for file in files + self.runner_markers]

    def capture_runner_files(self) -> str:
        """Capture the same public closure used by the configured controller."""
        if not self.runner_configs:
            return ""
        root = self.runner_configs[0].parent
        try:
            selected = [str(file.relative_to(root)) for file in self.runner_configs]
        except ValueError as error:
            raise Refusal(
                "Runner instance files must stay under the first file's directory"
            ) from error
        result = subprocess.run(
            [
                "nix",
                *self.machine.log_format,
                "eval",
                *self.machine.nix_args,
                "--impure",
                "--json",
                "--file",
                str(RUNNER_PUBLIC_FILES),
                "capture",
                "--argstr",
                "root",
                str(root),
                "--argstr",
                "configFilesJSON",
                json.dumps(selected),
            ],
            stdout=subprocess.PIPE,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            raise Refusal(
                "invalid Runner public configuration; no machine files were written"
            )
        captured = json.loads(result.stdout)
        self.runner_source = Path(captured["source"])
        self.runner_markers = [
            directory.relative_to(self.runner_source) / ".nix-config-directory"
            for directory in self.runner_source.rglob("*")
            if directory.is_dir() and not any(directory.iterdir())
        ]
        return str(captured["declaration"])

    def check_runner_destination(self) -> None:
        """Refuse foreign destination files before changing the checkout."""
        if self.runner_source is None:
            return
        destination = self.machine.flake / "runners"
        pairs = [(self.runner_source, destination)] + [
            (source, destination / source.relative_to(self.runner_source))
            for source in self.runner_source.rglob("*")
        ]
        for source, target in pairs:
            if target.is_symlink():
                raise Refusal(f"Runner destination must not be a symlink: {target}")
            if not target.exists():
                continue
            if source.is_dir():
                matches = target.is_dir()
            else:
                matches = (
                    target.is_file() and source.read_bytes() == target.read_bytes()
                )
            if not matches:
                raise Refusal(
                    f"Runner destination conflicts with public configuration: {target}"
                )
        for marker in self.runner_markers:
            target = destination / marker
            if target.is_symlink() or (
                target.exists() and (not target.is_file() or target.stat().st_size != 0)
            ):
                raise Refusal(
                    f"Runner destination directory marker conflicts: {target}"
                )

    def uncommitted(self) -> bool:
        """Whether Git holds no version of configuration.nix, or the file
        differs from it. The version is the one in HEAD; in a checkout
        without a commit it is the one in the index."""
        base = ["HEAD"] if self.committed() else []
        version = f"{base[0] if base else ''}:./configuration.nix"
        return (
            self.git("cat-file", "-e", version) != 0
            or self.git("diff", "--quiet", *base, "--", "configuration.nix") != 0
        )

    def committed(self) -> bool:
        """Whether the machine checkout has a commit."""
        return self.git("rev-parse", "--verify", "--quiet", "HEAD") == 0

    def git(self, *args: str) -> int:
        """The exit status of a quiet Git command in the machine flake."""
        return subprocess.run(
            ["git", "-C", str(self.machine.flake), *args],
            capture_output=True,
            check=False,
        ).returncode

    def render(self) -> str:
        """configuration.nix from the template; raise `Refusal` on a bad value."""
        v = self.values
        checks = (
            (NAME.fullmatch(v["user"]), f"invalid user name: {v['user']}"),
            (NAME.fullmatch(v["hostname"]), f"invalid hostname: {v['hostname']}"),
            (
                v["role"] in ("minimal", "workstation", "runner"),
                f"unknown role: {v['role']}",
            ),
            (
                v["role"] != "runner" or bool(self.runner_configs),
                "runner role requires --runner-config FILE",
            ),
            (
                not self.runner_configs or v["role"] == "runner",
                "--runner-config requires --role runner",
            ),
            (re.fullmatch(r"[A-Za-z0-9_+/-]+", v["timezone"]), "invalid time zone"),
            (re.fullmatch(r"[A-Za-z0-9_@.-]+", v["locale"]), "invalid locale"),
            (
                self.supported != [],
                f"/{SUPPORTED_LOCALES} has no UTF-8 locale; reinstall glibc",
            ),
            (
                self.supported is None or v["locale"] in self.supported,
                "select a supported UTF-8 locale such as en_US.UTF-8",
            ),
            (valid_date(v["snapshot"]), f"invalid archive date: {v['snapshot']}"),
        )
        for ok, message in checks:
            if not ok:
                raise Refusal(message)
        entry = self.getent("passwd", v["user"])
        if entry is None:
            raise Refusal(f"create the account {v['user']} before installing")
        fields = entry.split(":")
        if fields[5] != f"/home/{v['user']}":
            raise Refusal(f"{v['user']} must live in /home/{v['user']}")
        wheel = self.getent("group", "wheel")
        if wheel is None or v["user"] not in wheel.split(":")[3].split(","):
            raise Refusal(f"{v['user']} must be in the wheel group")
        description = re.sub(r'[\\"$]', "", fields[4].split(",")[0]) or v["user"]
        images = hardware.initramfs_images(self.root)
        if not images:
            raise Refusal(
                "no usable initramfs image under /boot; mount /boot and generate an image"
            )
        microcode = hardware.cpu_microcode(self.root)
        mirrors = live_mirrors(self.root / "etc/pacman.d/mirrorlist")
        template = (TEMPLATES / "configuration.nix").read_text()
        # The template keeps each placeholder in a string or a comment line,
        # so it stays valid Nix. Replace the quoted and whole-line forms first.
        replacements = {
            'users.users."@username@"': f"users.users.{v['user']}",
            '"@images@"': " ".join(map(json.dumps, images)),
            '[ "@mirrors@" ]': (
                "[\n" + "".join(f"    {json.dumps(url)}\n" for url in mirrors) + "  ]"
                if mirrors
                else "[ ]"
            ),
            "    # @microcode@\n": (
                f'    cpu.microcode = "{microcode}";\n' if microcode else ""
            ),
            "@role@": v["role"],
            "@hostname@": v["hostname"],
            "@timezone@": v["timezone"],
            "@locale@": v["locale"],
            "@description@": description,
            "@graphics@": "amd" if hardware.amd_graphics(self.root) else "generic",
            "@username@": v["user"],
            "@snapshot@": v["snapshot"],
        }
        for placeholder, value in replacements.items():
            template = template.replace(placeholder, value)
        return template.rstrip("\n")

    @staticmethod
    def getent(database: str, key: str) -> str | None:
        """The `getent DATABASE KEY` entry, or None."""
        return query("getent", database, key)
