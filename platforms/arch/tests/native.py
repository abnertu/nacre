# pyright: standard
#!/usr/bin/env python3
"""Fake Arch commands. Only the test harness installs these executables."""

import json
import os
import shutil
import sys
from pathlib import Path

# makepkg runs in a clean environment; the fakes live in <root>/bin.
root = Path(os.environ.get("ARCH_TEST_ROOT") or Path(sys.argv[0]).parent.parent)
state_path = root / "state.json"
state = json.loads(state_path.read_text())
command = Path(sys.argv[0]).name
args = sys.argv[1:]
if command == "sudo":
    if args == ["-v"]:
        sys.exit(0)
    command, args = Path(args[0]).name, args[1:]
with (root / "commands.jsonl").open("a") as log:
    log.write(json.dumps([command, *args]) + "\n")
if state.get("fail") == [command, *args[:1]]:
    sys.exit(1)


def save():
    state_path.write_text(json.dumps(state))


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
        )
    elif adapter == "/fixture/system-adapter":
        assert phase in ("preflight", "plan", "converge", "purge", "purgecheck"), args
    else:
        assert phase in ("preflight", "plan", "converge", "purge"), args
    optional = ADAPTERS[adapter][1]
    if optional and phase != "purge" and state.get(f"{optional}_not_ready"):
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
    if args == ["--query", "noctalia"]:
        if "noctalia" not in state:
            sys.exit(1)
        print(state["noctalia"])
        sys.exit(0)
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
        if state.get("download_failure") == "always" or (
            state.get("download_failure") and not archive
        ):
            sys.exit(1)
        sys.exit(0)
    if "--sysupgrade" in args:
        if state.get("upgrade_failure"):
            sys.exit(1)
        # Repository packages only: yay installs the AUR ones.
        aur = json.loads((root / "config.json").read_text())["aur"]
        state["missing"] = [p for p in state.get("missing", []) if p in aur]
        if state.get("kernel_upgrade"):
            shutil.rmtree(root / "usr/lib/modules")
        save()
elif command == "yay":
    if "--makepkgconf" in args:
        path = Path(args[args.index("--makepkgconf") + 1])
        state["makepkg_config"] = path.read_text()
        save()
    if "--config" in args:
        state["yay_config"] = Path(args[args.index("--config") + 1]).read_text()
        save()
    if "--needed" in args:
        installed = args[args.index("--") + 1 :]
        state["missing"] = [p for p in state.get("missing", []) if p not in installed]
        save()
elif command == "makepkg":
    # Records the build directory; builds a package named by the PKGBUILD.
    state["makepkg_cwd"] = os.getcwd()
    state["makepkg_env"] = dict(os.environ)
    save()
    if state.get("build_failure"):
        sys.exit(4)
    fields = dict(
        line.split("=", 1)
        for line in Path("PKGBUILD").read_text().splitlines()
        if line.startswith(("pkgver=", "pkgrel="))
    )
    out = Path(os.environ["PKGDEST"])
    out.mkdir(parents=True, exist_ok=True)
    (out / f"noctalia-{fields['pkgver']}-{fields['pkgrel']}-x86_64.pkg.tar.zst").touch()
    (
        out / f"noctalia-debug-{fields['pkgver']}-{fields['pkgrel']}-x86_64.pkg.tar.zst"
    ).touch()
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
    assert args[0] == "--user", args
    verb, unit = [value for value in args[1:] if value != "--quiet"]
    services = state.setdefault("user_services", [])
    if verb == "is-enabled":
        sys.exit(0 if unit in services else 1)
    services.append(unit)
    save()
else:
    raise AssertionError((command, args))
