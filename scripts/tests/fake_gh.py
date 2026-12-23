#!/usr/bin/env python3
# pyright: standard
"""GitHub as land_update.py sees it. $FAKE_GH holds the state file.

results: the conclusions of the attempts of a workflow; the default is success.
missing: a workflow whose run never appears. hangs: one that never completes.
move: commits that reach main, one during the runs of each tested commit, as
[file, text] pairs.
"""

import json
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

STATE = Path(os.environ["FAKE_GH"])
state = json.loads(STATE.read_text())
runs, issues = state["runs"], state["issues"]


def git(*command, cwd=None):
    done = subprocess.run(
        ["git", *command], cwd=cwd, check=True, capture_output=True, text=True
    )
    return done.stdout.strip()


def option(name):
    return sys.argv[sys.argv.index(name) + 1]


def start(workflow, commit, event, **values):
    run = {
        "id": len(runs) + 1,
        "path": f".github/workflows/{workflow}",
        "event": event,
        "head_sha": commit,
        "status": "in_progress",
        "conclusion": None,
        "run_attempt": 1,
        "html_url": f"https://example.invalid/runs/{len(runs) + 1}",
        "pending": 1,
    }
    runs.append(run | values)


def advance(run):
    """One read later: a requested rerun starts, and a started attempt ends."""
    workflow = run["path"].split("/")[-1]
    if run.pop("requested", False):
        run["restart"] = True
    elif run.pop("restart", False):
        run.update(status="in_progress", conclusion=None)
        run["run_attempt"] += 1
    elif run["status"] == "in_progress" and workflow not in state["hangs"]:
        results = state["results"].get(workflow, ["success"])
        result = results[min(run["run_attempt"], len(results)) - 1]
        run.update(status="completed", conclusion=result)


match sys.argv[1:]:
    case ["workflow", "run", workflow, "--ref", branch]:
        commit = git("ls-remote", state["remote"], f"refs/heads/{branch}").split()[0]
        if workflow not in state["missing"]:
            start(workflow, commit, "workflow_dispatch")
        # A run of another event on the same commit, which never succeeds.
        done = {"status": "completed", "conclusion": "action_required"}
        start(workflow, commit, "pull_request", **done)
    case ["api", path] if urlparse(path).path.endswith("/issues"):
        query = {key: value for key, (value,) in parse_qs(urlparse(path).query).items()}
        if query["creator"] != "github-actions[bot]":
            sys.exit("the update reads the issues of other people")
        print(json.dumps([i for i in issues if i["state"] == query["state"]]))
    case ["api", path]:
        query = parse_qs(urlparse(path).query)
        (commit,) = query["head_sha"]
        if state["move"] and commit not in state["read"]:
            file, text = state["move"].pop(0)
            clone = STATE.parent / f"other{len(state['move'])}"
            git("clone", "--quiet", "--branch", "main", state["remote"], str(clone))
            (clone / file).write_text(text)
            git("add", "--all", cwd=clone)
            git("commit", "--quiet", "--message", "other", cwd=clone)
            git("push", "--quiet", "origin", "main", cwd=clone)
        state["read"].append(commit)
        selected = [
            run
            for run in runs
            if run["head_sha"] == commit
            and run["event"] in query.get("event", [run["event"]])
        ]
        print(json.dumps({"workflow_runs": selected}))
        for run in selected:
            advance(run)
    case ["run", "rerun", number, "--failed"]:
        runs[int(number) - 1]["requested"] = True
        state["reruns"] += 1
    case ["issue", "create", *_]:
        issue = {"number": len(issues) + 1, "state": "open", "comments": []}
        issues.append(issue | {"title": option("--title"), "body": option("--body")})
    case ["issue", "comment", number, *_]:
        issues[int(number) - 1]["comments"].append(option("--body"))
    case ["issue", "edit", number, *_]:
        issues[int(number) - 1]["body"] = option("--body")
    case ["issue", "close", number]:
        issues[int(number) - 1]["state"] = "closed"
    case other:
        sys.exit(f"unexpected gh call: {other}")

STATE.write_text(json.dumps(state))
