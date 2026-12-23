# pyright: standard
"""Land updates in a real local Git remote, with a fake gh."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(sys.argv.pop(1))
FAKE_GH = Path(__file__).with_name("fake_gh.py")


class LandUpdateTest(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / "bin").mkdir()
        gh = self.root / "bin/gh"
        gh.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{FAKE_GH}" "$@"\n')
        gh.chmod(0o755)
        self.state = self.root / "state.json"
        self.environment = {
            "PATH": f"{self.root}/bin:{os.environ['PATH']}",
            "HOME": str(self.root),
            "FAKE_GH": str(self.state),
            **{
                f"GIT_{role}_{key}": value
                for role in ("AUTHOR", "COMMITTER")
                for key, value in (("NAME", "bot"), ("EMAIL", "bot@example.invalid"))
            },
        }
        self.remote = self.root / "remote.git"
        self.work = self.root / "work"
        self.git("init", "--quiet", "--bare", "--initial-branch=main", self.remote)
        self.git("clone", "--quiet", self.remote, self.work)
        self.git("switch", "--quiet", "--create", "main", cwd=self.work)
        self.commit("pin", "old\n")
        self.git("push", "--quiet", "origin", "main", cwd=self.work)
        self.base = self.main()
        self.update = self.commit("pin", "new\n")
        self.github()

    def git(self, *command, cwd=None) -> str:
        return subprocess.run(
            ["git", *map(str, command)],
            cwd=cwd,
            env=self.environment,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    def commit(self, file: str, text: str) -> str:
        (self.work / file).write_text(text)
        self.git("add", "--all", cwd=self.work)
        self.git("commit", "--quiet", "--message", f"{file}: {text}", cwd=self.work)
        return self.git("rev-parse", "HEAD", cwd=self.work)

    def main(self) -> str:
        return self.git("rev-parse", "main", cwd=self.remote)

    def github(self, **scenario) -> None:
        # The report of another update, which no landing of this one may touch.
        other = {"number": 1, "state": "open", "title": "Automatic update failed: X"}
        other["body"] = "no patch applies"
        state = {
            "remote": str(self.remote),
            "runs": [],
            "issues": [other | {"comments": []}],
            "reruns": 0,
            "results": {},
            "missing": [],
            "hangs": [],
            "move": [],
            "read": [],
        }
        self.state.write_text(json.dumps(state | scenario))

    def script(self, *arguments: str, event: str = "workflow_dispatch") -> int:
        return subprocess.run(
            [sys.executable, SCRIPT, "Demo", *arguments],
            cwd=self.work,
            env=self.environment | {"GITHUB_EVENT_NAME": event},
            capture_output=True,
            check=False,
        ).returncode

    def land(self, deadline: float = 60, **options: str) -> int:
        return self.script(
            *("land", "--target=main", "--branch=automation/demo", "--once=pin"),
            *(f"--deadline={deadline}", "--poll=0"),
            **options,
        )

    def result(self) -> dict:
        return json.loads(self.state.read_text())

    def issues(self) -> list[dict]:
        """The issues of this update."""
        other, *issues = self.result()["issues"]
        self.assertEqual((other["state"], other["comments"]), ("open", []))
        return issues

    def assert_refused(self, reason: str, deadline: float = 60) -> None:
        """The issue names the reason and the branch, which keeps the update."""
        self.assertEqual(self.land(deadline), 1)
        (issue,) = self.issues()
        self.assertEqual(issue["state"], "open")
        self.assertIn(reason, issue["body"])
        self.assertIn("automation/demo", issue["body"])
        self.git("rev-parse", "--verify", "automation/demo", cwd=self.remote)

    def test_successful_runs_land_the_tested_commit(self) -> None:
        self.assertEqual(self.land(), 0)
        self.assertEqual(self.main(), self.update)

    def test_a_failed_run_gets_one_more_attempt(self) -> None:
        self.github(results={"validate.yml": ["failure", "success"]})
        self.assertEqual(self.land(), 0)
        self.assertEqual(self.main(), self.update)
        self.assertEqual(self.result()["reruns"], 1)

    def test_a_second_failure_opens_one_issue_until_the_update_lands(self) -> None:
        self.github(results={"validate.yml": ["failure", "failure"]})
        self.assert_refused("https://example.invalid/runs/1")
        self.assertEqual(self.main(), self.base)

        state = self.result() | {"runs": []}
        self.state.write_text(json.dumps(state))
        self.assertEqual(self.land(), 1)
        (issue,) = self.issues()
        self.assertEqual(len(issue["comments"]), 1)

        self.state.write_text(json.dumps(state | {"results": {}}))
        self.assertEqual(self.land(), 0)
        self.assertEqual([i["state"] for i in self.issues()], ["closed"])

    def test_a_schedule_tests_a_failed_update_again_only_when_it_changed(self) -> None:
        self.github(results={"validate.yml": ["failure", "failure"]})
        self.assertEqual(self.land(event="schedule"), 1)
        failed = self.result()

        # The next day brings a new commit with the same content.
        self.commit("other", "a new archive date\n")
        self.assertEqual(self.land(event="schedule"), 0)
        self.assertEqual(self.result(), failed)
        self.assertEqual(self.main(), self.base)

        self.assertEqual(self.land(), 1)
        self.commit("pin", "newer\n")
        self.assertEqual(self.land(event="schedule"), 1)
        (issue,) = self.issues()
        self.assertEqual(len(issue["comments"]), 2)

        self.script("resolve")
        self.assertEqual(self.land(event="schedule"), 1)

    def test_a_schedule_repeats_an_update_that_got_no_result(self) -> None:
        self.github(missing=["validate.yml"])
        self.assertEqual(self.land(deadline=3, event="schedule"), 1)
        self.github(issues=self.result()["issues"])
        self.assertEqual(self.land(event="schedule"), 0)
        self.assertEqual(self.main(), self.update)

    def test_a_schedule_reports_each_reason_one_time(self) -> None:
        for reason, status, comments in (
            ("no patch applies", 1, 0),
            ("no patch applies", 0, 0),
            ("no network", 1, 1),
            ("no patch applies", 0, 1),
        ):
            status_of_report = self.script("report", "--once", reason, event="schedule")
            self.assertEqual(status_of_report, status)
            (issue,) = self.issues()
            self.assertEqual(len(issue["comments"]), comments)
        self.assertEqual(self.script("report", "--once", "no network"), 1)
        self.assertEqual(self.script("report", "no network", event="schedule"), 1)

    def test_a_run_without_a_result_stops_at_the_deadline(self) -> None:
        # The fake numbers two runs for each workflow; the ISO test is the third.
        link = "https://example.invalid/runs/5"
        for scenario, reason in (("missing", "no run"), ("hangs", link)):
            with self.subTest(scenario):
                self.github(**{scenario: ["test-iso-installation.yml"]})
                late = f"test-iso-installation.yml ({reason})"
                self.assert_refused(late, deadline=3)
                self.assertEqual(self.main(), self.base)

    def test_a_moved_target_gets_a_new_test_of_the_rebased_commit(self) -> None:
        self.github(move=[["other", "text\n"]])
        self.assertEqual(self.land(), 0)
        landed = self.main()
        self.assertNotEqual(landed, self.update)
        files = self.git("ls-tree", "--name-only", landed, cwd=self.remote)
        self.assertEqual(files.split(), ["other", "pin"])
        tested = {
            run["head_sha"]
            for run in self.result()["runs"]
            if run["event"] == "workflow_dispatch" and run["conclusion"] == "success"
        }
        self.assertIn(landed, tested)

    def test_a_conflict_with_the_target_stops_the_update(self) -> None:
        self.github(move=[["pin", "other\n"]])
        self.assert_refused("conflicts")
        self.assertEqual(self.git("show", "main:pin", cwd=self.remote), "other")

    def test_a_target_that_keeps_moving_stops_the_update(self) -> None:
        self.github(move=[["other", f"{n}\n"] for n in range(3)])
        self.assert_refused("moved during each")
        self.assertEqual(self.git("show", "main:pin", cwd=self.remote), "old")


if __name__ == "__main__":
    unittest.main()
