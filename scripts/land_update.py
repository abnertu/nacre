"""Test an automated update on GitHub, then push it to its target branch.

`land` publishes the commit at HEAD on an update branch and starts each workflow
that a push to main would start. When every run succeeds, it pushes that commit
to the target branch without force. It reruns the failed jobs of a run one time.
When the target moved, it rebases the commit and tests the new one.

A failure leaves the target as it is, opens an issue for the update, and exits 1.
`report` opens the same issue for a failure before `land`, and exits 1.
`resolve` closes it.

The issue keeps every failure while it is open. A scheduled run exits 0 without
a new notice when `--once` finds the failure in the issue: the reason of a
`report`, or the content of the path when its tests failed. A run that a person
starts always tests and reports.

gh and git authenticate from the environment of the workflow.
"""

import argparse
import json
import os
import subprocess
import time
from typing import TypedDict, cast

# Every workflow whose paths include flake.lock.
WORKFLOWS = (
    "validate.yml",
    "test-deployment-lifecycle.yml",
    "test-iso-installation.yml",
    "build-patched-noctalia.yml",
)
PUSHES = 3


class Run(TypedDict):
    id: int
    path: str
    status: str
    conclusion: str | None
    run_attempt: int
    html_url: str


class Stop(Exception):
    """The update cannot land; the message is the text of the issue."""


class Failed(Stop):
    """The tests rejected the update, so the same content fails again."""


def output(*command: str) -> str:
    return subprocess.run(
        command, check=True, stdout=subprocess.PIPE, text=True
    ).stdout.strip()


def succeeds(*command: str) -> bool:
    return subprocess.run(command, check=False).returncode == 0


def runs_of(commit: str) -> dict[str, Run]:
    """The newest dispatched run of each workflow. Runs of other events do not count."""
    query = f"head_sha={commit}&event=workflow_dispatch&per_page=100"
    result = subprocess.run(
        ["gh", "api", f"repos/{{owner}}/{{repo}}/actions/runs?{query}"],
        check=False,
        stdout=subprocess.PIPE,
        text=True,
    )
    # A failed request counts as no answer yet. The deadline ends the wait.
    if result.returncode != 0:
        return {}
    runs = cast(list[Run], json.loads(result.stdout)["workflow_runs"])
    # The path can end with the branch, as in `.github/workflows/x.yml@main`.
    return {
        run["path"].split("@")[0].split("/")[-1]: run
        for run in sorted(runs, key=lambda run: run["id"])
    }


def wait(commit: str, deadline: float, poll: float) -> None:
    """Return when every workflow succeeded on the commit."""
    rerun: set[int] = set()
    while True:
        runs = runs_of(commit)
        waiting: list[str] = []
        for workflow in WORKFLOWS:
            run = runs.get(workflow)
            if run is None or run["status"] != "completed":
                waiting.append(workflow)
            elif run["conclusion"] == "success":
                continue
            elif run["run_attempt"] > 1:
                raise Failed(f"{workflow} failed two times: {run['html_url']}")
            else:
                waiting.append(workflow)
                # GitHub still shows the first attempt for a while after this.
                if run["id"] not in rerun:
                    rerun.add(run["id"])
                    if not succeeds("gh", "run", "rerun", str(run["id"]), "--failed"):
                        raise Stop(f"{workflow} failed: {run['html_url']}")
        if not waiting:
            return
        if time.monotonic() > deadline:
            late = [
                f"{name} ({runs[name]['html_url'] if name in runs else 'no run'})"
                for name in waiting
            ]
            raise Stop(f"No result before the deadline: {', '.join(late)}")
        time.sleep(poll)


def land(target: str, branch: str, deadline: float, poll: float) -> None:
    for _ in range(PUSHES):
        commit = output("git", "rev-parse", "HEAD")
        # GITHUB_TOKEN cannot move a branch between commits with different
        # workflow files, such as one that an earlier failure left. It can
        # create the branch again.
        if output("git", "ls-remote", "origin", f"refs/heads/{branch}"):
            succeeds("git", "push", "origin", "--delete", branch)
        if not succeeds("git", "push", "origin", f"HEAD:refs/heads/{branch}"):
            raise Stop(f"GitHub refused the push to `{branch}`.")
        for workflow in WORKFLOWS:
            if not succeeds("gh", "workflow", "run", workflow, "--ref", branch):
                raise Stop(f"GitHub did not start {workflow}.")
        wait(commit, deadline, poll)
        if succeeds("git", "push", "origin", f"{commit}:refs/heads/{target}"):
            succeeds("git", "push", "origin", "--delete", branch)
            print(f"{commit} is on {target}")
            return
        output("git", "fetch", "origin", target)
        if succeeds("git", "merge-base", "--is-ancestor", "FETCH_HEAD", commit):
            raise Stop(f"GitHub refused the push to `{target}`.")
        if not succeeds("git", "rebase", "FETCH_HEAD"):
            raise Stop(f"The update conflicts with a new commit on `{target}`.")
    raise Stop(f"`{target}` moved during each of {PUSHES} test runs.")


def title(update: str) -> str:
    return f"Automatic update failed: {update}"


def open_issues(update: str) -> dict[str, str]:
    """The number and text of each open issue that a workflow opened for the update."""
    # `gh issue list --app` finds no issue that GITHUB_TOKEN opened.
    query = "creator=github-actions%5Bbot%5D&state=open&per_page=100"
    listed = output("gh", "api", f"repos/{{owner}}/{{repo}}/issues?{query}")
    issues = cast(list[dict[str, str | int]], json.loads(listed))
    return {
        str(i["number"]): str(i["body"]) for i in issues if i["title"] == title(update)
    }


def known(update: str, text: str) -> bool:
    """Whether a scheduled run finds the text in an open issue of the update."""
    return os.environ.get("GITHUB_EVENT_NAME") == "schedule" and any(
        text in body for body in open_issues(update).values()
    )


def report(update: str, reason: str) -> None:
    server = os.environ.get("GITHUB_SERVER_URL", "")
    repository = os.environ.get("GITHUB_REPOSITORY", "")
    run = f"{server}/{repository}/actions/runs/{os.environ.get('GITHUB_RUN_ID', '')}"
    body = f"{reason}\n\nUpdate run: {run}"
    issues = open_issues(update)
    if issues:
        # An edit notifies nobody, and a comment can come from anyone. So the
        # comment is the notice, and the text of the issue is the record.
        number, record = next(iter(issues.items()))
        output("gh", "issue", "comment", number, "--body", body)
        output("gh", "issue", "edit", number, "--body", f"{record}\n\n---\n\n{body}")
    else:
        output("gh", "issue", "create", "--title", title(update), "--body", body)


def resolve(update: str) -> None:
    for number in open_issues(update):
        output("gh", "issue", "close", number)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("update", help="name of the update in the issue")
    commands = parser.add_subparsers(dest="command", required=True)
    landing = commands.add_parser("land")
    landing.add_argument("--target", required=True)
    landing.add_argument("--branch", required=True)
    landing.add_argument("--once", metavar="PATH")
    landing.add_argument("--deadline", type=float, default=5 * 3600)
    landing.add_argument("--poll", type=float, default=30)
    reporting = commands.add_parser("report")
    reporting.add_argument("--once", action="store_true")
    reporting.add_argument("reason")
    commands.add_parser("resolve")
    options = parser.parse_args()

    if options.command == "report":
        if options.once and known(options.update, options.reason):
            print("An open issue has this failure.")
            return
        report(options.update, options.reason)
        raise SystemExit(1)
    if options.command == "resolve":
        resolve(options.update)
    else:
        content = ""
        if options.once:
            tree = output("git", "rev-parse", f"HEAD:{options.once}")
            content = f"Content of `{options.once}`: {tree}"
            if known(options.update, content):
                print("This update failed before. Start the workflow to test it again.")
                return
        deadline = time.monotonic() + options.deadline
        try:
            land(options.target, options.branch, deadline, options.poll)
        except (Stop, subprocess.CalledProcessError) as stop:
            reason = f"{stop}\n\nThe update stays on the branch `{options.branch}`."
            if isinstance(stop, Failed):
                reason += f"\n{content}"
            report(options.update, reason)
            raise SystemExit(str(stop)) from None
        resolve(options.update)


if __name__ == "__main__":
    main()
