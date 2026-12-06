"""Record real read-only `nacre` commands with VHS through the redaction filter."""

from __future__ import annotations

import argparse
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from redact import Redactor

MEDIA = Path(__file__).resolve().parent
TAPE = MEDIA / "demo.tape"
SETUP = """Type 'source "$NACRE_DEMO_SETUP" && clear'"""
NACRE = re.compile(r'Type "nacre(?: ([a-z-][a-z -]*))?"')


def expected_commands(tape: str) -> list[str]:
    """The `nacre` arguments that the tape types, in order.

    Each typed line must be the hidden setup, `clear` or one `nacre` command, so
    no other typed command can reach the terminal without the filter.
    """
    commands: list[str] = []
    typed = [line for line in tape.splitlines() if line.startswith("Type")]
    if not typed or typed[0] != SETUP:
        raise SystemExit("The tape must type the hidden setup first")
    for line in typed[1:]:
        match = NACRE.fullmatch(line)
        if match:
            commands.append(match[1] or "")
        elif line != 'Type "clear"':
            raise SystemExit(f"Unsupported typed text in the tape: {line}")
    if not commands:
        raise SystemExit("The tape types no nacre command")
    return commands


def setup_script(command: Path, machine: Path, status: Path) -> str:
    """Bash that runs each typed `nacre` through the filter and records its status."""
    redact = shlex.join([sys.executable, "-I", str(MEDIA / "redact.py"), "--color"])
    return f"""PS1='$ '
export NACRE_DIR={shlex.quote(str(machine))}
nacre() {{
  local status
  set -o pipefail
  # A pseudo-terminal keeps the native colors and progress output.
  SHELL=/bin/bash script --quiet --return --flush --command \
    "$(printf '%q ' {shlex.quote(str(command))} "$@")" /dev/null 2>&1 | {redact}
  status=$?
  printf '%s\\t%s\\n' "$*" "$status" >>{shlex.quote(str(status))}
  return "$status"
}}
"""


def check_statuses(status: Path, commands: list[str]) -> None:
    """Accept only one successful status line for each typed command."""
    lines = status.read_text().splitlines() if status.is_file() else []
    recorded = [line.rsplit("\t", 1) for line in lines]
    if [arguments for arguments, _ in recorded] != commands:
        raise SystemExit(
            "The recorded commands differ from the tape; nothing published"
        )
    failed = [arguments for arguments, code in recorded if code != "0"]
    if failed:
        raise SystemExit(f"nacre {failed[0]} failed; nothing published")


def check_text(text: str, redactor: Redactor) -> None:
    """Reject the frames if any identifier survived the filter."""
    for value in redactor.identifiers():
        if value.lower() in text.lower():
            raise SystemExit(
                "A personal identifier reached the frames; nothing published"
            )


def main() -> None:
    """Render the tape and publish the GIF only after every check passes."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--command", type=Path, default=shutil.which("nacre"))
    parser.add_argument("--machine", type=Path, required=True)
    args = parser.parse_args()
    command = args.command
    if command is None or not os.access(command, os.X_OK):
        parser.error("The nacre executable is unavailable")
    machine = Path(args.machine).resolve()
    if not (machine / "flake.nix").is_file():
        parser.error("The machine flake is unavailable")
    if not shutil.which("vhs"):
        parser.error("Run the recorder with vhs on PATH")
    tape = TAPE.read_text()
    commands = expected_commands(tape)
    env = dict(os.environ, NACRE_DIR=str(machine))
    for key in ("NO_COLOR", "CI", "NIX_LOG_FORMAT"):
        env.pop(key, None)
    # A warm evaluation keeps the recorded build short; its output is not shown.
    subprocess.run(
        [str(command), "build"],
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
        timeout=3600,
    )
    with tempfile.TemporaryDirectory(prefix="nacre-demo-") as directory:
        root = Path(directory)
        gif, text, status = root / "demo.gif", root / "demo.txt", root / "status"
        setup = root / "setup.sh"
        setup.write_text(setup_script(Path(command).resolve(), machine, status))
        outputs = f'Output "{gif}"\nOutput "{text}"\n'
        (root / "demo.tape").write_text(outputs + tape)
        subprocess.run(
            ["vhs", "--quiet", str(root / "demo.tape")],
            env=dict(env, NACRE_DEMO_SETUP=str(setup)),
            stdin=subprocess.DEVNULL,
            check=True,
            timeout=3600,
        )
        check_statuses(status, commands)
        check_text(text.read_text(), Redactor(str(machine)))
        shutil.copyfile(gif, MEDIA.parent / "demo.gif")
    print("Updated docs/assets/demo.gif; inspect its frames before committing")


if __name__ == "__main__":
    try:
        main()
    except (OSError, UnicodeError, ValueError, subprocess.SubprocessError):
        print(
            "Recording failed before publication; raw diagnostics suppressed",
            file=sys.stderr,
        )
        raise SystemExit(1) from None
