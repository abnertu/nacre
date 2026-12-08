"""upgrade aur: review each AUR change, then move aur.lock to the accepted heads."""

from __future__ import annotations

import json
import os
import re
import signal
import string
import subprocess
import sys
import urllib.parse
import urllib.request
from collections.abc import Callable, Generator
from contextlib import contextmanager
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
# The checksum arrays of makepkg: `<algo>sums` and `<algo>sums_<arch>`.
SUMS = ("ck", "md5", "sha1", "sha224", "sha256", "sha384", "sha512", "b2")
# A source protocol prefix such as `git+` in `git+https://host/path`.
PROTOCOL = re.compile(r"^[A-Za-z0-9.-]+\+")
# Files of each AUR repository: a new one is no `new-file`.
STANDARD_FILES = {"PKGBUILD", ".SRCINFO"}
QUESTION = "[a]ccept, [d]iff, [s]kip, [r]eject, [q]uit? "
ANSWERS = {
    "a": "accept",
    "accept": "accept",
    "s": "skip",
    "skip": "skip",
    "r": "reject",
    "reject": "reject",
}
# Without a review base, a text file of the head prints this many lines.
WHOLE_LINES = 1000
# Bidirectional controls: they reorder the text that a terminal shows.
BIDI = (0x061C, 0x200E, 0x200F, *range(0x202A, 0x202F), *range(0x2066, 0x206A))
VISIBLE = str.maketrans(
    {
        code: f"\\x{code:02x}"
        for code in (*range(0x20), 0x7F, *range(0x80, 0xA0))
        if chr(code) not in "\n\t"
    }
    | {code: f"\\u{code:04x}" for code in BIDI}
)


class Entry(TypedDict):
    """The locked state of one AUR package."""

    base: str
    commit: str
    version: str
    maintainer: str | None


def host_of(url: str) -> str | None:
    """The host of `url`; ValueError when it does not parse."""
    return urllib.parse.urlsplit(url).hostname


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

    def unverified(self) -> list[str]:
        """The sources that no checksum other than `SKIP` covers.

        The source at index `i` of `source<suffix>` is verified when a
        `<algo>sums<suffix>` array of the same section holds a sum at `i`.
        """
        found: list[str] = []
        for section in (self.base, *self.packages.values()):
            for key, values in section.items():
                if key != "source" and not key.startswith("source_"):
                    continue
                suffix = key.removeprefix("source")
                for index, source in enumerate(values):
                    sums = (section.get(f"{algo}sums{suffix}", []) for algo in SUMS)
                    if not any(index < len(s) and s[index] != "SKIP" for s in sums):
                        found.append(source)
        return found

    def source_urls(self) -> list[str]:
        """Each source URL without its `NAME::` and protocol prefix; no local file."""
        urls = (PROTOCOL.sub("", s.rpartition("::")[2]) for s in self.sources())
        return [url for url in urls if "://" in url]

    def hosts(self) -> set[str]:
        """The host of each source URL that parses."""
        found: set[str] = set()
        for url in self.source_urls():
            try:
                host = host_of(url)
            except ValueError:
                continue
            if host:
                found.add(host)
        return found

    def unparsable_sources(self) -> list[str]:
        """The source URLs whose host does not parse."""
        found: list[str] = []
        for url in self.source_urls():
            try:
                host_of(url)
            except ValueError:
                found.append(url)
        return found

    def pgp_keys(self) -> set[str]:
        sections = (self.base, *self.packages.values())
        return {key for section in sections for key in section.get("validpgpkeys", [])}

    def install(self, pkgname: str) -> str | None:
        """The install script of `pkgname`: its own, else the base's."""
        values = self.packages.get(pkgname, {}).get("install") or self.base.get(
            "install"
        )
        return values[0] if values else None

    def dependency_names(self, pkgname: str) -> set[str]:
        """The names of `dependencies`, without a version bound."""
        return {
            re.split(r"[<>=]", item, maxsplit=1)[0]
            for item in self.dependencies(pkgname)
        }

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


def is_alpha(c: str) -> bool:
    return c != "" and c in string.ascii_letters


def is_digit(c: str) -> bool:
    return c != "" and c in string.digits


def skip_separators(text: str, index: int) -> int:
    while index < len(text) and not (is_alpha(text[index]) or is_digit(text[index])):
        index += 1
    return index


def run_end(text: str, index: int, kind: Callable[[str], bool]) -> int:
    while index < len(text) and kind(text[index]):
        index += 1
    return index


def compare_segment(
    one: str, i: int, two: str, j: int, gaps: tuple[int, int]
) -> tuple[int, int, int]:
    """Compare the segments at `one[i]` and `two[j]`, after separators of the
    lengths `gaps`; return the result and the two segment ends."""
    if gaps[0] != gaps[1]:
        return (-1 if gaps[0] < gaps[1] else 1), i, j
    kind = is_digit if is_digit(one[i]) else is_alpha
    end1, end2 = run_end(one, i, kind), run_end(two, j, kind)
    part1, part2 = one[i:end1], two[j:end2]
    if not part2:
        # A number is newer than letters.
        return (1 if kind is is_digit else -1), end1, end2
    if kind is is_digit:
        part1, part2 = part1.lstrip("0"), part2.lstrip("0")
    key1, key2 = (len(part1), part1), (len(part2), part2)
    if kind is is_alpha:
        key1, key2 = (0, part1), (0, part2)
    return (key1 > key2) - (key1 < key2), end1, end2


def rpmvercmp(one: str, two: str) -> int:
    """Compare two version parts as libalpm's rpmvercmp does."""
    if one == two:
        return 0
    i = j = start1 = start2 = 0
    while i < len(one) and j < len(two):
        i, j = skip_separators(one, i), skip_separators(two, j)
        if i >= len(one) or j >= len(two):
            break
        result, i, j = compare_segment(one, i, two, j, (i - start1, j - start2))
        if result:
            return result
        start1, start2 = i, j
    rest1, rest2 = one[i:], two[j:]
    if not rest1 and not rest2:
        return 0
    # A remaining letter segment is older than an empty one.
    if (not rest1 and not is_alpha(rest2[0])) or (rest1 and is_alpha(rest1[0])):
        return -1
    return 1


def split_version(version: str) -> tuple[str, str, str | None]:
    """Epoch, version and pkgrel of `[epoch:]version[-pkgrel]`."""
    digits = len(version) - len(version.lstrip("0123456789"))
    rest, dash, release = version.rpartition("-")
    if not dash:
        rest, release = version, None
    if version[digits : digits + 1] == ":":
        return version[:digits] or "0", rest[digits + 1 :], release
    return "0", rest, release


def vercmp(one: str, two: str) -> int:
    """-1, 0 or 1 as `one` is older than, equal to or newer than `two`, by the
    rules of pacman's vercmp: epoch, then version, then pkgrel when both have one."""
    if one == two:
        return 0
    epoch1, version1, release1 = split_version(one)
    epoch2, version2, release2 = split_version(two)
    result = rpmvercmp(epoch1, epoch2) or rpmvercmp(version1, version2)
    if result == 0 and release1 is not None and release2 is not None:
        result = rpmvercmp(release1, release2)
    return result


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


def load_lock(path: Path) -> tuple[dict[str, Entry], dict[str, str]]:
    """The entries and the rejected commits of a lock file, by base; a missing
    file is an empty lock."""
    if not path.exists():
        return {}, {}
    try:
        data = cast(dict[str, object], json.loads(path.read_text()))
        if data.get("version") != LOCK_VERSION:
            raise ValueError(f"unknown lock version {data.get('version')!r}")
        packages = cast(dict[str, Entry], data["packages"])
        for name, entry in packages.items():
            if set(entry) != set(Entry.__annotations__):
                raise ValueError(f"entry {name} has unknown keys")
        rejected: object = data.get("rejected", {})
        if not isinstance(rejected, dict) or not all(
            isinstance(key, str) and isinstance(value, str)
            for key, value in cast(dict[object, object], rejected).items()
        ):
            raise ValueError("rejected is not an object of strings")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise Refusal(f"{path} is not a readable AUR lock: {error}") from error
    return packages, cast(dict[str, str], rejected)


def read_lock(path: Path) -> dict[str, Entry]:
    """The entries of a lock file; a missing file is an empty lock."""
    return load_lock(path)[0]


def write_lock(
    path: Path, packages: dict[str, Entry], rejected: dict[str, str] | None = None
) -> None:
    """Write the lock; the `rejected` key only while it holds a record."""
    data: dict[str, object] = {"version": LOCK_VERSION, "packages": packages}
    if rejected:
        data["rejected"] = rejected
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")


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


def shown(text: str | bytes) -> str:
    """AUR text as it may print: bytes that are not UTF-8, control characters
    except newline and tab, and bidirectional controls become visible escapes."""
    if isinstance(text, bytes):
        text = text.decode("utf-8", "backslashreplace")
    return text.translate(VISIBLE)


def git(repository: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repository), *args],
        capture_output=True,
        text=True,
        errors="replace",
        check=False,
    )


def git_bytes(repository: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    """Git output of AUR content: bytes, which need not be UTF-8."""
    return subprocess.run(
        ["git", "-C", str(repository), *args], capture_output=True, check=False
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
    srcinfo = read_srcinfo(clone, commit)
    if srcinfo is None:
        raise OSError(f"commit {commit[:12]} has no .SRCINFO")
    return commit, srcinfo


def read_srcinfo(clone: Path, commit: str) -> str | None:
    """The `.SRCINFO` text of `commit`, or None when Git cannot read it.

    `cat-file` is plumbing: no diff or display setting changes it.
    """
    read = git_bytes(clone, "cat-file", "blob", f"{commit}:.SRCINFO")
    if read.returncode != 0:
        return None
    return read.stdout.decode("utf-8", "backslashreplace")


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
    print(f"aur.lock: {shown(message)}", file=sys.stderr)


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


class ReviewStopped(Exception):
    """The operator ended the AUR review: quit, end of input or Ctrl-C."""


@dataclass
class LockResult:
    """The outcome of `upgrade_aur`.

    `failed`: a package problem or an AUR outage. `unaccepted`: the candidate
    entry of each pkgname whose change waits for a review.
    """

    failed: bool
    unaccepted: dict[str, Entry] = field(default_factory=dict[str, Entry])


def changes(
    packages: dict[str, bool], old: dict[str, Entry], new: dict[str, Entry]
) -> dict[str, list[str]]:
    """The declared pkgnames whose candidate entry differs, by base in base order."""
    found: dict[str, list[str]] = {}
    for name in sorted(packages):
        entry = new.get(name)
        if entry is not None and entry != old.get(name):
            found.setdefault(entry["base"], []).append(name)
    return dict(sorted(found.items()))


def summarize(
    names: list[str], old: dict[str, Entry], new: dict[str, Entry], found: list[str]
) -> None:
    head = new[names[0]]
    maintainer = shown(head["maintainer"] or "none")
    report(f"review {head['base']}, maintainer {maintainer}")
    for name in names:
        entry, previous = new[name], old.get(name)
        version = entry["version"]
        if previous is not None:
            version = f"{previous['version']} -> {version}"
        print(shown(f"  {name} {version} ({entry['commit'][:12]})"), file=sys.stderr)
    print(f"  flags: {', '.join(found) or 'none'}", file=sys.stderr)


def srcinfo_at(clone: Path, commit: str) -> SrcInfo:
    text = read_srcinfo(clone, commit)
    if text is None:
        raise GitFailed(f"git cannot read .SRCINFO of commit {commit[:12]}")
    return parse_srcinfo(text)


def tree(clone: Path, commit: str) -> dict[str, str]:
    """The object id of each path of `commit`."""
    listed = git_read(clone, "ls-tree", "-r", "-z", "--full-tree", commit)
    found: dict[str, str] = {}
    for record in filter(None, listed.split(b"\0")):
        meta, _, path = record.partition(b"\t")
        found[path.decode("utf-8", "backslashreplace")] = meta.split()[2].decode()
    return found


def flags(
    names: list[str], old: dict[str, Entry], new: dict[str, Entry], locked: str | None
) -> list[str]:
    """The risk flags of the change of one base, in their fixed order.

    `locked` is the review base. Without one, the flags that compare with it
    do not print, and `history` prints for a locked pkgname.
    """
    head = new[names[0]]
    clone = cache_dir() / head["base"]
    info, files = srcinfo_at(clone, head["commit"]), tree(clone, head["commit"])
    before = srcinfo_at(clone, locked) if locked else None
    before_files = tree(clone, locked) if locked else None
    pairs = [(new[name], old[name]) for name in names if name in old]

    def script_changed(name: str) -> bool:
        script = info.install(name)
        if script is None:
            return False
        if before is None or before_files is None:
            return True
        previous = before.install(name)
        return script != previous or files.get(script) != before_files.get(script)

    checks = {
        "new-package": len(pairs) < len(names),
        "history": locked is None and bool(pairs),
        "maintainer": any(
            e["maintainer"] is None or e["maintainer"] != p["maintainer"]
            for e, p in pairs
        ),
        # An unparsable source counts as a host that the review base lacks.
        "source-host": before is not None
        and bool(info.hosts() - before.hosts() or info.unparsable_sources()),
        "unverified-source": bool(info.unverified()),
        "install-script": any(script_changed(name) for name in names),
        "pgp-keys": bool(info.pgp_keys())
        or (before is not None and info.pgp_keys() != before.pgp_keys()),
        "new-file": before_files is not None
        and bool(set(files) - set(before_files) - STANDARD_FILES),
        "dependency": before is not None
        and any(
            info.dependency_names(name) - before.dependency_names(name)
            for name in names
        ),
        "downgrade": any(vercmp(e["version"], p["version"]) < 0 for e, p in pairs),
        "same-version": any(
            e["commit"] != p["commit"] and vercmp(e["version"], p["version"]) == 0
            for e, p in pairs
        ),
    }
    return [name for name, found in checks.items() if found]


def emit(text: str) -> None:
    """Write `text` to stderr without a buffer, so Ctrl-C stops it at once."""
    sys.stderr.flush()
    data = memoryview(text.encode())
    while data:
        data = data[os.write(sys.stderr.fileno(), data) :]


def review_base(names: list[str], old: dict[str, Entry], head: Entry) -> str | None:
    """The locked commit of the base, when it is an ancestor of the head.

    Each locked pkgname must be locked in this base at that one commit; a
    pkgname that moved in from another base leaves no review base.
    """
    entries = [old[name] for name in names if name in old]
    commits = {entry["commit"] for entry in entries}
    if len(commits) != 1 or any(e["base"] != head["base"] for e in entries):
        return None
    locked = commits.pop()
    clone = cache_dir() / head["base"]
    ancestor = git(clone, "merge-base", "--is-ancestor", locked, head["commit"])
    return locked if ancestor.returncode == 0 else None


class GitFailed(Exception):
    """A Git command on AUR content failed."""


def git_read(clone: Path, *args: str) -> bytes:
    """The output of a Git command on AUR content; GitFailed when it fails."""
    result = git_bytes(clone, *args)
    if result.returncode != 0:
        error = result.stderr.decode("utf-8", "backslashreplace").strip()
        raise GitFailed(f"git {args[0]} failed: {error or result.returncode}")
    return result.stdout


def scripts(clone: Path, *commits: str) -> set[str]:
    """`PKGBUILD` and each install script that a `.SRCINFO` of `commits` names."""
    found = {"PKGBUILD"}
    for commit in commits:
        info = parse_srcinfo(read_srcinfo(clone, commit) or "")
        for section in (info.base, *info.packages.values()):
            found.update(section.get("install", []))
    return found


def whole(clone: Path, head: str) -> str:
    """Each file of `head`: a binary file as one line, a text file shortened.

    The PKGBUILD and the install scripts always print as text.
    """
    listed = git_read(clone, "ls-tree", "-r", "-z", "--full-tree", head)
    text = scripts(clone, head)
    out: list[str] = []
    for record in filter(None, listed.split(b"\0")):
        meta, _, path = record.partition(b"\t")
        kind, obj = meta.split()[1:3]
        name = shown(path)
        if kind != b"blob":
            out.append(f"==> {name} ({shown(kind)})\n")
            continue
        content = git_read(clone, "cat-file", "blob", obj.decode())
        if b"\0" in content and path.decode(errors="replace") not in text:
            out.append(f"==> {name}: binary, {len(content)} bytes\n")
            continue
        lines = shown(content).split("\n")
        if lines[-1] == "":
            lines.pop()
        out.append(f"==> {name}\n")
        out.extend(f"{line}\n" for line in lines[:WHOLE_LINES])
        if len(lines) > WHOLE_LINES:
            out.append(f"... {len(lines) - WHOLE_LINES} more lines\n")
    return "".join(out)


def diff(clone: Path, locked: str, head: str) -> str:
    """`git diff` from `locked` to `head`; the scripts always as text."""
    options = ("diff", "--no-color", "--no-ext-diff", "--no-textconv")
    paths = sorted(scripts(clone, locked, head))
    literal = [f":(literal){path}" for path in paths]
    excluded = [f":(exclude,literal){path}" for path in paths]
    texts = git_read(clone, *options, "--text", locked, head, "--", *literal)
    rest = git_read(clone, *options, locked, head, "--", ".", *excluded)
    return shown(texts + rest)


def show_diff(head: Entry, locked: str | None) -> None:
    """Print the change of a base: the diff from its review base, else the head.

    A Git failure prints instead of the change, so it stays visible.
    """
    clone = cache_dir() / head["base"]
    try:
        if locked is None:
            emit(whole(clone, head["commit"]))
        else:
            emit(diff(clone, locked, head["commit"]) or "no file changed\n")
    except GitFailed as error:
        report(f"{head['base']}: the change cannot show; {error}")


def ask(show: Callable[[], None], rejectable: bool) -> str:
    """`accept`, `skip` or `reject`; ReviewStopped on quit or end of input."""
    while True:
        sys.stderr.write(QUESTION)
        sys.stderr.flush()
        line = sys.stdin.readline()
        if not line:
            sys.stderr.write("\n")
            raise ReviewStopped
        answer = line.strip().lower()
        if answer in ("q", "quit"):
            raise ReviewStopped
        if answer in ("d", "diff"):
            show()
        elif ANSWERS.get(answer) == "reject" and not rejectable:
            report(
                "reject needs an entry of each pkgname of the change in this base "
                "and a new commit; skip leaves this change to the next review"
            )
        elif answer in ANSWERS:
            return ANSWERS[answer]


def assess(
    pending: dict[str, list[str]], old: dict[str, Entry], new: dict[str, Entry]
) -> tuple[dict[str, tuple[str | None, list[str]]], bool]:
    """The review base and the flags of each change; whether one failed.

    A Git failure makes a package problem: the base keeps its entries in
    `new` and gets no question.
    """
    assessed: dict[str, tuple[str | None, list[str]]] = {}
    failed = False
    for base, names in pending.items():
        head = new[names[0]]
        locked = review_base(names, old, head)
        try:
            assessed[base] = (locked, flags(names, old, new, locked))
        except GitFailed as error:
            failed = True
            for name in names:
                report(f"{name} {'kept' if name in old else 'not locked'}: {error}")
                if name in old:
                    new[name] = old[name]
                else:
                    del new[name]
    return assessed, failed


def review(
    pending: dict[str, list[str]],
    assessed: dict[str, tuple[str | None, list[str]]],
    old: dict[str, Entry],
    new: dict[str, Entry],
    yes: bool,
) -> tuple[set[str], set[str], bool]:
    """The accepted and the rejected bases, and whether the operator stopped
    the review.

    Reject needs an entry of each pkgname in the same base and a head that
    is not the locked commit, so that each record names a base of the lock
    and a new commit.
    """
    accepted: set[str] = set()
    rejected: set[str] = set()
    try:
        for base, names in pending.items():
            head = new[names[0]]
            locked, found = assessed[base]
            summarize(names, old, new, found)
            if yes:
                accepted.add(base)
                continue
            rejectable = all(
                name in old
                and old[name]["base"] == head["base"]
                and old[name]["commit"] != head["commit"]
                for name in names
            )
            answer = ask(
                lambda head=head, locked=locked: show_diff(head, locked), rejectable
            )
            if answer == "accept":
                accepted.add(base)
            elif answer == "reject":
                rejected.add(base)
    except (ReviewStopped, KeyboardInterrupt):
        return accepted, rejected, True
    return accepted, rejected, False


@contextmanager
def deferred_interrupt() -> Generator[None]:
    """Hold back Ctrl-C until the block ends, so the lock is written whole."""
    signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGINT})
    try:
        yield
    finally:
        signal.pthread_sigmask(signal.SIG_UNBLOCK, {signal.SIGINT})


def waiting(pending: dict[str, list[str]]) -> None:
    """Name the changes that wait because no terminal can review them."""
    names = [name for group in pending.values() for name in group]
    count = len(pending)
    report(
        f"{count} {'change waits' if count == 1 else 'changes wait'} for a review: "
        f"{', '.join(names)}; run nacre upgrade aur on a terminal, "
        "or nacre upgrade aur --yes to accept them"
    )


def keep_rejected(
    pending: dict[str, list[str]],
    records: dict[str, str],
    old: dict[str, Entry],
    new: dict[str, Entry],
) -> None:
    """Keep the entries of each base whose head is its rejected commit.

    One line names each such base; a pkgname of it without an entry stays
    without one.
    """
    for base, names in pending.items():
        commit = new[names[0]]["commit"]
        if records.get(base) != commit:
            continue
        for name in names:
            if name in old:
                new[name] = old[name]
            else:
                del new[name]
        locked = [name for name in names if name in old]
        unlocked = [name for name in names if name not in old]
        kept = f"; the lock keeps {', '.join(locked)}" if locked else ""
        line = (
            f"{base} {commit[:12]} rejected{kept}. Remove the line of {base} under "
            '"rejected" in aur.lock to review it again'
        )
        if unlocked:
            line += (
                f"; {', '.join(unlocked)} {'has' if len(unlocked) == 1 else 'have'} "
                "no entry: withdraw it, or remove that line"
            )
        report(line)


def report_moves(old: dict[str, Entry], lock: dict[str, Entry]) -> None:
    """One line for each entry that the lock adds, moves or drops."""
    for name in sorted(lock):
        entry, previous = lock[name], old.get(name)
        if previous is None:
            report(f"{name} {entry['version']} ({entry['commit'][:12]})")
        elif previous["commit"] != entry["commit"]:
            report(
                f"{name} {previous['version']} -> {entry['version']} "
                f"({entry['commit'][:12]})"
            )
        elif previous != entry:
            report(f"{name} {entry['version']}: new maintainer")
    for name in sorted(set(old) - set(lock)):
        report(f"{name} removed; it is no longer declared")


def upgrade_aur(
    machine: Machine, *, add_only: bool = False, yes: bool = False
) -> LockResult:
    """Review each change of a declared package's entry, then write the lock.

    The candidate lock moves each entry to head. A held package keeps its
    entry. With `add_only`, only packages without an entry get one, and no
    entry moves or goes away. A package problem keeps that package's entry as
    it is. Each change of a base needs an accept on a terminal, or `yes`.
    Raises ReviewStopped after writing the changes accepted so far.
    """
    path = lock_path(machine)
    old, records = load_lock(path)
    packages = declared(machine)
    if not packages and not path.exists():
        return LockResult(failed=False)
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
        return LockResult(failed=True)
    failed = keep_bases(packages, old, new) or failed
    keep_rejected(changes(packages, old, new), records, old, new)
    assessed, problem = assess(changes(packages, old, new), old, new)
    failed = problem or failed
    pending = changes(packages, old, new)
    stopped = False
    rejected = set[str]()
    if yes or sys.stdin.isatty():
        accepted, rejected, stopped = review(pending, assessed, old, new, yes)
    else:
        accepted = set[str]()
        if pending:
            waiting(pending)
    with deferred_interrupt():
        unaccepted = {
            name: new[name]
            for base, names in pending.items()
            if base not in accepted
            for name in names
        }
        lock = {
            name: old[name] if name in unaccepted else entry
            for name, entry in new.items()
            if name not in unaccepted or name in old
        }
        report_moves(old, lock)
        kept = records | {base: new[pending[base][0]]["commit"] for base in rejected}
        # An accept moves its base; a base without an entry has no record.
        kept = {base: commit for base, commit in kept.items() if base not in accepted}
        if not add_only:
            bases = {entry["base"] for entry in lock.values()}
            kept = {base: commit for base, commit in kept.items() if base in bases}
        if lock != old or kept != records or not path.exists():
            write_lock(path, lock, kept)
        failed = track(path) or failed
    if stopped:
        report("review stopped; the lock keeps the changes accepted so far")
        raise ReviewStopped
    return LockResult(failed=failed, unaccepted=unaccepted)


def unlocked(machine: Machine) -> list[str]:
    """The declared AUR packages without an aur.lock entry."""
    return sorted(set(declared(machine)) - set(read_lock(lock_path(machine))))


def require_locked(machine: Machine) -> None:
    """Refuse while a declared AUR package has no aur.lock entry."""
    names = unlocked(machine)
    if names:
        raise Refusal(
            "declared AUR packages have no aur.lock entry: "
            + " ".join(names)
            + "; run nacre upgrade aur"
        )


def lock_before_upgrade(machine: Machine) -> None:
    """Review aur.lock for `nacre upgrade system`; refuse while a package stays unlocked.

    A stop of the review ends the upgrade (ReviewStopped). A failed lock
    command keeps the entries that it could not move, so the upgrade goes on
    with them. A new commit that waits for a review keeps its package on the
    locked commit; a warning names it.
    """
    result = upgrade_aur(machine)
    if result.failed:
        print(
            "warning: nacre upgrade aur did not move every entry; "
            "the upgrade keeps the entries above",
            file=sys.stderr,
        )
    require_locked(machine)
    lock = read_lock(lock_path(machine))
    kept = [
        f"{name} ({lock[name]['commit'][:12]})"
        for name, entry in sorted(result.unaccepted.items())
        if name in lock and lock[name]["commit"] != entry["commit"]
    ]
    if kept:
        print(
            shown(
                f"warning: {len(kept)} AUR {'package' if len(kept) == 1 else 'packages'} "
                "keep their locked commit while the repository packages upgrade: "
                f"{', '.join(kept)}; review them with nacre upgrade aur"
            ),
            file=sys.stderr,
        )
