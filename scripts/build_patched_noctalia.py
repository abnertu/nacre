"""Build the patched Noctalia package as `nacre upgrade system` does, in an Arch container.

The container runs makepkg on the rendered PKGBUILD with the rendered
makepkg.conf, with ccache added for repeated CI builds. It installs the
package and runs `noctalia --version`. A failed build or check fails the run.
"""

import argparse
import subprocess
import sys
from pathlib import Path

IMAGE = "docker.io/archlinux/archlinux:latest"
NAME = "nacre-patched-noctalia"
BUILDER = "builder"
# The fixture machine enables the desktop and the patch.
BUILD = "#lib.configuration.desktop.noctalia.build.pkgbuild"
CONTEXT = "p: builtins.head (builtins.attrNames (builtins.getContext p))"
# The production configuration, with only the compiler cache added.
CCACHE_CONF = """\
source /pkgbuild/makepkg.conf
BUILDENV=(!distcc color ccache check !sign)
"""
PREPARE = f"""\
set -euo pipefail
pacman -Syu --noconfirm --needed base-devel ccache sudo
useradd --create-home {BUILDER}
printf '%s\\n' '{BUILDER} ALL=(ALL) NOPASSWD: ALL' > /etc/sudoers.d/{BUILDER}
install -d -o {BUILDER} /build
# The builder writes the compiler cache; the host user owns it again after.
chown -R {BUILDER} /ccache
cp -r /pkgbuild/. /build/
chown -R {BUILDER} /build
"""
BUILD_COMMAND = """\
set -euo pipefail
cd /build
export CCACHE_DIR=/ccache
makepkg --config /build/makepkg-ccache.conf --syncdeps --check --cleanbuild --noconfirm
ccache --show-stats
"""
INSTALL = """\
set -euo pipefail
pacman --upgrade --noconfirm /build/noctalia-*.pkg.tar.zst
pacman -Q noctalia
noctalia --version
"""


def run(*command: str) -> str:
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout


def podman(*command: str) -> None:
    subprocess.run(["podman", *command], check=True)


def pkgbuild(repo: Path) -> Path:
    """The rendered PKGBUILD directory, built from the fixture's derivation."""
    derivation = run(
        "nix", "eval", "--raw", f"{repo}{BUILD}", "--apply", CONTEXT
    ).strip()
    return Path(
        run(
            "nix", "build", "--no-link", "--print-out-paths", f"{derivation}^out"
        ).strip()
    )


def build(repo: Path, ccache: Path) -> None:
    directory = pkgbuild(repo)
    ccache.mkdir(parents=True, exist_ok=True)
    work = ccache.parent / "nacre-patched-noctalia-conf"
    work.mkdir(exist_ok=True)
    (work / "makepkg-ccache.conf").write_text(CCACHE_CONF)
    subprocess.run(["podman", "rm", "-f", NAME], check=False, capture_output=True)
    podman(
        "run", "--detach", "--name", NAME,
        "--volume", "/nix/store:/nix/store:ro",
        "--volume", f"{directory}:/pkgbuild:ro",
        "--volume", f"{ccache}:/ccache:U",
        "--volume", f"{work}/makepkg-ccache.conf:/makepkg-ccache.conf:ro",
        IMAGE, "sleep", "infinity",
    )  # fmt: skip
    try:
        podman(
            "exec", NAME, "bash", "-c", PREPARE + "cp /makepkg-ccache.conf /build/\n"
        )
        podman("exec", "-u", BUILDER, NAME, "bash", "-c", BUILD_COMMAND)
        podman("exec", NAME, "bash", "-c", INSTALL)
    finally:
        subprocess.run(
            ["podman", "exec", NAME, "chown", "-R", "root:root", "/ccache"],
            check=False,
            capture_output=True,
        )
        subprocess.run(["podman", "rm", "-f", NAME], check=False, capture_output=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path())
    parser.add_argument("--ccache", type=Path, required=True)
    args = parser.parse_args()
    try:
        build(args.repo.resolve(), args.ccache.resolve())
    except subprocess.CalledProcessError as error:
        print(f"build-patched-noctalia: {error}", file=sys.stderr)
        return error.returncode or 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
