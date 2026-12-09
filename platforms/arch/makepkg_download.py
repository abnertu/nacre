"""makepkg_download: restart a slow makepkg source download on a new connection.

makepkg runs it as the `http` and `https` agent: `<interpreter> -I <this
file> %o <the system agent>`. `--render <interpreter>` prints the makepkg
configuration lines that wrap the system agents with that entry. Nacre's
own builds and the `/etc/makepkg.conf.d` drop-in source those lines.
"""

from __future__ import annotations

import shlex
import subprocess
import sys
from pathlib import Path
from typing import NoReturn

# A connection below SPEED_LIMIT bytes/s for SPEED_TIME s aborts, and the
# next run resumes on a new connection. After LIMITED_RUNS slow runs, the
# system agent runs without the limit. Worst case, on a link below the limit
# for a file that needs more than SPEED_TIME s: about 100 s, then the
# download runs as without the restart. A host without ranges loses the
# bytes of each run.
SPEED_LIMIT = 500_000
SPEED_TIME = 20
LIMITED_RUNS = 5
# curl's status when a speed limit aborts the transfer, and when the host
# refuses a resume.
CURL_TIMEOUT = 28
CURL_NO_RANGES = 33

USAGE = "usage: makepkg_download.py PARTIAL AGENT... | --render INTERPRETER"


def render(interpreter: str, program: str) -> str:
    """The makepkg configuration lines that wrap each `http` and `https` curl
    agent with `%o` in the entry `<interpreter> -I <program> %o`.

    makepkg splits an agent with `read -a`, which drops a backslash, on
    spaces, and replaces `%o` and `%u` in each word, so a path with one of
    those wraps nothing. A missing interpreter or program keeps the agents.
    The lines end with status 0, so that makepkg's `source_safe` goes on.
    """
    words = [interpreter, program]
    if any(mark in word for word in words for mark in (" ", "\\", "%o", "%u")):
        return ":\n"
    entry = shlex.quote(f"{interpreter} -I {program} %o")
    return (
        f"if [[ -x {shlex.quote(interpreter)} && -r {shlex.quote(program)} ]]; then\n"
        f"  _nacre_entry={entry}\n"
        '  for _nacre_index in "${!DLAGENTS[@]}"; do\n'
        "    _nacre_agent=${DLAGENTS[_nacre_index]}\n"
        "    _nacre_protocol=${_nacre_agent%%::*}\n"
        "    _nacre_command=${_nacre_agent#*::}\n"
        "    _nacre_program=${_nacre_command%% *}\n"
        "    if [[ ($_nacre_protocol == http || $_nacre_protocol == https)"
        " && ${_nacre_program##*/} == curl && $_nacre_command == *%o* ]]; then\n"
        '      DLAGENTS[_nacre_index]="$_nacre_protocol::$_nacre_entry $_nacre_command"\n'
        "    fi\n"
        "  done\n"
        "fi\n"
        "unset _nacre_entry _nacre_index _nacre_agent _nacre_protocol"
        " _nacre_command _nacre_program\n"
        ":\n"
    )


class DownloadStopped(Exception):
    """A download run cannot go on: the status of the download entry, and
    the line to print, if any."""

    def __init__(self, code: int, message: str = ""):
        super().__init__(message)
        self.code = code


def download_run(partial: Path, command: list[str]) -> int:
    """Run one download; repeat it from zero once when the host refuses the resume."""
    status = subprocess.run(command, check=False).returncode
    if status == CURL_NO_RANGES:
        try:
            partial.unlink(missing_ok=True)
        except OSError as error:
            raise DownloadStopped(
                1, f"cannot remove {partial}: {error.strerror}"
            ) from None
        status = subprocess.run(command, check=False).returncode
    if status < 0:
        raise DownloadStopped(128 - status)
    return status


def makepkg_download(partial: Path, agent: list[str]) -> int:
    """Download with the system curl `agent` into `partial`, as makepkg's agent.

    A slow connection aborts and the next run resumes on a new one. The last
    run is the agent unchanged, with the system's own retries.
    """
    limited = [
        *agent,
        "--speed-limit",
        str(SPEED_LIMIT),
        "--speed-time",
        str(SPEED_TIME),
        "--retry",
        "0",
        "-C",
        "-",
    ]
    try:
        for _ in range(LIMITED_RUNS):
            status = download_run(partial, limited)
            if status != CURL_TIMEOUT:
                if status == 0:
                    return 0
                break
        return download_run(partial, agent)
    except DownloadStopped as stopped:
        if str(stopped):
            print(str(stopped), file=sys.stderr)
        return stopped.code
    except KeyboardInterrupt:
        return 130
    except OSError as error:
        print(f"cannot run {agent[0]}: {error.strerror}", file=sys.stderr)
        return 1


def main(argv: list[str]) -> int:
    """Render the configuration lines, or run one download; return the status."""
    if argv[:1] == ["--render"]:
        if len(argv) != 2:
            print(USAGE, file=sys.stderr)
            return 2
        sys.stdout.write(render(argv[1], str(Path(__file__).resolve())))
        return 0
    if len(argv) >= 2:
        return makepkg_download(Path(argv[0]), argv[1:])
    print(USAGE, file=sys.stderr)
    return 2


def entry() -> NoReturn:
    """Console entry point."""
    raise SystemExit(main(sys.argv[1:]))


if __name__ == "__main__":
    entry()
