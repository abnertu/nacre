# pyright: standard
"""Run the development recipes with fake Nix: the log format follows the terminal,
and `check` builds every check group even after one fails."""

import errno
import json
import os
import pty
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SOURCE = Path(sys.argv.pop()).resolve()
FAKE = r"""
import json
import os
from pathlib import Path
import sys

name = Path(sys.argv[0]).name
args = sys.argv[1:]
with open(os.environ["CLI_TEST_LOG"], "a") as log:
    log.write(json.dumps({"command": name, "args": args}) + "\n")
if args[:1] == ["eval"]:
    print(os.environ.get("CLI_TEST_GROUPS", "{}"))
    raise SystemExit(0)
print("fixture stdout")
print("fixture stderr", file=sys.stderr)
failing = os.environ.get("CLI_TEST_FAIL")
if failing and any(arg.endswith("." + failing) for arg in args):
    raise SystemExit(1)
raise SystemExit(int(os.environ.get("CLI_TEST_EXIT", "0")))
"""


class RecipeTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="cli fixtures ")
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.project = self.root / "project with spaces"
        (self.project / "lib/cli").mkdir(parents=True)
        # The Nix sandbox has no /usr/bin/env; keep each recipe intact while
        # selecting the same Bash interpreter from the isolated test PATH.
        (self.project / "Justfile").write_text(
            (SOURCE / "Justfile")
            .read_text()
            .replace("#!/usr/bin/env bash", f"#!{shutil.which('bash')}")
        )
        shutil.copyfile(SOURCE / "lib/cli/nix.sh", self.project / "lib/cli/nix.sh")
        self.bin = self.root / "bin"
        self.bin.mkdir()
        path = self.bin / "nix"
        path.write_text(f"#!{sys.executable}\n" + FAKE)
        path.chmod(0o755)
        self.log = self.root / "commands.jsonl"

    def invoke(self, *args, terminal=False, environment=None):
        self.log.write_text("")
        env = {
            "PATH": f"{self.bin}:{os.environ['PATH']}",
            "TERM": "xterm-256color",
            "CLI_TEST_LOG": str(self.log),
        } | (environment or {})
        command = ["just", "--justfile", str(self.project / "Justfile"), *args]
        if not terminal:
            return subprocess.run(command, env=env, capture_output=True, text=True)
        master, slave = pty.openpty()
        try:
            process = subprocess.Popen(
                command, env=env, stdout=subprocess.PIPE, stderr=slave
            )
            os.close(slave)
            slave = -1
            stdout, _ = process.communicate(timeout=15)
            chunks = []
            while True:
                try:
                    chunk = os.read(master, 4096)
                except OSError as error:
                    if error.errno == errno.EIO:
                        break
                    raise
                if not chunk:
                    break
                chunks.append(chunk)
            return subprocess.CompletedProcess(
                command, process.returncode, stdout.decode(), b"".join(chunks).decode()
            )
        finally:
            os.close(master)
            if slave >= 0:
                os.close(slave)

    def calls(self, name="nix"):
        return [
            call
            for line in self.log.read_text().splitlines()
            if (call := json.loads(line))["command"] == name
        ]

    def test_terminal_log_format_and_plain_modes(self):
        for environment, expected in (
            ({}, "bar-with-logs"),
            ({"NO_COLOR": ""}, "raw"),
            ({"CI": "true"}, "raw"),
            ({"TERM": "dumb"}, "raw"),
        ):
            with self.subTest(environment=environment):
                result = self.invoke("build", terminal=True, environment=environment)
                self.assertEqual(result.returncode, 0, result.stderr)
                argv = self.calls()[0]["args"]
                self.assertEqual(argv[argv.index("--log-format") + 1], expected)

    def test_check_builds_each_group_and_fails_after_a_failed_group(self):
        groups = {"vm": ["vm-a", "vm-b"], "package": ["pkg"], "other": ["o-1", "o-2"]}
        result = self.invoke(
            "check",
            environment={"CLI_TEST_GROUPS": json.dumps(groups), "CLI_TEST_FAIL": "pkg"},
        )
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        built = [
            sorted(arg.rsplit(".", 1)[1] for arg in call["args"] if "#checks." in arg)
            for call in self.calls()
            if call["args"][:1] != ["eval"]
        ]
        self.assertEqual(
            sorted(built), [["o-1", "o-2"], ["pkg"], ["vm-a"], ["vm-b"]], result.stderr
        )

    def test_check_fails_without_building_on_a_missing_or_empty_group(self):
        for groups in (
            {"vm": ["vm-a"], "package": ["pkg"]},
            {"vm": ["vm-a"], "package": [], "other": ["o-1"]},
        ):
            with self.subTest(groups=groups):
                result = self.invoke(
                    "check", environment={"CLI_TEST_GROUPS": json.dumps(groups)}
                )
                self.assertNotEqual(result.returncode, 0, result.stderr)
                self.assertEqual(
                    [c for c in self.calls() if c["args"][:1] != ["eval"]], []
                )


if __name__ == "__main__":
    unittest.main()
