"""Build the patched Noctalia package as `nacre upgrade system` does, in an Arch container.

The container installs the Arch packages that `nacre upgrade system`
installs before the build: the `noctalia-build` inventory and the repository
`noctalia`, which brings the runtime dependencies. makepkg then runs without
--syncdeps, so a dependency that a machine would lack fails the run. The rendered makepkg.conf gains only ccache. The run installs the
package and runs `noctalia --version`. A failed build or check fails the run.
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

import arch_pin

NAME = "nacre-patched-noctalia"
BUILDER = "builder"
# The fixture machine enables the desktop and the patch.
PATCHED = "#lib.configuration.arch.patched"
RESOLVED = "#lib.configuration.resolvedPackages"
# The filter of lib.configuration.arch.pacman, for the owners whose packages a
# machine has before the patched build.
SELECT = """ps: map (p: p.arch.name) (builtins.filter (p:
  p.install && !p.home && p.arch.manager == "pacman"
  && builtins.any (o: builtins.elem o [ "noctalia-build" "noctalia" ]) p.owners
) (builtins.attrValues ps))"""
# The derivation of the noctalia entry's PKGBUILD directory.
CONTEXT = """ps: builtins.head (builtins.attrNames (builtins.getContext
  (builtins.head (builtins.filter (p: p.name == "noctalia") ps)).pkgbuild))"""
# The production configuration, with only the compiler cache turned on.
CCACHE_CONF = """\
source /pkgbuild/makepkg.conf
BUILDENV=("${BUILDENV[@]/#!ccache/ccache}")
[[ " ${BUILDENV[*]} " == *" ccache "* ]] || BUILDENV+=(ccache)
"""
PREPARE = f"""\
set -euo pipefail
printf '%s' "$MIRRORLIST" > /etc/pacman.d/mirrorlist
# shellcheck disable=SC2086 # word splitting is the point
pacman -Syu --noconfirm --needed ccache sudo $PACKAGES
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
makepkg --config /build/makepkg-ccache.conf --check --cleanbuild --noconfirm
ccache --show-stats
"""
INSTALL = """\
set -euo pipefail
pacman --upgrade --noconfirm /build/noctalia-*.pkg.tar.zst
pacman -Q noctalia
noctalia --version
"""


def run(*command: str) -> str:
    """Return stdout; stderr reaches the terminal, so a failure shows its cause."""
    return subprocess.run(command, check=True, stdout=subprocess.PIPE, text=True).stdout


def podman(*command: str) -> None:
    subprocess.run(["podman", *command], check=True)


def pkgbuild(repo: Path) -> Path:
    """The rendered PKGBUILD directory, built from the fixture's derivation."""
    derivation = run(
        "nix", "eval", "--raw", f"{repo}{PATCHED}", "--apply", CONTEXT
    ).strip()
    return Path(
        run(
            "nix", "build", "--no-link", "--print-out-paths", f"{derivation}^out"
        ).strip()
    )


def inventory(repo: Path) -> str:
    """The resolved Arch names that a machine installs before the build."""
    names = run("nix", "eval", "--json", f"{repo}{RESOLVED}", "--apply", SELECT)
    return " ".join(json.loads(names))


def build(repo: Path, ccache: Path) -> None:
    directory = pkgbuild(repo)
    packages = inventory(repo)
    # checks/arch.json locks the image and the archive date of its packages.
    lock = arch_pin.load()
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
        lock["image"], "sleep", "infinity",
    )  # fmt: skip
    try:
        podman(
            "exec",
            "--env",
            f"PACKAGES={packages}",
            "--env",
            f"MIRRORLIST={arch_pin.mirrorlist(lock)}",
            NAME,
            "bash",
            "-c",
            PREPARE + "cp /makepkg-ccache.conf /build/\n",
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
