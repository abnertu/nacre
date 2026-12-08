"""upgrade aur: move the commit of each declared AUR package in aur.lock to head."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import TypedDict, cast

from .common import Refusal
from .machine import Machine
from .packages import ManifestError, load_manifest

# Tests point this at a directory of bare repositories `<base>.git` and a
# file `rpc/v5/info`; the Nix wrapper puts the real git first on PATH.
AUR = os.environ.get("NACRE_TEST_AUR") or "https://aur.archlinux.org"
LOCK_VERSION = 1
# Seconds for one AUR RPC request.
RPC_TIMEOUT = 60
# The bare clones under the XDG cache home; arch-switch reads them too
# (platforms/arch/switch.py aur_clones).
CLONES = "nacre/aur/clones"
# Sources whose content follows a branch: the built version then differs
# from the locked one.
VCS = ("git+", "git:", "svn+", "hg+", "bzr+", "fossil+")
DEPENDS = ("depends", "makedepends", "checkdepends")


class Entry(TypedDict):
    """The locked state of one AUR package."""

    base: str
    commit: str
    version: str
    maintainer: str | None


@dataclass
class SrcInfo:
    """The fields of a `.SRCINFO`: the base section and each pkgname section."""

    base: dict[str, list[str]] = field(default_factory=dict[str, list[str]])
    packages: dict[str, dict[str, list[str]]] = field(
        default_factory=dict[str, dict[str, list[str]]]
    )

    @property
    def version(self) -> str:
        epoch = self.base.get("epoch", [""])[0]
        pkgver = self.base.get("pkgver", [""])[0]
        pkgrel = self.base.get("pkgrel", [""])[0]
        return f"{epoch + ':' if epoch else ''}{pkgver}-{pkgrel}"

    def sources(self) -> list[str]:
        found: list[str] = []
        for section in (self.base, *self.packages.values()):
            for key, values in section.items():
                if key == "source" or key.startswith("source_"):
                    found.extend(values)
        return found

    def dependencies(self, pkgname: str) -> list[str]:
        """What makepkg --syncdeps installs to build and run `pkgname`."""
        found: list[str] = []
        own = self.packages.get(pkgname, {})
        for key in DEPENDS:
            for name in (key, f"{key}_x86_64"):
                # A pkgname section overrides the base's run dependencies.
                values = own.get(name) if key == "depends" and name in own else None
                found.extend(values if values is not None else self.base.get(name, []))
        return list(dict.fromkeys(found))


def parse_srcinfo(text: str) -> SrcInfo:
    info = SrcInfo()
    section = info.base
    for line in text.splitlines():
        key, separator, value = line.strip().partition(" = ")
        if not separator:
            continue
        if key == "pkgname":
            section = info.packages.setdefault(value, {})
            continue
        section.setdefault(key, []).append(value)
    return info


def lock_path(machine: Machine) -> Path:
    """`<checkout>/aur.lock`, or `$NACRE_AUR_LOCK` for the repository fixture."""
    explicit = os.environ.get("NACRE_AUR_LOCK")
    return Path(explicit) if explicit else machine.flake / "aur.lock"


def read_lock(path: Path) -> dict[str, Entry]:
    """The entries of a lock file; a missing file is an empty lock."""
    if not path.exists():
        return {}
    try:
        data = cast(dict[str, object], json.loads(path.read_text()))
        if data.get("version") != LOCK_VERSION:
            raise ValueError(f"unknown lock version {data.get('version')!r}")
        packages = cast(dict[str, Entry], data["packages"])
        for name, entry in packages.items():
            if set(entry) != set(Entry.__annotations__):
                raise ValueError(f"entry {name} has unknown keys")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise Refusal(f"{path} is not a readable AUR lock: {error}") from error
    return packages


def write_lock(path: Path, packages: dict[str, Entry]) -> None:
    text = json.dumps(
        {"version": LOCK_VERSION, "packages": packages}, indent=2, sort_keys=True
    )
    path.write_text(text + "\n")


def declared(machine: Machine, *, capture: bool = False) -> dict[str, bool]:
    """Each declared AUR pkgname, mapped to whether it is held."""
    try:
        rows = load_manifest(machine, capture=capture)
    except ManifestError as error:
        raise Refusal(str(error)) from None
    return {
        row["native"] or row["name"]: row["hold"]
        for row in rows
        if row["manager"] == "aur"
    }


class Unavailable(Exception):
    """The AUR did not answer."""


def rpc_info(names: list[str]) -> dict[str, dict[str, object]]:
    """The RPC `info` result of each name that the AUR knows."""
    body = urllib.parse.urlencode([("arg[]", name) for name in names]).encode()
    request = urllib.request.Request(f"{AUR}/rpc/v5/info", data=body)
    try:
        with urllib.request.urlopen(request, timeout=RPC_TIMEOUT) as response:
            answer: object = json.load(response)
    except (OSError, ValueError) as error:
        raise Unavailable(str(error)) from None
    info = cast(dict[str, object], answer) if isinstance(answer, dict) else {}
    if info.get("type") != "multiinfo":
        raise Unavailable("the RPC answer is not an info result")
    try:
        results = cast(list[dict[str, object]], info["results"])
        return {str(result["Name"]): result for result in results}
    except (KeyError, TypeError) as error:
        raise Unavailable(f"the RPC answer lacks {error}") from None


def cache_dir() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / CLONES


def git(repository: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repository), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def fetch_head(base: str) -> tuple[str, str]:
    """Fetch the head of `base`; return its commit and `.SRCINFO` text."""
    clone = cache_dir() / base
    if not (clone / "HEAD").exists():
        clone.mkdir(parents=True, exist_ok=True)
        init = git(clone, "init", "--quiet", "--bare")
        if init.returncode != 0:
            raise OSError(init.stderr.strip())
    fetched = git(clone, "fetch", "--quiet", "--no-tags", f"{AUR}/{base}.git", "HEAD")
    if fetched.returncode != 0:
        raise OSError(fetched.stderr.strip() or "git fetch failed")
    commit = git(clone, "rev-parse", "FETCH_HEAD").stdout.strip()
    shown = git(clone, "show", f"{commit}:.SRCINFO")
    if shown.returncode != 0:
        raise OSError(f"commit {commit[:12]} has no .SRCINFO")
    return commit, shown.stdout


def unsatisfied(dependencies: list[str]) -> list[str]:
    """The dependency strings that no sync package satisfies."""

    def resolves(*targets: str) -> bool:
        result = subprocess.run(
            ["pacman", "-Sddp", "--print-format", "%n", "--", *targets],
            capture_output=True,
            check=False,
        )
        return result.returncode == 0

    if not dependencies or resolves(*dependencies):
        return []
    return [name for name in dependencies if not resolves(name)]


def head_entry(
    pkgname: str, result: dict[str, object], heads: dict[str, tuple[str, str]]
) -> Entry:
    """The entry of `pkgname` at the head of its base, or OSError naming the problem."""
    base = result.get("PackageBase")
    if not isinstance(base, str):
        raise OSError("the RPC answer names no package base")
    if base not in heads:
        heads[base] = fetch_head(base)
    commit, text = heads[base]
    info = parse_srcinfo(text)
    if pkgname not in info.packages:
        raise OSError(f".SRCINFO of {base} at {commit[:12]} has no pkgname {pkgname}")
    # A source is `URL` or `NAME::URL`.
    vcs = [s for s in info.sources() if s.rpartition("::")[2].startswith(VCS)]
    if vcs:
        raise OSError(f"a VCS source changes the built version: {vcs[0]}")
    missing = unsatisfied(info.dependencies(pkgname))
    if missing:
        raise OSError(f"no repository package satisfies {', '.join(missing)}")
    maintainer = result.get("Maintainer")
    return {
        "base": base,
        "commit": commit,
        "version": info.version,
        "maintainer": maintainer if isinstance(maintainer, str) else None,
    }


def report(message: str) -> None:
    print(f"aur.lock: {message}", file=sys.stderr)


def move(targets: list[str], old: dict[str, Entry], new: dict[str, Entry]) -> bool:
    """Set the entry of each target in `new` to head; return whether one failed."""
    results = rpc_info(targets)
    heads: dict[str, tuple[str, str]] = {}
    failed = False
    for name in targets:
        result = results.get(name)
        try:
            if result is None:
                raise OSError("the AUR has no such package")
            entry = head_entry(name, result, heads)
        except OSError as error:
            failed = True
            report(f"{name} {'kept' if name in old else 'not locked'}: {error}")
            continue
        new[name] = entry
    return failed


def keep_bases(
    packages: dict[str, bool], old: dict[str, Entry], new: dict[str, Entry]
) -> bool:
    """Undo each move that splits a base over two commits; return whether one did.

    A held or failed pkgname keeps its commit, so its siblings keep theirs.
    """
    commits: dict[str, set[str]] = {}
    for name in packages:
        if name in new:
            commits.setdefault(new[name]["base"], set()).add(new[name]["commit"])
    split = False
    for name in sorted(packages):
        entry = new.get(name)
        if entry is None or len(commits[entry["base"]]) < 2 or old.get(name) == entry:
            continue
        split = True
        report(
            f"{name} {'kept' if name in old else 'not locked'}: another pkgname of "
            f"{entry['base']} keeps its commit; release its hold to move the base"
        )
        if name in old:
            new[name] = old[name]
        else:
            del new[name]
    return split


def track(path: Path) -> bool:
    """Make a Git checkout's flake see the lock; return whether that failed."""
    inside = git(path.parent, "rev-parse", "--is-inside-work-tree")
    if (
        inside.returncode != 0
        or git(path.parent, "ls-files", "--error-unmatch", "--", path.name).returncode
        == 0
    ):
        return False
    added = git(path.parent, "add", "--intent-to-add", "--", path.name)
    if added.returncode != 0:
        report(f"the flake cannot read {path.name}: {added.stderr.strip()}")
        return True
    return False


def upgrade_aur(machine: Machine, *, add_only: bool = False) -> int:
    """Move each declared package's entry to head; return 1 after a problem.

    A held package keeps its entry. With `add_only`, only packages without an
    entry get one, and no entry moves or goes away. A package problem keeps
    that package's entry as it is.
    """
    path = lock_path(machine)
    old = read_lock(path)
    packages = declared(machine)
    if not packages and not path.exists():
        return 0
    targets = [
        name
        for name, held in sorted(packages.items())
        if name not in old or not (held or add_only)
    ]
    new = {name: entry for name, entry in old.items() if add_only or name in packages}
    try:
        failed = move(targets, old, new) if targets else False
    except Unavailable as error:
        report(f"unchanged; the AUR did not answer: {error}")
        return 1
    failed = keep_bases(packages, old, new) or failed
    for name in sorted(new):
        entry, previous = new[name], old.get(name)
        if previous is None:
            report(f"{name} {entry['version']} ({entry['commit'][:12]})")
        elif previous["commit"] != entry["commit"]:
            report(
                f"{name} {previous['version']} -> {entry['version']} "
                f"({entry['commit'][:12]})"
            )
    for name in sorted(set(old) - set(new)):
        report(f"{name} removed; it is no longer declared")
    if new != old or not path.exists():
        write_lock(path, new)
    failed = track(path) or failed
    return 1 if failed else 0


def require_locked(machine: Machine) -> None:
    """Refuse while a declared AUR package has no aur.lock entry."""
    unlocked = sorted(set(declared(machine)) - set(read_lock(lock_path(machine))))
    if unlocked:
        raise Refusal(
            "declared AUR packages have no aur.lock entry: "
            + " ".join(unlocked)
            + "; run nacre upgrade aur"
        )


def lock_before_upgrade(machine: Machine) -> None:
    """Move aur.lock for `nacre upgrade system`; refuse while a package stays unlocked.

    A failed lock command keeps the entries that it could not move, so the
    upgrade goes on with them.
    """
    if upgrade_aur(machine) != 0:
        print(
            "warning: nacre upgrade aur did not move every entry; "
            "the upgrade keeps the entries above",
            file=sys.stderr,
        )
    require_locked(machine)
