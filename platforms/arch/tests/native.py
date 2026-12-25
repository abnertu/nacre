# pyright: standard
#!/usr/bin/env python3
"""Fake Arch commands. Only the test harness installs these executables."""

import fcntl
import io
import json
import os
import shutil
import signal
import sys
import tarfile
import time
from pathlib import Path

# makepkg runs in a clean environment; the fakes live in <root>/bin.
root = Path(os.environ.get("ARCH_TEST_ROOT") or Path(sys.argv[0]).parent.parent)
state_path = root / "state.json"
state = json.loads(state_path.read_text())
command = Path(sys.argv[0]).name
args = sys.argv[1:]
# With state "sudo_password", sudo asks for a password. "timestamp" keeps
# <root>/sudo-timestamp until a fake removes it; "never" keeps none.
# Each prompt is a line of sudo-prompts, each call without -n a line of
# sudo-calls, and each -v, -n -v and build a line of sudo-validations.
timestamp = root / "sudo-timestamp"


def append(name, line):
    with (root / name).open("a") as events:
        events.write(line + "\n")


def validations():
    path = root / "sudo-validations"
    return path.read_text().splitlines() if path.exists() else []


def wait_for(done, limit=20):
    """Wait until `done()` holds or `limit` seconds pass; return whether it held."""
    end = time.monotonic() + limit
    while not done():
        if time.monotonic() > end:
            return False
        time.sleep(0.02)
    return True


def wait_for_renewals(wanted):
    """Wait for `wanted` renewals after this point; else expire the timestamp."""
    start = len(validations())

    def renewed():
        later = validations()[start:]
        return sum(line.startswith("-n -v") for line in later) >= wanted

    if wanted and not wait_for(renewed):
        timestamp.unlink(missing_ok=True)


def sudo(policy, noninteractive, validate):
    form = "-n -v" if noninteractive else "-v"
    live = policy == "timestamp" and timestamp.exists()
    first_refusal = state.get("sudo_refuse_first_refresh") and not any(
        line.startswith("-n -v") for line in validations()
    )
    if noninteractive and (not live or first_refusal):
        timestamp.unlink(missing_ok=True)
        if validate:
            append("sudo-validations", f"{form} refused")
        print("sudo: a password is required", file=sys.stderr)
        sys.exit(1)
    if not noninteractive:
        append("sudo-calls", "sudo")
    if not live:
        append("sudo-prompts", "prompt")
    if policy == "timestamp":
        written = root / f"sudo-timestamp.{os.getpid()}"
        written.touch()
        written.replace(timestamp)
    if validate:
        append("sudo-validations", f"{form} ok")


if command == "sudo":
    noninteractive = args[:1] == ["-n"]
    args = args[1:] if noninteractive else args
    if state.get("sudo_password"):
        # As sudo does, lock the timestamp. A command that saw it valid would
        # else write it again after a refusal removed it.
        with (root / "sudo-lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            sudo(state["sudo_password"], noninteractive, args == ["-v"])
    if args == ["-v"]:
        sys.exit(0)
    command, args = Path(args[0]).name, args[1:]
with (root / "commands.jsonl").open("a") as log:
    log.write(json.dumps([command, *args]) + "\n")
if state.get("fail") == [command, *args[:1]]:
    sys.exit(1)


def save():
    # A concurrent fake sudo reads the state: replace it whole.
    written = root / f"state.json.{os.getpid()}"
    written.write_text(json.dumps(state))
    written.replace(state_path)


ADAPTERS = {
    "/fixture/core-adapter": ("/fixture/core-manifest", None),
    "/fixture/system-adapter": ("/fixture/system-manifest", None),
    "/fixture/ai-adapter": ("/fixture/ai-manifest", "ai"),
    "/fixture/extension-adapter": ("/fixture/extension-manifest", "extension"),
    "/fixture/second-adapter": ("/fixture/second-manifest", "extension"),
}

if command == "python":
    adapter, manifest, phase, *rest = args
    if state.get("fail_phase") == [adapter, phase]:
        sys.exit(1)
    if phase == "forget":
        assert adapter in (
            "/fixture/core-adapter",
            "/fixture/system-adapter",
            "/fixture/ai-adapter",
        ), args
        state["forget_adapter"] = adapter
        state["forget_request"] = json.loads(Path(manifest).read_text())
        save()
        sys.exit(1 if state.get("forget_unknown") else 0)
    assert ADAPTERS[adapter][0] == manifest, args
    assert rest in ([], ["--verbose"], ["--color"], ["--verbose", "--color"]), args
    if adapter == "/fixture/core-adapter":
        assert phase in (
            "preflight",
            "plan",
            "repositories",
            "converge",
            "finish",
            "purge",
            "purgecheck",
            "extensions",
            "packages",
            "withdrawpackages",
            "patchedrecord",
            "patchedwithdraw",
            "patcheddrop",
            "aurqueue",
            "aurrecord",
        )
        markers = root / "var/lib/nix-config/arch"
        if phase == "aurqueue":
            markers.mkdir(parents=True, exist_ok=True)
            for name in state.get("aur_queue", []):
                (markers / f"aurbuild-{name}.pending").touch()
        if phase == "aurrecord":
            for marker in markers.glob("aurbuild-*.pending"):
                marker.unlink()
    elif adapter == "/fixture/system-adapter":
        assert phase in ("preflight", "plan", "converge", "purge", "purgecheck"), args
    elif adapter == "/fixture/ai-adapter":
        assert phase in (
            "preflight",
            "plan",
            "withdraw",
            "converge",
            "purge",
            "purgecheck",
        ), args
    else:
        assert phase in ("preflight", "plan", "converge", "purge"), args
    optional = ADAPTERS[adapter][1]
    if (
        optional
        and phase not in ("purge", "purgecheck")
        and state.get(f"{optional}_not_ready")
    ):
        sys.exit(20)
    if (
        optional == "extension"
        and phase == "purge"
        and state.get("extension_not_ready")
    ):
        sys.exit(20)
    if optional and phase == "converge" and state.get(f"{optional}_converge_not_ready"):
        sys.exit(20)
elif command == "id":
    print(
        state.get("user", "tester")
        if "--name" in args
        else " ".join(state["groups"])
        if "-nG" in args
        else "1000"
    )
elif command == "pacman-conf":
    if args[:2] == ["--repo", "multilib"]:
        sys.exit(1 if state.get("no_multilib") else 0)
    if not args:
        print("[options]\nDBPath = /var/lib/pacman/\n[core]")
        print("CacheServer = https://mirror.example/core/os/x86_64")
        print("Server = https://archive.example/repos/2026/12/01/core/os/x86_64")
        sys.exit(0)
    print("https://repo.example")
elif command == "pacman":
    if args == ["--query", "nix"]:
        print(state.get("nix", "nix 2.36.0-1"))
        sys.exit(0)
    if args == ["--query", "noctalia"]:
        if "noctalia" not in state:
            sys.exit(1)
        print(state["noctalia"])
        sys.exit(0)
    if args[:2] == ["--upgrade", "--noconfirm"] and "noctalia" not in args[2]:
        # AUR builds: NAME-PKGVER-PKGREL-ARCH.pkg.tar.zst
        for path in args[2:]:
            name = Path(path).name.rsplit("-", 3)[0]
            state["missing"] = [p for p in state.get("missing", []) if p != name]
        save()
        sys.exit(0)
    if args[:2] == ["-T", "--"]:
        unsatisfied = [
            name for name in args[2:] if name in state.get("unsatisfied", [])
        ]
        print("\n".join(unsatisfied))
        sys.exit(127 if unsatisfied else 0)
    if args[:2] == ["--upgrade", "--noconfirm"]:
        package = Path(args[2]).name
        state["noctalia"] = "noctalia " + package.removeprefix(
            "noctalia-"
        ).removesuffix("-x86_64.pkg.tar.zst")
        marker = root / "usr/share/noctalia/nacre-source"
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(state.get("build_marker", "") + "\n")
        save()
        sys.exit(0)
    if args == ["--sync", "--noconfirm", "noctalia"]:
        state["noctalia"] = "noctalia 5.6.0-2"
        (root / "usr/share/noctalia/nacre-source").unlink(missing_ok=True)
        state.pop("noctalia_broken", None)
        save()
        sys.exit(0)
    if args == ["--query", "--quiet"]:
        config = json.loads((root / "config.json").read_text())
        declared = config["pacman"] + config["lizardbyte"] + config["aur"]
        print("\n".join(p for p in declared if p not in state.get("missing", [])))
        sys.exit(0)
    if "--print" in args:
        if state.get("resolve_conflict"):
            print(":: installing glibc breaks dependency required by lib32-glibc")
            print("error: failed to prepare transaction", file=sys.stderr)
            sys.exit(1)
        sys.exit(0)
    if "--downloadonly" in args:
        archive = "--config" in args
        if archive:
            config = Path(args[args.index("--config") + 1]).read_text()
            state["retry_config"] = config
            save()
        if state.get("download_signal"):
            os.kill(os.getpid(), signal.SIGTERM)
        if state.get("download_failures"):
            # Fail this many download runs, from the mirrors or the archive.
            state["download_failures"] -= 1
            save()
            sys.exit(1)
        if state.get("download_failure") == "always" or (
            state.get("download_failure") and not archive
        ):
            sys.exit(1)
        sys.exit(0)
    if "--sysupgrade" in args:
        if state.get("transaction_waits_for_refusal"):
            wait_for(lambda: "-n -v refused" in validations())
        # Without the renewals the transaction saw, its timestamp expires.
        wait_for_renewals(state.get("transaction_waits_for_refreshes", 0))
        if state.get("upgrade_failure"):
            sys.exit(1)
        # Repository packages only: arch-switch builds the AUR ones.
        aur = json.loads((root / "config.json").read_text())["aur"]
        state["missing"] = [p for p in state.get("missing", []) if p in aur]
        if "nix_upgrade" in state:
            state["nix"] = f"nix {state['nix_upgrade']}"
        if state.get("kernel_upgrade"):
            shutil.rmtree(root / "usr/lib/modules")
        save()
elif command == "git":
    # The AUR: state "aur" maps each commit to its .SRCINFO text and its
    # pkgnames; "aur_absent" and "mirror_absent" list commits a server lacks.
    _, clone, verb, *rest = args
    commits = state.get("aur", {})
    fetched = state.setdefault("fetched", [])
    if verb == "cat-file":
        sys.exit(0 if rest[1].removesuffix("^{commit}") in fetched else 1)
    elif verb == "init":
        pass
    elif verb == "fetch":
        url, commit = rest[-2], rest[-1]
        absent = state.get("mirror_absent" if "github.com" in url else "aur_absent", [])
        if commit not in commits or commit in absent:
            print(f"fatal: no commit {commit} at {url}", file=sys.stderr)
            sys.exit(128)
        fetched.append(commit)
        save()
    elif verb == "show":
        print(commits[rest[0].removesuffix(":.SRCINFO")]["srcinfo"], end="")
    elif verb == "archive":
        output = rest[0].removeprefix("--output=")
        commit = commits[rest[1]]
        pkgbuild = (
            f"pkgname=({' '.join(commit['names'])})\n"
            f"pkgver={commit['version'].split('-')[0]}\n"
            f"pkgrel={commit['version'].split('-')[1]}\n"
        ).encode()
        with tarfile.open(output, "w") as tar:
            for path, content in (
                ("PKGBUILD", pkgbuild),
                (".SRCINFO", commit["srcinfo"].encode()),
            ):
                info = tarfile.TarInfo(path)
                info.size = len(content)
                tar.addfile(info, io.BytesIO(content))
    else:
        raise AssertionError(args)
elif command == "makepkg" and "--printsrcinfo" in args:
    # Prints the committed .SRCINFO, or the state's override; builds nothing.
    if state.get("printsrcinfo_failure"):
        print("partial output")
        print("==> ERROR: fixture failure", file=sys.stderr)
        sys.exit(1)
    print(state.get("printsrcinfo") or Path(".SRCINFO").read_text(), end="")
elif command == "makepkg":
    if state.get("sudo_password"):
        append("sudo-validations", "build")
        # Without the renewals the build saw, its timestamp expires.
        wait_for_renewals(state.get("build_waits_for_refreshes", 0))
        time.sleep(state.get("build_seconds", 0))
    # Records the build directory; builds each package that the PKGBUILD names.
    state["makepkg_cwd"] = os.getcwd()
    state["makepkg_env"] = dict(os.environ)
    if "--config" in args:
        state["makepkg_config"] = Path(args[args.index("--config") + 1]).read_text()
    # Records the AUR source cache, then downloads into it.
    sources = os.environ.get("NACRE_SRCDEST")
    state["makepkg_sources"] = sorted(os.listdir(sources)) if sources else None
    if sources:
        (Path(sources) / "source.tar").touch()
    save()
    fields = dict(
        line.split("=", 1)
        for line in Path("PKGBUILD").read_text().splitlines()
        if line.startswith(("pkgname=", "pkgver=", "pkgrel="))
    )
    names = fields["pkgname"].strip("()").split()
    if state.get("build_failure") or set(names) & set(state.get("build_failures", [])):
        sys.exit(4)
    out = Path(os.environ["PKGDEST"])
    out.mkdir(parents=True, exist_ok=True)
    for name in names:
        version = f"{fields['pkgver']}-{fields['pkgrel']}"
        (out / f"{name}-{version}-x86_64.pkg.tar.zst").touch()
        (out / f"{name}-debug-{version}-x86_64.pkg.tar.zst").touch()
elif command == "noctalia":
    sys.exit(1 if state.get("noctalia_broken") else 0)
elif command == "curl":
    pass
elif command == "bsdtar":
    # The LizardByte database: one NAME-VERSION/desc entry for each package.
    names = state.get("lizardbyte_names", ["sunshine"])
    if args[0] == "-tf":
        print("\n".join(f"{name}-1-1/desc" for name in names))
    else:
        assert args[0] == "-xOf" and args[2:] == ["*/desc"], args
        print("".join(f"%NAME%\n{name}\n\n%VERSION%\n1-1\n\n" for name in names))
elif command == "systemctl":
    # The only system unit that arch-switch itself restarts.
    if args == ["try-restart", "nix-daemon.service"]:
        sys.exit(0)
    assert args[0] == "--user", args
    verb, unit = [value for value in args[1:] if value != "--quiet"]
    services = state.setdefault("user_services", [])
    if verb == "is-enabled":
        sys.exit(0 if unit in services else 1)
    services.append(unit)
    save()
else:
    raise AssertionError((command, args))
