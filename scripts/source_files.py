"""Format or check the source files of each language in this repository.

`nix fmt` runs `format`, and the flake checks source-format and source-lint run
`check-format` and `lint` on a copy of the source. PowerShell is slow, so it has
a check of its own, powershell-source. checks/source-tools.nix pins the tools.

The checks fail for a file that is in no language and not in WITHOUT_TOOL, and
for a pattern that matches no file. So a new file type needs a decision, and a
stale pattern cannot turn a check off.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Literal, NamedTuple

Mode = Literal["format", "check-format", "lint"]
POWERSHELL = ("pwsh", "-NoProfile", "-NonInteractive", "-File")
QMLFORMAT = ("qmlformat", "--ignore-settings")


class Result(NamedTuple):
    failed: bool
    output: str


Tool = Callable[[list[str]], Result]
"""Runs one command on the files and returns its output."""


def execute(command: Iterable[str]) -> Result:
    result = subprocess.run(
        list(command),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        check=False,
    )

    return Result(result.returncode != 0, result.stdout)


def on_files(*command: str) -> Tool:
    """A command that takes every file."""
    return lambda files: execute([*command, *files])


def on_each(*command: str) -> Tool:
    """A command that takes one file."""

    def run(files: list[str]) -> Result:
        results = [execute([*command, file]) for file in files]

        return Result(
            any(result.failed for result in results),
            "".join(result.output for result in results),
        )

    return run


def on_repository(*command: str) -> Tool:
    """A command that finds its files itself."""
    return lambda _files: execute(command)


def check_qml(files: list[str]) -> Result:
    """Compare each file with the output of qmlformat, which has no check mode."""
    findings: list[str] = []
    for file in files:
        formatted = execute([*QMLFORMAT, file])
        if formatted.failed:
            findings.append(formatted.output)
        elif formatted.output != Path(file).read_text("utf-8"):
            findings.append(f"{file}: not formatted\n")

    return Result(bool(findings), "".join(findings))


def matches(path: str, patterns: Iterable[str]) -> bool:
    return any(fnmatchcase(path, pattern) for pattern in patterns)


@dataclass(frozen=True)
class Language:
    """The files of a language and its tools. A path matches a pattern as a
    whole, and `*` also matches `/`."""

    name: str
    patterns: tuple[str, ...]
    formatters: tuple[Tool, ...] = ()
    checks: tuple[Tool, ...] = ()
    """The formatters in the mode that changes nothing."""
    linters: tuple[Tool, ...] = ()
    excluded: tuple[str, ...] = ()
    generated: tuple[str, ...] = ()
    """Files in the layout of the program that writes them: linted only."""

    def select(self, paths: Iterable[str], mode: Mode) -> list[str]:
        skipped = self.excluded if mode == "lint" else self.excluded + self.generated

        return [
            path
            for path in paths
            if matches(path, self.patterns) and path not in skipped
        ]

    def tools(self, mode: Mode) -> tuple[Tool, ...]:
        return {
            "format": self.formatters,
            "check-format": self.checks,
            "lint": self.linters,
        }[mode]


LANGUAGES = (
    Language(
        "Nix",
        ("*.nix",),
        formatters=(on_files("nixfmt"),),
        checks=(on_files("nixfmt", "--check"),),
        linters=(
            on_files("deadnix", "--fail"),
            # statix.toml excludes files, and a file argument ignores it.
            on_repository("statix", "check", "."),
        ),
    ),
    Language(
        "Python",
        ("*.py",),
        # ruff has no rule for the blank lines between blocks.
        formatters=(
            on_files("ruff", "format", "--no-cache", "--force-exclude"),
            on_files(sys.executable, "scripts/blank-lines.py", "--fix"),
        ),
        checks=(
            on_files("ruff", "format", "--no-cache", "--force-exclude", "--check"),
            on_files(sys.executable, "scripts/blank-lines.py"),
        ),
        linters=(on_files("ruff", "check", "--no-cache", "--force-exclude"),),
    ),
    Language(
        # .editorconfig holds the options of shfmt.
        "shell",
        ("*.sh", "*.bash", "*/PKGBUILD", "*/completions/_*", "*/tests/*.zsh"),
        formatters=(on_files("shfmt", "--write"),),
        checks=(on_files("shfmt", "--diff"),),
    ),
    Language(
        "Bash",
        ("*.sh", "*.bash"),
        linters=(on_files("shellcheck", "-x"),),
        # Parts of a program: writeShellApplication checks each with its header.
        excluded=(
            "platforms/arch/deployment/deploy.sh",
            "platforms/arch/deployment/home/switch.sh",
            "platforms/nixos/deploy.sh",
        ),
    ),
    Language(
        # makepkg reads the variables and supplies pkgdir.
        "PKGBUILD",
        ("*/PKGBUILD",),
        linters=(on_files("shellcheck", "-s", "bash", "-e", "SC2034,SC2154"),),
    ),
    Language(
        # No linter reads zsh, so only the syntax is checked.
        "zsh",
        ("*.zsh", "*/completions/_*"),
        linters=(on_each("zsh", "--no-exec"),),
    ),
    Language(
        "PowerShell",
        ("*.ps1", "*.psd1"),
        formatters=(on_files(*POWERSHELL, "scripts/powershell.ps1", "format"),),
        checks=(on_files(*POWERSHELL, "scripts/powershell.ps1", "check"),),
        linters=(on_files(*POWERSHELL, "scripts/powershell.ps1", "lint"),),
    ),
    Language(
        # stylua reads the .stylua.toml above each file. luacheck reads one file.
        "Lua",
        ("*.lua",),
        formatters=(on_files("stylua"),),
        checks=(on_files("stylua", "--check"),),
        linters=(
            on_files("luacheck", "--quiet", "--config", "modules/hyprland/.luacheckrc"),
        ),
    ),
    Language(
        # The .luaurc above each file holds the globals and the lints.
        "Luau",
        ("*.luau",),
        formatters=(on_files("stylua"),),
        checks=(on_files("stylua", "--check"),),
        linters=(on_files("luau-analyze"),),
    ),
    Language(
        "C",
        ("*.c",),
        formatters=(on_files("clang-format", "-i"),),
        checks=(on_files("clang-format", "--dry-run", "--Werror"),),
        # The FreeRDP headers are not here, so the findings stay local.
        linters=(
            on_files(
                "cppcheck",
                "--quiet",
                "--enable=warning,style,performance,portability",
                "--check-level=exhaustive",
                "--error-exitcode=1",
            ),
        ),
    ),
    Language(
        # The shaders of Qt Quick.
        "GLSL",
        ("*.frag",),
        formatters=(on_files("clang-format", "-i"),),
        checks=(on_files("clang-format", "--dry-run", "--Werror"),),
        linters=(on_files("glslang", "--quiet"),),
    ),
    Language(
        "QML",
        ("*.qml",),
        formatters=(on_files(*QMLFORMAT, "--inplace"),),
        checks=(check_qml,),
    ),
    Language(
        "QML configuration",
        ("modules/*quickshell/*.qml",),
        # modules/.qmllint.ini holds the categories.
        linters=(on_files("qmllint", "-E"),),
    ),
    Language(
        "JavaScript, JSON and CSS",
        ("*.js", "*.json", "*.jsonc", "*.css"),
        formatters=(on_files("biome", "format", "--write"),),
        checks=(on_files("biome", "format"),),
        linters=(on_files("biome", "lint", "--error-on-warnings"),),
        # biome.json: QML calls the functions of its JavaScript files, unseen here.
        generated=(
            # arch_pin.py and update_patched.py.
            "checks/arch.json",
            "modules/keyring/source.json",
            "modules/noctalia/source.json",
            # Windows PowerShell, and a test compares the text.
            "modules/winboat/tests/guest-result.json",
        ),
    ),
    Language(
        "TOML",
        ("*.toml",),
        formatters=(on_files("taplo", "fmt"),),
        checks=(on_files("taplo", "fmt", "--check"),),
        linters=(on_files("taplo", "lint"),),
    ),
    Language(
        "YAML",
        ("*.yml", ".yamlfmt", "*/.clang-format"),
        formatters=(on_files("yamlfmt"),),
        checks=(on_files("yamlfmt", "-lint"),),
        linters=(on_files("yamllint", "--strict"),),
    ),
    Language(
        "GitHub Actions",
        (".github/workflows/*.yml",),
        linters=(on_files("actionlint"),),
    ),
    Language(
        "Markdown",
        ("*.md",),
        formatters=(on_files("rumdl", "fmt", "--no-cache"),),
        checks=(on_files("rumdl", "fmt", "--no-cache", "--check"),),
        linters=(
            on_files("rumdl", "check", "--no-cache"),
            # It fetches no external URL.
            on_files("lychee", "--offline", "--no-progress", "--include-fragments"),
        ),
    ),
    Language(
        # just has no linter; it refuses an invalid file.
        "Justfile",
        ("Justfile", "*/justfile"),
        formatters=(on_each("just", "--unstable", "--fmt", "--justfile"),),
        checks=(on_each("just", "--unstable", "--fmt", "--check", "--justfile"),),
    ),
)


COPIED = (
    # The recipe of nixpkgs. Update Flake Lock copies the whole directory, so a
    # new file there needs no decision. statix.toml excludes it too.
    "modules/winboat/recipe/*",
)
"""Unchanged copies of the files of another project. No tool reads them."""

WITHOUT_TOOL = (
    # The configuration of luacheck, in Lua without the suffix.
    "modules/hyprland/.luacheckrc",
    # JSON with comments, without the suffix.
    "modules/.luaurc",
    # The configuration of applications, in formats of their own.
    ".editorconfig",
    ".gitattributes",
    ".gitignore",
    "*.conf",
    # A copy of the file of Arch.
    "modules/keyring/gnome-keyring.install",
    "*.ini",
    "*.env.in",
    "*.Caddyfile",
    "files/home/.config/*/config",
    # Written by a program.
    "*.lock",
    "*/.SRCINFO",
    "*.snapshot",
    "*.patch",
    # Text and data.
    "LICENSE",
    "*/qmldir",
    "VERSION",
    "*.jinja",
    "*.tape",
    "*.template",
    "*.gif",
    "*.png",
    "docs/assets/mascot.svg",
    "checks/container/blob.bin",
    "checks/fixtures/runner-public/*.crt",
    "checks/fixtures/runner-public/*.txt",
)


def uncovered(paths: list[str]) -> list[str]:
    """The files without a decision and the patterns without a file."""
    patterns = [*WITHOUT_TOOL, *COPIED]
    for language in LANGUAGES:
        patterns += language.patterns + language.excluded + language.generated

    return [
        *(f"{path}: in no language" for path in paths if not matches(path, patterns)),
        *(
            f"{pattern}: matches no file"
            for pattern in patterns
            if not any(fnmatchcase(path, pattern) for path in paths)
        ),
    ]


def below(root: Path, path: str) -> str:
    """The path relative to the root. The patterns match relative paths."""
    resolved = Path(path).resolve()
    if not resolved.is_relative_to(root):
        raise SystemExit(f"{path}: outside {root}")

    return str(resolved.relative_to(root))


def listed_files(limit: str) -> list[str]:
    """The regular files below a path. The current directory is the root."""
    if Path(".git").exists():
        command = [
            "git",
            "ls-files",
            "-z",
            "--cached",
            "--others",
            "--exclude-standard",
            "--",
        ]
        listed = subprocess.run(
            [*command, limit], stdout=subprocess.PIPE, text=True, check=False
        )
        if listed.returncode:
            raise SystemExit(listed.returncode)

        paths = [Path(path) for path in listed.stdout.split("\0") if path]
    else:
        # A flake check runs on a copy of the tracked files, without Git.
        given = Path(limit)
        paths = [given] if given.is_file() else list(given.rglob("*"))

    files = [str(path) for path in paths if path.is_file() and not path.is_symlink()]
    if not files:
        raise SystemExit(f"{limit}: no file")

    return files


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Format or check the source files of each language."
    )
    parser.add_argument("mode", choices=["format", "check-format", "lint"])
    parser.add_argument("paths", nargs="*", help="limit the run to these paths")
    choice = parser.add_mutually_exclusive_group()
    names = [language.name for language in LANGUAGES]
    choice.add_argument("--only", choices=names, help="run one language")
    choice.add_argument("--skip", choices=names, help="run the other languages")
    arguments = parser.parse_args()
    mode: Mode = arguments.mode
    root = Path(__file__).resolve().parent.parent
    limits = [below(root, path) for path in arguments.paths]
    os.chdir(root)
    paths = sorted({file for limit in limits or ["."] for file in listed_files(limit)})
    own = [path for path in paths if not matches(path, COPIED)]
    languages = [
        language
        for language in LANGUAGES
        if arguments.only in (None, language.name) and language.name != arguments.skip
    ]

    def run(language: Language) -> list[Result]:
        files = language.select(own, mode)

        # In order, because two formatters can write one file.
        return [tool(files) for tool in language.tools(mode)] if files else []

    with ThreadPoolExecutor() as pool:
        results = list(pool.map(run, languages))

    failed = False
    # `--only` gets the files of one language, and a path limits the files.
    if mode != "format" and not limits and arguments.only is None:
        for problem in uncovered(paths):
            failed = True
            print(problem, file=sys.stderr)

    for language, outcome in zip(languages, results, strict=True):
        for result in outcome:
            if result.failed:
                failed = True
                print(f"==> {language.name}\n{result.output}", file=sys.stderr)

    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
