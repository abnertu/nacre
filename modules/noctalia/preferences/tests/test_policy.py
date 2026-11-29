# pyright: standard
"""Exercise the static preferences builder with synthetic TOML inputs."""

import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

BUILDER = sys.argv.pop()


class PolicyTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.generated = self.root / "generated.toml"

    def build(self, defaults, snapshot):
        baseline = self.root / "defaults.toml"
        override = self.root / "snapshot.toml"
        baseline.write_text(defaults)
        override.write_text(snapshot)
        return subprocess.run(
            [sys.executable, BUILDER, baseline, self.generated, override],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_merge_keeps_siblings_and_replaces_lists(self):
        result = self.build(
            '[bar.default]\nposition = "top"\nwidgets = ["clock", "battery"]\n',
            '[bar.default]\nwidgets = ["workspaces"]\n',
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            tomllib.loads(self.generated.read_text()),
            {"bar": {"default": {"position": "top", "widgets": ["workspaces"]}}},
        )

    def test_invalid_and_unreviewed_toml_never_reach_the_output_or_diagnostics(self):
        for text in (
            '[theme]\nmode = "synthetic-private-marker\n',
            '[storage]\nkey_file = "synthetic-private-marker"\n',
            '[include]\nfiles = ["synthetic-private-marker"]\n',
            '[theme]\nhook = "synthetic-private-marker"\n',
            '[theme]\npassword = "synthetic-private-marker"\n',
            "[theme]\nhook = []\n",
            '[theme]\npassword = ""\n',
        ):
            with self.subTest(section=text.splitlines()[0]):
                result = self.build("", text)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(self.generated.exists())
                self.assertNotIn(
                    "synthetic-private-marker", result.stdout + result.stderr
                )


if __name__ == "__main__":
    unittest.main()
