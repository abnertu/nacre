# pyright: strict
"""Record both demo GIFs in a disposable Arch container, from a pushed commit."""

from __future__ import annotations

import argparse
import json
import os
import pwd
import re
import shlex
import shutil
import socket
import subprocess
import tempfile
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

MEDIA = Path(__file__).resolve().parent
ASSETS = MEDIA.parent
REPO = MEDIA.parents[2]
MACHINE = MEDIA / "machine"

IMAGE = "docker.io/archlinux/archlinux:latest"
BASE = "localhost/nacre-demo-base:latest"
BUILD_CONTAINER = "nacre-demo-build"
CONTAINER = "nacre-demo-run"
PACMAN_VOLUME = "nacre-demo-pacman"
SOURCE = "/src/nacre"
CHECKOUT = "/home/demo/.config/nacre"
# The nacre of the recorded commit; no deployment has put one on PATH yet.
NACRE = "/opt/nacre-demo/nacre/bin/nacre"
MIRRORS = (
    "https://geo.mirror.pkgbuild.com",
    "https://mirror.rackspace.com/archlinux",
)

ENTER = """Type 'source "$NACRE_DEMO_ENTER"'"""
TYPED = re.compile(r'Type "(.*)"')
WIDTH, HEIGHT = 1200, 600
# The palette comes from all frames. A palette from frame differences, or one
# with fewer colors, turns the green and yellow plan lines gray.
GIF_FILTER = (
    "fps={fps},split[a][b];[a]palettegen=max_colors=256:stats_mode=full[p];"
    "[b][p]paletteuse=dither=none:diff_mode=rectangle"
)

# Session shell of each tape: the prompt, the recorded nacre and one status
# line for each command. Without HISTFILE unset, the first prompt of a tape
# repeats the last command of the tape before it.
RC = f"""PS1='$ '
unset HISTFILE
export PATH={Path(NACRE).parent}:$PATH
PROMPT_COMMAND='s=$?; printf "%s\\t%s\\n" "$s" \
"$(HISTTIMEFORMAT= history 1 | sed "s/^ *[0-9]* *//")" >>/rec/status'
cd {CHECKOUT}
"""

# Runs as root in the stock image. Arguments: archive date, kernel release.
BASE_ROOT = """
{
  printf 'CacheServer = %s/$repo/os/$arch\\n' $MIRRORS
  printf 'Server = https://archive.archlinux.org/repos/%s/$repo/os/$arch\\n' "$1"
} >/etc/pacman.d/mirrorlist
sed -i '/^\\[options\\]/a DisableDownloadTimeout' /etc/pacman.conf
# The image strips locale sources through NoExtract.
sed -i '/^NoExtract/d' /etc/pacman.conf
pacman-key --init
pacman -Sy --noconfirm archlinux-keyring
pacman -Syu --noconfirm --needed sudo mkinitcpio
pacman -S --noconfirm glibc
useradd -m -u 1000 -G wheel demo
printf '%%wheel ALL=(ALL:ALL) NOPASSWD: ALL\\n' >/etc/sudoers.d/wheel
loginctl enable-linger demo
# A container has no kernel of its own. `nacre install` refuses a host without
# an initramfs image, so the base holds a placeholder, as the container test does.
image=$(mktemp -d)
install -m 755 /usr/bin/true "$image/init"
bsdtar --format=newc -C "$image" -cf "$image/archive.img" init
install -Dm 600 "$image/archive.img" /boot/initramfs-linux.img
rm -rf -- "$image"
"""

# Runs as root after install.sh prepared the prerequisites.
BASE_FINISH = """
# A plain mirror list, as an installed Arch has; nacre install declares it.
printf 'Server = %s/$repo/os/$arch\\n' $MIRRORS >/etc/pacman.d/mirrorlist
sed -i '/^DisableDownloadTimeout/d' /etc/pacman.conf
git config --system --add safe.directory /src/nacre
git config --system --add safe.directory /src/nacre/.git
install -d -o demo -g demo /opt/nacre-demo
"""

# Runs as root in each new container. Argument: kernel release.
RUN_ROOT = """
# The kernel gate needs a module directory of the running kernel. It stays
# empty, because the demo machine loads no module.
install -d "/usr/lib/modules/$1"
"""


class Rejected(Exception):
    """A gate refused the recording; nothing is published."""


@dataclass(frozen=True)
class Beat:
    """One typed command and what its output must hold."""

    command: str
    nonzero: bool = False
    # Lines that the output holds, in this order.
    shows: tuple[str, ...] = ()
    # The exact change lines of a plan. None: the beat is no plan.
    changes: tuple[str, ...] | None = None


@dataclass(frozen=True)
class Recording:
    """One GIF: its tape, its budget and its story."""

    name: str
    seconds: float
    size: int
    # Frames each second of the published GIF.
    fps: int
    story: tuple[Beat, ...]


SETTLED = ("Core plan: 0 changes.", "System settings plan: 0 changes.")
RECORDINGS = (
    Recording(
        "demo",
        60,
        3_000_000,
        8,
        (
            Beat(
                "cat demo.nix",
                shows=tuple((MACHINE / "demo.nix").read_text().splitlines()),
            ),
            Beat("nacre status"),
            Beat("nacre build"),
            Beat(
                "nacre plan",
                shows=("Core plan: 3 changes.", SETTLED[1]),
                changes=(
                    "+ /etc/nacre-demo",
                    "+ /etc/systemd/system/nacre-demo.service",
                    "+ enable and start nacre-demo.service",
                ),
            ),
            Beat("nacre switch"),
            Beat("nacre plan", shows=SETTLED, changes=()),
            Beat("cat /etc/nacre-demo", shows=("declared in demo.nix",)),
            Beat("systemctl is-active nacre-demo.service", shows=("active",)),
        ),
    ),
    Recording(
        "demo-withdraw",
        30,
        2_000_000,
        5,
        (
            Beat("git revert --no-edit HEAD"),
            Beat(
                "nacre plan",
                shows=("Core plan: 2 changes.", SETTLED[1]),
                changes=(
                    "~ /etc/nacre-demo (withdrawn, remove)",
                    "~ /etc/systemd/system/nacre-demo.service"
                    " (withdrawn, stop, disable and remove)",
                ),
            ),
            Beat("nacre switch"),
            Beat("cat /etc/nacre-demo", nonzero=True),
            Beat("systemctl is-active nacre-demo.service", nonzero=True),
            Beat("nacre plan", shows=SETTLED, changes=()),
        ),
    ),
)


def run(
    *command: str,
    stdin: str | None = None,
    capture: bool = False,
    check: bool = True,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run one command; its output goes to the terminal unless captured."""
    return subprocess.run(
        command,
        input=stdin,
        stdin=subprocess.DEVNULL if stdin is None else None,
        stdout=subprocess.PIPE if capture else None,
        text=True,
        check=check,
        env=env,
        timeout=7200,
    )


def git(*arguments: str) -> str:
    """The output of a Git command in this repository."""
    return run("git", "-C", str(REPO), *arguments, capture=True).stdout.strip()


def as_root(name: str, script: str, *arguments: str) -> None:
    """Run a Bash script as root in the container."""
    mirrors = f"MIRRORS={shlex.quote(' '.join(MIRRORS))}\n"
    run(
        *("podman", "exec", "-i", name, "bash", "-euo", "pipefail", "-s", "--"),
        *arguments,
        stdin=mirrors + script,
    )


def as_demo(
    name: str, *command: str, stdin: str | None = None, capture: bool = False
) -> str:
    """Run a command as the demo account in the container."""
    environment = ("-e", "USER=demo", "-e", "XDG_RUNTIME_DIR=/run/user/1000")
    result = run(
        *("podman", "exec", "-i", "-u", "demo", "-w", "/home/demo"),
        *environment,
        name,
        *command,
        stdin=stdin,
        capture=capture,
    )
    return result.stdout if capture else ""


def wait_for(name: str, *probe: str, accept: tuple[str, ...] = ()) -> None:
    """Wait until a probe in the container succeeds or prints an accepted word."""
    for _ in range(90):
        result = run("podman", "exec", name, *probe, capture=True, check=False)
        if result.stdout.strip() in accept if accept else result.returncode == 0:
            return
        time.sleep(1)
    raise Rejected(f"{name}: {' '.join(probe)} did not become ready")


def start(name: str, image: str, rec: Path | None = None) -> None:
    """Start a systemd container that reads this repository at /src/nacre."""
    run("podman", "rm", "-f", name, capture=True, check=False)
    mounts = ["-v", f"{PACMAN_VOLUME}:/var/cache/pacman/pkg"]
    mounts += ["-v", f"{REPO}:{SOURCE}:ro"]
    if rec is not None:
        mounts += ["-v", f"{rec}:/rec"]
    run(
        *("podman", "run", "-d", "--name", name, "--hostname", "demo"),
        *("--systemd=always", "--privileged", "--memory", "12g"),
        *("--memory-swap", "12g"),
        *mounts,
        image,
        "/usr/lib/systemd/systemd",
        capture=True,
    )
    wait_for(name, "systemctl", "is-system-running", accept=("running", "degraded"))


def write_checkout(name: str, directory: str, source: str, snapshot: str) -> None:
    """Create and commit the plain demo machine: the minimal role in a container."""
    as_demo(
        name,
        *(NACRE, "--dir", directory, "install", "--checkout-only", "--yes"),
        *("--user", "demo", "--hostname", "demo", "--role", "minimal"),
        *("--timezone", "UTC", "--locale", "en_US.UTF-8"),
        *("--snapshot", snapshot, "--nacre-input", source),
    )
    add_module(name, directory, "container.nix", "feat: declare the demo machine")


def add_module(name: str, directory: str, module: str, message: str) -> None:
    """Add one module of machine/ and its import to the checkout, in one commit."""
    as_demo(name, "tee", f"{directory}/{module}", stdin=(MACHINE / module).read_text())
    flake = as_demo(name, "cat", f"{directory}/flake.nix", capture=True)
    if flake.count(" ];") != 1:
        raise Rejected("The machine template changed; update add_module")
    as_demo(
        name,
        *("tee", f"{directory}/flake.nix"),
        stdin=flake.replace(" ];", f" ./{module} ];"),
    )
    as_demo(name, "git", "-C", directory, "add", "--all")
    as_demo(name, "nix", "flake", "lock", directory)
    as_demo(name, "git", "-C", directory, "add", "--all")
    as_demo(name, "git", "-C", directory, "commit", "--quiet", "-m", message)


def build_nacre(name: str, source: str) -> None:
    """Build the nacre of the recorded commit inside the container."""
    as_demo(name, "nix", "build", "--out-link", str(Path(NACRE).parents[1]), source)


def build_base(source: str, snapshot: str, archive: str) -> None:
    """Build the local base image: prerequisites and a warm Nix store."""
    kernel = os.uname().release
    start(BUILD_CONTAINER, IMAGE)
    try:
        as_root(BUILD_CONTAINER, BASE_ROOT, archive, kernel)
        wait_for(BUILD_CONTAINER, "test", "-d", "/run/user/1000")
        installer = f"{BUILD_CONTAINER}:/tmp/install.sh"
        run("podman", "cp", str(REPO / "scripts/install.sh"), installer)
        as_demo(BUILD_CONTAINER, "bash", "/tmp/install.sh", "--prepare-only")
        as_root(BUILD_CONTAINER, BASE_FINISH)
        for key, value in (
            ("user.name", "demo"),
            ("user.email", "demo@demo.invalid"),
            ("init.defaultBranch", "main"),
        ):
            as_demo(BUILD_CONTAINER, "git", "config", "--global", key, value)
        as_root(BUILD_CONTAINER, RUN_ROOT, kernel)
        build_nacre(BUILD_CONTAINER, f"{source}#nacre")
        write_checkout(BUILD_CONTAINER, "/home/demo/warm", source, snapshot)
        as_demo(BUILD_CONTAINER, NACRE, "--dir", "/home/demo/warm", "build")
        as_demo(BUILD_CONTAINER, "rm", "-rf", "/home/demo/warm")
        run("podman", "stop", "-t", "30", BUILD_CONTAINER, capture=True)
        run("podman", "commit", BUILD_CONTAINER, BASE, capture=True)
    finally:
        run("podman", "rm", "-f", BUILD_CONTAINER, capture=True, check=False)


def require_clean_checkout(moment: str) -> None:
    """Reject a machine checkout that a command left dirty."""
    status = as_demo(
        CONTAINER, "git", "-C", CHECKOUT, "status", "--porcelain", capture=True
    )
    if status.strip():
        raise Rejected(f"The machine checkout is dirty {moment}")


def prepare_machine(source: str, snapshot: str) -> None:
    """The hidden setup: deploy the plain machine, then commit the declaration."""
    as_root(CONTAINER, RUN_ROOT, os.uname().release)
    wait_for(CONTAINER, "test", "-d", "/run/user/1000")
    build_nacre(CONTAINER, f"{source}#nacre")
    write_checkout(CONTAINER, CHECKOUT, source, snapshot)
    # The first deployment installs the base packages. It reports the kernel
    # and runs for minutes, so it stays off camera.
    as_demo(CONTAINER, NACRE, "upgrade", "system")
    # The first plan after an upgrade downloads the package databases.
    as_demo(CONTAINER, NACRE, "plan")
    require_clean_checkout("after the hidden upgrade")
    add_module(CONTAINER, CHECKOUT, "demo.nix", "feat: declare a file and a service")
    require_clean_checkout("before the recording")


def typed_commands(tape: str) -> list[str]:
    """The visible commands of a tape, all typed inside the container.

    The first typed line must be the hidden line that enters the container.
    The only other hidden line is `clear`.
    """
    hidden, entered, commands = False, False, list[str]()
    for line in tape.splitlines():
        if line in ("Hide", "Show"):
            hidden = line == "Hide"
        elif line.startswith("Type"):
            match = TYPED.fullmatch(line)
            if not entered:
                if line != ENTER or not hidden:
                    raise Rejected("A tape must enter the container first, hidden")
                entered = True
            elif match is None or hidden != (match[1] == "clear"):
                raise Rejected(f"Unsupported typed text in a tape: {line}")
            elif not hidden:
                commands.append(match[1])
    return commands


def check_tapes() -> None:
    """Reject a tape that types anything but its story."""
    for recording in RECORDINGS:
        tape = (MEDIA / f"{recording.name}.tape").read_text()
        if typed_commands(tape) != [beat.command for beat in recording.story]:
            raise Rejected(f"{recording.name}.tape differs from its story")


def source_commit(rehearse: bool) -> str:
    """The commit to record: a clean tree whose HEAD is on origin/main."""
    if git("status", "--porcelain"):
        raise Rejected("The worktree is dirty; commit first")
    pushed = run(
        *("git", "-C", str(REPO), "merge-base", "--is-ancestor", "HEAD"),
        "origin/main",
        capture=True,
        check=False,
    )
    if pushed.returncode != 0 and not rehearse:
        raise Rejected("HEAD is not on origin/main; push the recorder first")
    return git("rev-parse", "HEAD")


def render(recording: Recording, work: Path) -> Path:
    """Run one tape in VHS and reduce the frame rate of its GIF."""
    tape = work / f"{recording.name}.tape"
    # VHS builds its GIF from exact frames. A video adds noise that defeats
    # the GIF compression.
    frames, gif = work / f"{recording.name}.vhs.gif", work / f"{recording.name}.gif"
    source = (MEDIA / f"{recording.name}.tape").read_text()
    tape.write_text(f'Output "{frames}"\n{source}')
    enter = work / "enter.sh"
    session = shlex.join(
        [
            *("podman", "exec", "-it", "-u", "demo", "-e", "USER=demo"),
            *("-e", "TERM=xterm-256color", "-e", "XDG_RUNTIME_DIR=/run/user/1000"),
            *(CONTAINER, "bash", "--rcfile", "/rec/rc"),
        ]
    )
    enter.write_text(
        "script --quiet --flush --append"
        f" --command {shlex.quote(session)} {shlex.quote(str(work / 'transcript'))}\n"
    )
    environment = dict(os.environ, NACRE_DEMO_ENTER=str(enter))
    require_clean_checkout(f"before {recording.name}.tape")
    run("vhs", "--quiet", str(tape), env=environment)
    require_clean_checkout(f"after {recording.name}.tape")
    run(
        *("ffmpeg", "-v", "error", "-y", "-i", str(frames)),
        *("-filter_complex", GIF_FILTER.format(fps=recording.fps), str(gif)),
    )
    return gif


def clean(raw: str) -> str:
    """A transcript as the terminal showed it at last, without controls."""
    raw = re.sub(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)", "", raw)
    raw = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", raw)
    raw = re.sub(r"\x1b[()][0-9A-Za-z]|\x1b[=>78]|\x00", "", raw)
    lines = list[str]()
    for line in raw.replace("\r\n", "\n").split("\n"):
        parts = [part for part in line.split("\r") if part.strip()]
        lines.append(parts[-1].rstrip() if parts else "")
    return "\n".join(lines)


def identifiers(text: str, account: str, hostname: str) -> list[str]:
    """Each maintainer identifier that a cleaned transcript holds."""
    patterns = [
        "-dirty",
        rf"/home/{re.escape(account)}\b",
        rf"C:\\Users\\{re.escape(account)}\b",
        rf"\b{re.escape(account)}@",
        rf"@{re.escape(hostname)}\b",
        r"\b(?!git@)[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.[A-Za-z]{2,}\b",
    ]
    found = list[str]()
    for pattern in patterns:
        found += [match[0] for match in re.finditer(pattern, text, re.IGNORECASE)]
    return found


def check_statuses(status: str) -> None:
    """Accept only the expected exit status of each typed command."""
    recorded = [line.split("\t", 1) for line in status.splitlines()]
    # The first prompt of a session writes a line without a command.
    ran = [
        (command, code) for code, command in recorded if command not in ("", "clear")
    ]
    beats = [beat for recording in RECORDINGS for beat in recording.story]
    if [command for command, _ in ran] != [beat.command for beat in beats]:
        raise Rejected("The recorded commands differ from the tapes")
    for (command, code), beat in zip(ran, beats, strict=True):
        if (code != "0") != beat.nonzero:
            raise Rejected(f"`{command}` ended with status {code}")


def check_story(text: str) -> None:
    """Accept only a transcript that holds each beat with its output."""
    outputs = list[tuple[str, list[str]]]()
    for line in text.splitlines():
        if line.startswith("$ ") and line != "$ clear":
            outputs.append((line[2:], []))
        elif outputs:
            outputs[-1][1].append(line.strip())
    beats = [beat for recording in RECORDINGS for beat in recording.story]
    if [command for command, _ in outputs] != [beat.command for beat in beats]:
        raise Rejected("The transcript commands differ from the tapes")
    for (command, lines), beat in zip(outputs, beats, strict=True):
        rest = iter(lines)
        if not all(shown.strip() in rest for shown in beat.shows):
            raise Rejected(f"`{command}` did not show its expected output")
        changes = tuple(line for line in lines if re.match(r"[-+~] ", line))
        if beat.changes is not None and changes != beat.changes:
            raise Rejected(f"`{command}` listed other changes: {changes}")


def check_budget(recording: Recording, gif: Path) -> str:
    """Reject a GIF outside its size, duration or byte budget."""
    probe = run(
        *("ffprobe", "-v", "error", "-show_entries"),
        *("stream=width,height:format=duration,size", "-of", "json", str(gif)),
        capture=True,
    )
    data = json.loads(probe.stdout)
    width, height = data["streams"][0]["width"], data["streams"][0]["height"]
    seconds, size = float(data["format"]["duration"]), int(data["format"]["size"])
    summary = f"{recording.name}.gif: {width}x{height}, {seconds:.1f} s, {size} bytes"
    if (width, height) != (WIDTH, HEIGHT):
        raise Rejected(f"{summary}; expected {WIDTH}x{HEIGHT}")
    if seconds > recording.seconds or size > recording.size:
        limit = f"{recording.seconds} s and {recording.size} bytes"
        raise Rejected(f"{summary}; the budget is {limit}")
    return summary


def record(work: Path, sha: str) -> list[Path]:
    """Run the hidden setup and both tapes in one container."""
    rec = work / "rec"
    rec.mkdir()
    # The demo account of the container writes the status file here.
    rec.chmod(0o1777)
    (rec / "rc").write_text(RC)
    today = datetime.now(UTC).date()
    # The base is older than the snapshot, so the hidden upgrade never downgrades.
    snapshot = (today - timedelta(days=1)).isoformat()
    archive = (today - timedelta(days=2)).strftime("%Y/%m/%d")
    source = f"git+file://{SOURCE}?rev={sha}"
    if run("podman", "image", "exists", BASE, check=False).returncode != 0:
        build_base(source, snapshot, archive)
    start(CONTAINER, BASE, rec)
    try:
        prepare_machine(source, snapshot)
        return [render(recording, work) for recording in RECORDINGS]
    finally:
        run("podman", "rm", "-f", CONTAINER, capture=True, check=False)


def check_recording(work: Path, gifs: list[Path]) -> None:
    """Run the status, story, identifier and budget gates on one run."""
    text = clean((work / "transcript").read_text(errors="replace"))
    check_statuses((work / "rec/status").read_text())
    check_story(text)
    account = pwd.getpwuid(os.getuid()).pw_name
    if identifiers(text, account, socket.gethostname()):
        raise Rejected("A maintainer identifier reached the transcript")
    for recording, gif in zip(RECORDINGS, gifs, strict=True):
        print(check_budget(recording, gif))


def keep(work: Path, out: Path) -> None:
    """Copy the GIFs, the transcript and the status file of a run."""
    out.mkdir(parents=True, exist_ok=True)
    names = [f"{recording.name}.gif" for recording in RECORDINGS]
    for name in (*names, "transcript", "rec/status"):
        if (work / name).is_file():
            shutil.copyfile(work / name, out / Path(name).name)


def main() -> None:
    """Record both GIFs and publish them only after every gate passes."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", type=Path, help="keep the GIFs, the transcript and the status file"
    )
    parser.add_argument(
        "--rehearse",
        action="store_true",
        help="record an unpushed commit into --out; publish nothing",
    )
    args = parser.parse_args()
    out: Path | None = args.out
    rehearse: bool = args.rehearse
    if rehearse and out is None:
        parser.error("--rehearse needs --out")
    for tool in ("git", "podman", "script", "vhs", "ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            parser.error(f"{tool} is not on PATH")
    check_tapes()
    sha = source_commit(rehearse)
    with tempfile.TemporaryDirectory(prefix="nacre-demo-") as directory:
        work = Path(directory)
        try:
            gifs = record(work, sha)
            check_recording(work, gifs)
        finally:
            if out is not None:
                keep(work, out)
        if not rehearse:
            for gif in gifs:
                shutil.copyfile(gif, ASSETS / gif.name)
    if rehearse:
        print(f"Rehearsed commit {sha}; nothing published")
    else:
        print(f"Recorded from commit {sha}. Inspect the frames before committing")


if __name__ == "__main__":
    try:
        main()
    except Rejected as rejected:
        raise SystemExit(f"{rejected}; nothing published") from None
    except subprocess.CalledProcessError as failed:
        command = shlex.join(str(part) for part in failed.cmd)
        raise SystemExit(f"{command} failed; nothing published") from None
