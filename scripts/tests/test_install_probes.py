# pyright: standard
"""Evaluate machine flakes that the packaged installer generates from fixtures."""

import argparse
import json
import os
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path


def command(path, body):
    path.write_text(f"#!{shutil.which('bash')}\n{body}\n")
    path.chmod(0o755)


def cpio_member(name, mode, contents):
    filename = name.encode() + b"\0"
    fields = (1, mode, 0, 0, 1, 0, len(contents), 0, 0, 0, 0, len(filename), 0)
    header = b"070701" + "".join(f"{field:08x}" for field in fields).encode() + filename
    return header + bytes(-len(header) % 4) + contents + bytes(-len(contents) % 4)


def prepare(fixture, cpu, gpu, image):
    root = fixture / "target"
    boot = root / "boot"
    boot.mkdir(parents=True)
    (root / "proc").mkdir()
    (root / "proc/cpuinfo").write_text(f"vendor_id\t: {cpu}\n")
    (root / "usr/share/i18n").mkdir(parents=True)
    (root / "usr/share/i18n/SUPPORTED").write_text("en_US.UTF-8 UTF-8\n")
    device = root / "sys/bus/pci/devices/0000:03:00.0"
    device.mkdir(parents=True)
    (device / "class").write_text("0x030000\n")
    (device / "vendor").write_text(f"{gpu}\n")
    if image:
        (boot / "initramfs-linux.img").write_bytes(
            cpio_member("init", 0o120777, b"bin/fixture-init")
            + cpio_member("bin/fixture-init", 0o100755, b"#!/bin/sh\n")
            + cpio_member("TRAILER!!!", 0, b"")
        )
    for name, mode in (("directory-init", 0o40755), ("unusable-init", 0o100644)):
        (boot / f"initramfs-{name}.img").write_bytes(
            cpio_member("init", mode, b"") + cpio_member("TRAILER!!!", 0, b"")
        )
    (boot / "initramfs-damaged.img").write_text("not a boot archive")
    (boot / "initramfs-linux-fallback.img").write_text("fallback image")
    (boot / "initramfs-empty.img").touch()
    (boot / "initramfs-directory.img").mkdir()
    live = fixture / "live-image"
    live.write_text("foreign image")
    (boot / "initramfs-live.img").symlink_to(live)

    native = fixture / "bin"
    native.mkdir()
    if shutil.which("lsinitcpio") is None:
        command(
            native / "lsinitcpio",
            '[[ "$1 $2 $3" == "--cpio --nocolor --verbose" && -s "$4" ]] || exit 1\n'
            'case "${4##*/}" in\n'
            '  initramfs-linux.img) printf "%s\\n" "lrwxrwxrwx 1 root root 16 Jan 1 1970 init -> bin/fixture-init" '
            '"-rwxr-xr-x 1 root root 10 Jan 1 1970 bin/fixture-init" ;;\n'
            '  initramfs-directory-init.img) echo "drwxr-xr-x 1 root root 0 Jan 1 1970 init" ;;\n'
            '  initramfs-unusable-init.img) echo "-rw-r--r-- 1 root root 0 Jan 1 1970 init" ;;\n'
            "  *) exit 1 ;;\n"
            "esac",
        )
    command(
        native / "getent",
        'case "$*" in\n'
        '  "passwd fixture") echo fixture:x:1000:1000:Fixture:/home/fixture:/bin/bash ;;\n'
        '  "group wheel") echo wheel:x:998:fixture ;;\n'
        "  *) exit 2 ;;\n"
        "esac",
    )
    controller = (
        "Advanced Micro Devices, Inc. [AMD/ATI]" if gpu == "0x1002" else "Fixture"
    )
    command(native / "lspci", f"echo '03:00.0 VGA compatible controller: {controller}'")
    command(native / "timedatectl", "echo UTC")
    artifact = fixture / "artifact"
    (artifact / "bin").mkdir(parents=True)
    command(artifact / "bin/deployment", '[[ "$*" == --plan ]]')
    # The package manifest declares no AUR package, so install locks none.
    command(
        native / "nix",
        f"[[ $1 == eval ]] && exec echo '[]'; printf '%s\\n' {shlex.quote(str(artifact))}",
    )
    home = fixture / "home"
    home.mkdir()
    return {
        "HOME": str(home),
        "LANG": "en_US.UTF-8",
        "NACRE_INSTALL_ROOT": str(root),
        "NACRE_TEST_REVISION": "@fixture",
        "NO_COLOR": "1",
        "PATH": f"{native}:{os.environ['PATH']}",
        "USER": "fixture",
    }


def install(nacre, fixture, *, cpu, gpu, image=True):
    machine = fixture / "machine"
    result = subprocess.run(
        [nacre, "--dir", str(machine), "install", "--hostname", "fixture"],
        env=prepare(fixture, cpu, gpu, image),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=30,
    )
    return machine, result


def build_installer(repo):
    source = f"git+{repo.as_uri()}"
    store = subprocess.check_output(
        ["nix", "build", "--no-link", "--print-out-paths", f"{source}#nacre"],
        text=True,
    ).strip()
    return source, str(Path(store) / "bin/nacre")


def verify_install(source, nacre, root):
    for cpu, gpu, graphics, microcode in (
        ("GenuineIntel", "0x1002", "amd", "intel-ucode"),
        ("AuthenticAMD", "0xffff", "generic", "amd-ucode"),
        ("Unknown", "0xffff", "generic", None),
    ):
        machine, result = install(nacre, root / cpu, cpu=cpu, gpu=gpu)
        assert result.returncode == 0, result.stderr
        policy = json.loads(
            subprocess.check_output(
                [
                    "nix",
                    "eval",
                    "--json",
                    "--no-write-lock-file",
                    "--override-input",
                    "nacre",
                    source,
                    f"{machine}#lib.configuration",
                    "--apply",
                    "c: { inherit (c.hardware) graphics; inherit (c.hardware.initramfs) images; inherit (c.arch) pacman; }",
                ],
                text=True,
            )
        )
        assert policy["graphics"] == graphics, (cpu, policy["graphics"])
        selected = {name for name in policy["pacman"] if name.endswith("-ucode")}
        assert selected == ({microcode} if microcode else set()), (cpu, selected)
        assert policy["images"] == ["/boot/initramfs-linux.img"], policy["images"]

    machine, result = install(
        nacre, root / "missing", cpu="GenuineIntel", gpu="0x1002", image=False
    )
    assert result.returncode != 0 and "initramfs" in result.stderr, result.stderr
    assert not machine.exists()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    source, nacre = build_installer(parser.parse_args().repo.resolve())
    with tempfile.TemporaryDirectory() as temporary:
        verify_install(source, nacre, Path(temporary))
