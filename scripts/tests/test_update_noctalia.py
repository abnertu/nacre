# pyright: standard
"""Run update_noctalia.py on a small source, with a fake nix and local release files."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(sys.argv.pop(1))

PKGBUILD = """\
# Packaged as {version}
pkgver={version}
pkgrel={release}
depends=({depends})
sha256sums=('sum of {version}')
"""
FAKE_NIX = """\
#!/bin/sh
[ "$*" = "flake prefetch --json github:noctalia-dev/noctalia/v5.10.0" ] || exit 9
printf '{"hash": "sha256-new", "storePath": "%s"}' "$FAKE_SOURCE"
"""


def lines(*changed: str) -> str:
    """A file whose lines are far enough apart for separate hunks."""
    names = {name.lower(): name for name in changed}
    return "".join(
        f"{names.get(word, word)}\n" + "".join(f"{word}{n}\n" for n in range(8))
        for word in ("alpha", "beta", "gamma")
    )


class UpdateNoctaliaTest(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.module = self.root / "repo/modules/noctalia"
        self.module.mkdir(parents=True)
        (self.root / "bin").mkdir()
        nix = self.root / "bin/nix"
        nix.write_text(FAKE_NIX)
        nix.chmod(0o755)
        # The series: Alpha first, then Beta on top of it.
        self.patch("alpha.patch", lines(), lines("ALPHA"))
        self.patch("beta.patch", lines("ALPHA"), lines("ALPHA", "BETA"))
        # The digest of the pinned release, from the message that reports it.
        self.pin("5.8.0")
        self.arch("5.9.0")
        message = self.run_script().stderr
        self.assertIn("Arch changed the PKGBUILD", message)
        self.pin("5.9.0", packaging=message.split()[-1])
        self.arch("5.10.0", release="2")
        self.source(lines())

    def patch(self, name: str, old: str, new: str) -> None:
        for side, text in (("a", old), ("b", new)):
            (self.root / side).mkdir(exist_ok=True)
            (self.root / side / "file").write_text(text)
        diff = subprocess.run(
            ["diff", "-u", "a/file", "b/file"],
            cwd=self.root,
            stdout=subprocess.PIPE,
            text=True,
            check=False,
        )
        (self.module / name).write_text(diff.stdout)

    def pin(self, version: str, packaging: str = "unknown") -> None:
        (self.module / "source.json").write_text(
            json.dumps(
                {
                    "version": version,
                    "hash": "sha256-old",
                    "archRelease": "1",
                    "archPackaging": packaging,
                    "patchRevision": 3,
                    "patches": ["alpha.patch", "beta.patch"],
                }
            )
        )

    def arch(self, version: str, release: str = "1", depends: str = "bash") -> None:
        (self.root / "arch.json").write_text(
            json.dumps({"pkgver": version, "pkgrel": release})
        )
        directory = self.root / f"packaging/{version}-{release}"
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "PKGBUILD").write_text(
            PKGBUILD.format(version=version, release=release, depends=depends)
        )

    def source(self, text: str) -> None:
        (self.root / "source").mkdir(exist_ok=True)
        (self.root / "source/file").write_text(text)

    def run_script(self) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                SCRIPT,
                f"--repo={self.root}/repo",
                f"--arch-url=file://{self.root}/arch.json",
                f"--packaging-url=file://{self.root}/packaging",
            ],
            env={
                **os.environ,
                "PATH": f"{self.root}/bin:{os.environ['PATH']}",
                "FAKE_SOURCE": f"{self.root}/source",
            },
            capture_output=True,
            text=True,
            check=False,
        )

    def state(self) -> dict[str, str]:
        return {path.name: path.read_text() for path in self.module.iterdir()}

    def assert_refused(self, cause: str) -> None:
        before = self.state()
        result = self.run_script()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(cause, result.stderr)
        self.assertEqual(self.state(), before)

    def test_new_release_moves_the_pin_and_drops_a_merged_patch(self) -> None:
        self.source(lines("ALPHA"))
        result = self.run_script()
        self.assertEqual((result.returncode, result.stdout), (0, "5.10.0-2\n"))
        pin = json.loads((self.module / "source.json").read_text())
        self.assertEqual(
            (pin["version"], pin["hash"], pin["archRelease"], pin["patchRevision"]),
            ("5.10.0", "sha256-new", "2", 1),
        )
        self.assertEqual(pin["patches"], ["beta.patch"])
        self.assertEqual(set(self.state()), {"source.json", "beta.patch"})

    def test_patch_that_needs_fuzz_stops_the_update(self) -> None:
        self.source(lines().replace("alpha5\n", "changed\n"))
        self.assert_refused("beta.patch does not apply")

    def test_changed_arch_packaging_stops_the_update(self) -> None:
        self.arch("5.10.0", release="2", depends="bash cairo")
        self.assert_refused("Arch changed the PKGBUILD")


if __name__ == "__main__":
    unittest.main()
