"""Preflight the literal kernel arguments in native GRUB defaults."""

import re
import shlex
from pathlib import Path

from nix_adapter import Conflict, Files

DEFAULTS = "/etc/default/grub"
DROPIN = "/etc/default/grub.d/zz-nix-config-kernel-params.cfg"
MENU = "/boot/grub/grub.cfg"
ARGUMENT = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*(?:=[A-Za-z0-9_.,:/+@%=-]+)?")
VARIABLE = r"GRUB_CMDLINE_LINUX(?:_DEFAULT)?"
ASSIGNMENT = re.compile(rf"(?:export\s+)?({VARIABLE})=(.*)")
REFERENCE = re.compile(rf"\b{VARIABLE}\b")
NATIVE_ENTRY = re.compile(r"\$menuentry_id_option\s+'gnulinux-([^']+)'")


def check_layout(files: Files) -> None:
    """Require an installed Arch-style menu and its defaults."""
    for name in (DEFAULTS, MENU):
        if not files.path(name).is_file():
            raise Conflict(f"GRUB policy needs an installed GRUB with a regular {name}")


def check_menu(menu: Path, desired: list[str]) -> None:
    """Require each normal native Linux entry to include each argument once."""
    native = normal = found = entry_has_kernel = False
    with menu.open() as generated:
        for line in generated:
            text = line.strip()
            if text == "### BEGIN /etc/grub.d/10_linux ###":
                native = True
            if text == "### END /etc/grub.d/10_linux ###":
                break
            if not native:
                continue
            if text.startswith("menuentry "):
                if normal and not entry_has_kernel:
                    raise Conflict("a normal GRUB entry has no Linux command")
                entry = NATIVE_ENTRY.search(text)
                normal = entry is not None and "-recovery-" not in entry[1]
                entry_has_kernel = False
            words = line.split()
            if normal and len(words) >= 2 and words[0] in {"linux", "linuxefi"}:
                found = entry_has_kernel = True
                check_parameters(words[2:], desired)
    if normal and not entry_has_kernel:
        raise Conflict("a normal GRUB entry has no Linux command")
    if not found:
        raise Conflict("GRUB did not generate a normal Linux entry")


def check_parameters(arguments: list[str], desired: list[str]) -> None:
    for parameter in desired:
        key = parameter.partition("=")[0]
        if [word for word in arguments if word.partition("=")[0] == key] != [parameter]:
            raise Conflict(
                f"the GRUB menu does not apply {key}; verify its native inputs"
            )


def check_arguments(files: Files, desired: list[str]) -> None:
    """Reject a conflicting value before changing the shared menu."""
    if not desired:
        return
    for argument in desired:
        if not ARGUMENT.fullmatch(argument):
            raise Conflict("invalid GRUB kernel argument in the manifest")
    sources = [files.path(DEFAULTS)]
    sources.extend(sorted(files.path(str(Path(DROPIN).parent)).glob("*.cfg")))
    variables: dict[str, list[str]] = {}
    for path in sources:
        name = files.system_name(path)
        if name != DROPIN:
            read_assignments(files, name, variables)
    current = [argument for arguments in variables.values() for argument in arguments]
    for argument in desired:
        key = argument.partition("=")[0]
        present = [value for value in current if value.partition("=")[0] == key]
        if present and present != [argument]:
            raise Conflict(f"GRUB argument {key} conflicts with native defaults")


def read_assignments(files: Files, name: str, variables: dict[str, list[str]]) -> None:
    """Read literal assignments without executing native shell code."""
    for line in files.read(name).splitlines():
        statement = line.strip()
        if (
            not statement
            or statement.startswith("#")
            or not REFERENCE.search(statement)
        ):
            continue
        assignment = ASSIGNMENT.fullmatch(statement)
        if not assignment or name > DROPIN:
            raise Conflict(f"GRUB policy cannot read kernel arguments in {name}")
        variable, literal = assignment.groups()
        try:
            words = shlex.split(literal, comments=True)
        except ValueError:
            words = []
        if len(words) != 1 or any(character in literal for character in "$`\\"):
            raise Conflict(
                f"GRUB policy needs a literal {variable} assignment in {name}"
            )
        variables[variable] = words[0].split()
