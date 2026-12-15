# pyright: standard
"""Install and boot temporary Arch virtual machines through the release launcher."""

import argparse
import base64
import contextlib
import datetime
import functools
import hashlib
import http.server
import os
import pty
import re
import selectors
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

ISO_SHA256 = "01bcdcf01af2f7d58f2794899c834770d25c9bfc945bd092b32bb66672a4a216"
ISO_BOOT = "arch/boot/x86_64"
ISO_OPTIONS = "archisobasedir=arch archisosearchuuid=2026-11-01-08-42-25-00"
USER = "fixture"
PASSWORD = "nacre-disposable-guest-only"
GIT_AUTH = "Basic " + base64.b64encode(f"{USER}:{PASSWORD}".encode()).decode()
RESTORE_CORE_VERSION = "0.0.710"
# An optional GitHub token for the guest's Nix, so flake locking in CI is not
# rate limited. QEMU passes it as a fw_cfg file: it never reaches a command
# line or the serial log.
TOKEN_ENV = "NACRE_TEST_GITHUB_TOKEN"
TOKEN_NAME = "opt/nacre/github-token"
# The guest memory and the limit of the first deployment, in MB and seconds,
# without and with the patched Noctalia build.
MEMORY = {False: 4096, True: 6144}
DEPLOYMENT_LIMIT = {False: 2700, True: 4500}
# The guest's launcher archive, whose release.json names the Nacre source.
LAUNCHER = "/var/lib/nix-config/bootstrap/launcher.pyz"
# The tries and the wait in seconds of the launcher source prefetch. Two tag
# runs lost api.github.com for more than 1 s and less than 46 minutes.
PREFETCH_TRIES, PREFETCH_WAIT = 6, 30
# The limit in seconds of each command of a download diagnosis.
DIAGNOSIS_LIMIT = 20
FINISHED = b"NACRE_RESUME_EXIT"
ESCAPE = re.compile(rb"\x1b\[[0-9;?]*[A-Za-z]")
# Nix's final error after its own retries; its retries print `warning:`.
DOWNLOAD_ERROR = re.compile(rb"error: unable to download '(https?://[^'\s]+)'")


def call(*args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)


def output(*args):
    return subprocess.check_output(args, text=True).strip()


def log_tail(transcript):
    return (
        transcript[-6000:]
        .decode(errors="replace")
        .replace(PASSWORD, "[fixture password]")
    )


class CommandFailed(RuntimeError):
    """A guest shell command that finished with a non-zero status."""

    def __init__(self, transcript):
        super().__init__(log_tail(transcript))
        self.transcript = transcript


def diagnose_download(guest, transcript, finished=False):
    """Print the guest's and the runner's view of Nix's final failed download.

    It runs only after a finished guest command, so the guest's shell is free.
    It sends no credential, and its own failure prints one line."""
    if not finished and FINISHED not in transcript:
        return
    urls = DOWNLOAD_ERROR.findall(ESCAPE.sub(b"", transcript))
    if not urls:
        return
    url = urls[-1].decode(errors="replace")
    try:
        host = urlsplit(url).hostname or ""
        curl = [
            "curl",
            "-q",
            "--silent",
            "--show-error",
            "--output",
            "/dev/null",
            "--max-time",
            str(DIAGNOSIS_LIMIT),
            "--write-out",
            "address=%{remote_ip} status=%{http_code} connect=%{time_connect}s\\n",
        ]
        limit = f"timeout {DIAGNOSIS_LIMIT}"
        report = guest.shell(
            f"{limit} ip -4 route; {limit} ip -6 route; "
            f"{limit} getent ahosts {shlex.quote(host)}; "
            f"{shlex.join(curl)} {shlex.quote(url)} 2>&1; true",
            timeout=5 * DIAGNOSIS_LIMIT,
        )
        print(f"Diagnosing the failed download of {url}", flush=True)
        for line in log_tail(ESCAPE.sub(b"", report)).splitlines():
            if line.strip():
                print(f"guest: {line.strip()}", flush=True)
        runner = subprocess.run(
            [*curl, url],
            capture_output=True,
            text=True,
            timeout=DIAGNOSIS_LIMIT + 5,
        )
        for line in (runner.stdout + runner.stderr).splitlines():
            if line.strip():
                print(f"runner: {line.strip()}", flush=True)
    except Exception as error:
        reason = (str(error).strip().splitlines() or [type(error).__name__])[0]
        print(f"Could not diagnose the download of {url}: {reason}", flush=True)


def prefetch_command(archive, tries, wait):
    """The shell command that fetches the Nacre source of ARCHIVE's release.json.

    It makes up to TRIES tries, WAIT s apart, and prints the number of the try
    that succeeded."""
    read = (
        "import json, sys, zipfile; "
        'print(json.loads(zipfile.ZipFile(sys.argv[1]).read("release.json"))["flake"])'
    )
    return (
        f"ref=$(python3 -c {shlex.quote(read)} {shlex.quote(str(archive))}) && try=1 && "
        f'until nix flake prefetch "$ref"; do '
        f'if [ "$try" -ge {tries} ]; then exit 1; fi; sleep {wait}; try=$((try + 1)); done && '
        "printf '\\n%s%s:%s\\n' NACRE_PREFETCH_ TRY \"$try\""
    )


def prefetch_launcher(guest):
    """Fetch the launcher's Nacre source once, before its first use."""
    command = prefetch_command(LAUNCHER, PREFETCH_TRIES, PREFETCH_WAIT)
    try:
        # Above the worst case: six fetches and five waits.
        transcript = guest.shell(command, timeout=900)
    except CommandFailed as error:
        diagnose_download(guest, error.transcript, finished=True)
        raise
    tries = re.findall(rb"NACRE_PREFETCH_TRY:([0-9]+)", transcript)
    if not tries:
        raise RuntimeError(f"Expected the prefetch try\n{log_tail(transcript)}")
    print(
        f"Fetched the launcher source on try {tries[-1].decode()} of {PREFETCH_TRIES}",
        flush=True,
    )


class QuietServer(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def do_GET(self):
        if urlsplit(self.path).path.startswith(("/core.git/", "/machine.git/")):
            self.serve_git()
        else:
            super().do_GET()

    def do_POST(self):
        if urlsplit(self.path).path.startswith(("/core.git/", "/machine.git/")):
            self.serve_git()
        else:
            self.send_error(404)

    def serve_git(self):
        url = urlsplit(self.path)
        if (
            url.path.startswith("/machine.git/")
            and self.headers.get("Authorization") != GIT_AUTH
        ):
            self.send_response(401)
            self.send_header(
                "WWW-Authenticate", 'Basic realm="Disposable machine fixture"'
            )
            self.end_headers()
            return
        size = int(self.headers.get("Content-Length", "0"))
        env = {
            **os.environ,
            "GIT_PROJECT_ROOT": self.directory,
            "GIT_HTTP_EXPORT_ALL": "1",
            "PATH_INFO": url.path,
            "QUERY_STRING": url.query,
            "REQUEST_METHOD": self.command,
            "CONTENT_TYPE": self.headers.get("Content-Type", ""),
            "CONTENT_LENGTH": str(size),
            "HTTP_GIT_PROTOCOL": self.headers.get("Git-Protocol", ""),
        }
        result = call(
            "git",
            "http-backend",
            input=self.rfile.read(size),
            env=env,
            stdout=subprocess.PIPE,
        )
        header, body = result.stdout.split(b"\r\n\r\n", 1)
        fields = dict(line.decode().split(": ", 1) for line in header.splitlines())
        self.send_response(int(fields.pop("Status", "200").split()[0]))
        for name, value in fields.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)


@contextlib.contextmanager
def serve(directory):
    handler = functools.partial(QuietServer, directory=str(directory))
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            thread.join()


def git(tree, *args):
    return output(
        "git",
        "-C",
        tree,
        "-c",
        "user.name=Fixture",
        "-c",
        "user.email=fixture@example.test",
        "-c",
        "commit.gpgSign=false",
        "-c",
        "core.hooksPath=/dev/null",
        *args,
    )


def commit_fixture(tree):
    git(tree, "add", "--all")
    git(tree, "commit", "--quiet", "--message", "Synthetic ISO fixture")
    return git(tree, "rev-parse", "HEAD")


def expose(tree, bare):
    call("git", "clone", "--quiet", "--mirror", tree, bare)


def copy_public_source(repo, core):
    core.mkdir()
    names = subprocess.check_output(
        ["git", "-C", repo, "ls-files", "--deduplicate", "-z"]
    )
    for name in names.rstrip(b"\0").split(b"\0"):
        path = Path(os.fsdecode(name))
        source = repo / path
        if name and (source.exists() or source.is_symlink()):
            (core / path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, core / path, follow_symlinks=False)


def write_restore_configuration(core, config):
    """The fixture machine with an older literal date, which the ISO moves."""
    shutil.copyfile(core / "checks/fixtures/iso-workstation.nix", config)
    committed = datetime.datetime.now(datetime.UTC).date() - datetime.timedelta(days=3)
    config.write_text(
        config.read_text().replace(
            "  networking.hotspot.enable = false;\n",
            f'  networking.hotspot.enable = false;\n  arch.snapshot = "{committed}";\n'
            "  arch.aurLock = ./aur.lock;\n",
        )
    )
    # A restore keeps the committed lock, so the machine must commit one.
    shutil.copyfile(core / "checks/fixtures/aur.lock", config.parent / "aur.lock")


def release_fixture(repo, public, port, release_asset=None):
    with tempfile.TemporaryDirectory() as staging:
        core, machine = (Path(staging) / name for name in ("core", "machine"))
        copy_public_source(repo, core)
        git(core, "init", "--quiet", "--initial-branch=main")
        version = core / "VERSION"
        release_version = version.read_bytes()
        version.write_text(RESTORE_CORE_VERSION + "\n")
        restored_core = commit_fixture(core)
        version.write_bytes(release_version)
        revision = commit_fixture(core)
        expose(core, public / "core.git")
        host_ref = f"git+http://127.0.0.1:{port}/core.git?rev={restored_core}"
        guest_ref = f"git+http://10.0.2.2:{port}/core.git?rev={revision}"
        if release_asset:
            shutil.copyfile(release_asset, public / "install.sh")
        else:
            call(
                sys.executable,
                core / "scripts/build_install_asset.py",
                public / "install.sh",
                "--ref",
                guest_ref,
            )

        machine.mkdir()
        git(machine, "init", "--quiet", "--initial-branch=main")
        config = machine / "configuration.nix"
        write_restore_configuration(core, config)
        adapter = core / "checks/fixtures/iso-prerequisite.py"
        if adapter.is_file():
            shutil.copyfile(adapter, machine / adapter.name)
        flake = machine / "flake.nix"
        flake.write_text(
            '{ inputs.nacre.url = "' + host_ref + '"; '
            "outputs = { nacre, ... }: nacre.lib.mkFlake { modules = [ ./configuration.nix ]; }; }\n"
        )
        git(machine, "add", "--all")
        call("nix", "flake", "lock", str(machine))
        lock = machine / "flake.lock"
        for file in (flake, lock):
            file.write_text(file.read_text().replace("127.0.0.1", "10.0.2.2"))
        lock_hash = hashlib.sha256(lock.read_bytes()).hexdigest()
        selected = commit_fixture(machine)
        original_flake = flake.read_text()
        original_lock = lock.read_bytes()
        flake.write_text(
            original_flake.replace(
                "{ inputs.nacre.url",
                '{ inputs.staleFixture.follows = "nacre"; inputs.nacre.url',
            )
        )
        stale = commit_fixture(machine)
        flake.write_text(original_flake)
        lock.unlink()
        missing_lock = commit_fixture(machine)
        lock.write_bytes(original_lock)
        original_config = config.read_text()
        config.write_text(original_config.replace("/home/fixture", "/home/wrong-home"))
        wrong_home = commit_fixture(machine)
        config.write_text(
            original_config.replace("restored native policy", "wrong machine revision")
        )
        failures = {
            "lock file changes": stale,
            "restore requires a committed flake.lock": missing_lock,
            "must declare /home/fixture as the login home": wrong_home,
        }
        for revision in (selected, *failures.values()):
            git(machine, "update-ref", f"refs/nacre-fixture/{revision}", revision)
        git(machine, "add", "--all")
        other = git(
            machine,
            "commit-tree",
            git(machine, "write-tree"),
            "-m",
            "Synthetic default branch",
        )
        git(machine, "update-ref", "refs/heads/main", other)
        expose(machine, public / "machine.git")
    return selected, lock_hash, failures


class Guest:
    def __init__(self, command):
        self.fd, slave = pty.openpty()
        try:
            self.process = subprocess.Popen(
                command, stdin=slave, stdout=slave, stderr=slave
            )
        finally:
            os.close(slave)
        self.pending = b""
        self.step = 0

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.process.terminate()
        self.process.wait(timeout=20)
        os.close(self.fd)

    def send(self, line):
        os.write(self.fd, line.encode() + b"\n")

    def interrupt(self):
        os.write(self.fd, b"\x03")

    def expect(self, message, timeout=180, exited=None):
        token = message.encode()
        deadline = time.monotonic() + timeout
        with selectors.DefaultSelector() as selector:
            selector.register(self.fd, selectors.EVENT_READ)
            while token not in self.pending:
                if exited and exited.encode() in self.pending:
                    error = RuntimeError(
                        f"Guest command finished before {message!r}\n{self.tail()}"
                    )
                    diagnose_download(self, self.pending)
                    raise error
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not selector.select(remaining):
                    raise RuntimeError(
                        f"Timed out waiting for {message!r}\n{self.tail()}"
                    )
                try:
                    block = os.read(self.fd, 32768)
                except OSError as error:
                    raise RuntimeError(
                        f"Guest stopped waiting for {message!r}\n{self.tail()}"
                    ) from error
                if not block:
                    raise RuntimeError(
                        f"Guest stopped waiting for {message!r}\n{self.tail()}"
                    )
                self.pending = (self.pending + block)[-262144:]
        before, self.pending = self.pending.split(token, 1)
        return before

    def tail(self):
        return log_tail(self.pending)

    def shell(self, command, timeout=120):
        self.step += 1
        token = f"NACRE_FIXTURE_OK_{self.step}"
        left, right = token[:10], token[10:]
        self.send(
            f"( {command} ); result=$?; printf '\\n%s%s:%s\\n' {left} {right} \"$result\""
        )
        transcript = self.expect(token + ":", timeout=timeout)
        if self.expect("\n").strip() != b"0":
            raise CommandFailed(transcript)
        return transcript


def guest_command(case, code, iso=None, memory=MEMORY[False]):
    command = [
        "qemu-system-x86_64",
        "-enable-kvm",
        "-cpu",
        "host",
        "-machine",
        "q35",
        "-m",
        str(memory),
        "-smp",
        str(min(os.cpu_count() or 2, 4)),
        "-display",
        "none",
        "-vga",
        "virtio",
        "-monitor",
        "none",
        "-chardev",
        "stdio,id=serial,signal=off",
        "-serial",
        "chardev:serial",
        "-nic",
        "user,model=virtio",
        "-drive",
        f"if=pflash,format=raw,readonly=on,file={code}",
        "-drive",
        f"if=pflash,format=raw,file={case / 'vars.fd'}",
        "-drive",
        f"if=none,id=target,format=qcow2,file={case / 'disk.qcow2'}",
        "-device",
        "virtio-blk-pci,drive=target,serial=nacre-fixture",
    ]
    token = case.parent / "github-token"
    if token.exists():
        command += ["-fw_cfg", f"name={TOKEN_NAME},file={token}"]
    if iso:
        command += [
            "-cdrom",
            str(iso),
            "-kernel",
            str(case.parent / "vmlinuz"),
            "-initrd",
            str(case.parent / "initramfs"),
            "-append",
            ISO_OPTIONS + " console=ttyS0,115200",
        ]
    return command


def install(guest, port, revision, public):
    guest.expect("archiso login:")
    guest.send("root")
    guest.expect("To install")
    guest.shell("stty -echo")
    hostname = "iso-restore" if revision else "iso-fresh"
    options = f"--disk /dev/vda --user {USER} --hostname {hostname}"
    if revision:
        options += f" --repo http://10.0.2.2:{port}/machine.git --revision {revision}"
    guest.send(f"bash <(curl -fsSL http://10.0.2.2:{port}/install.sh) {options}")
    guest.expect("Type ERASE /dev/vda nacre-fixture")
    next_asset = public / "next-install.sh"
    next_asset.write_text("#!/bin/sh\nexit 97\n")
    next_asset.replace(public / "install.sh")
    guest.send("ERASE /dev/vda nacre-fixture")
    guest.expect("New password:", timeout=1200)
    guest.send(PASSWORD)
    guest.expect("Retype new password:")
    guest.send(PASSWORD)
    guest.expect("Run nacre-continue to finish the workstation.", timeout=240)
    print(f"Installed base Arch for {hostname}", flush=True)
    # The serial console and passwordless sudo exist only in the disposable guest.
    serial = 'GRUB_CMDLINE_LINUX="console=tty0 console=ttyS0,115200"'
    guest.shell(
        "mount /dev/vda2 /mnt && mount /dev/vda1 /mnt/efi && "
        "install -d /mnt/etc/default/grub.d && "
        f"printf '%s\\n' {shlex.quote(serial)} > /mnt/etc/default/grub.d/10-fixture-serial.cfg && "
        "printf '%s\\n' 'Defaults:fixture verifypw=never' '%wheel ALL=(ALL:ALL) NOPASSWD: ALL' "
        "> /mnt/etc/sudoers.d/99-fixture && "
        "arch-chroot /mnt grub-mkconfig -o /boot/grub/grub.cfg && umount -R /mnt"
    )
    guest.send("poweroff")
    guest.process.wait(timeout=120)


def login(guest, hostname):
    guest.expect(f"{hostname} login:")
    guest.send(USER)
    guest.expect("Password:")
    guest.send(PASSWORD)
    guest.expect("type=session")
    time.sleep(1)
    guest.shell('test "$(id -un)" = fixture && stty -echo && sudo -n -v')
    # Give the user's Nix the token that QEMU passed, without printing it.
    raw = f"/sys/firmware/qemu_fw_cfg/by_name/{TOKEN_NAME}/raw"
    guest.shell(
        f"sudo modprobe qemu_fw_cfg && if sudo test -r {raw}; then "
        "install -d ~/.config/nix && "
        "{ grep -qs '^access-tokens' ~/.config/nix/nix.conf || "
        f"printf 'access-tokens = github.com=%s\\n' \"$(sudo cat {raw})\" >> ~/.config/nix/nix.conf; }}; fi"
    )


def version_check(patched_noctalia, log):
    """The shell command that fails when LOG records a changed package version.

    With the patched Noctalia build, a `noctalia` upgrade or downgrade passes:
    the build can follow another release than the archive date holds."""
    command = f"grep -E '\\[ALPM\\] (up|down)graded' {log}"
    if patched_noctalia:
        # The space and parenthesis keep noctalia-qs and similar names out.
        command += " | grep -Ev '\\[ALPM\\] (up|down)graded noctalia \\('"
    return f"if {command}; then exit 1; fi"


def prepare_first_plan(guest, patched_noctalia):
    """Stop the fresh case's first resume, check the mirrors, and resume again."""
    # The bootstrap archive mirrorlist must be gone before the first plan.
    guest.send("no")
    finish_resume(guest, status=1)
    guest.shell(
        "grep -q '^Server' /etc/pacman.d/mirrorlist && "
        "! grep -qE 'archive.archlinux.org|umea.archive.pkgbuild.com' /etc/pacman.d/mirrorlist"
    )
    print("Restored the live mirrorlist before the first plan", flush=True)
    # The new machine declares the live mirrors that ranked first.
    guest.shell(
        "sed -n '/^ *arch\\.mirrors = \\[$/,/^ *\\];$/p' ~/.config/nacre/configuration.nix | "
        'grep -Eq \'^ +"https://[^"]+"$\''
    )
    print("Seeded arch.mirrors from the live mirrors", flush=True)
    # The patched Noctalia build takes half an hour on the guest's cores.
    # Publish Release builds it here with --patched-noctalia; the Build
    # Patched Noctalia workflow builds it on the runner.
    if not patched_noctalia:
        guest.shell(
            "sed -i '0,/^{$/s//{\\n  desktop.noctalia.patch = false;/' ~/.config/nacre/configuration.nix && "
            "grep -Fqx '  desktop.noctalia.patch = false;' ~/.config/nacre/configuration.nix"
        )
    begin_resume(guest)


def verify_patched_noctalia(guest):
    """Fail unless pacman installed the patched build; print its log lines."""
    # Only the patched package installs the marker.
    changes = guest.shell(
        "pacman -Qo /usr/share/noctalia/nacre-source && "
        "grep -E '\\[ALPM\\] [a-z]+ noctalia \\(' /var/log/pacman.log"
    )
    for line in changes.decode(errors="replace").splitlines():
        if "[ALPM]" in line:
            print(line[line.index("[ALPM]") :].strip(), flush=True)
    print("Built and installed the patched Noctalia", flush=True)


def resume(guest, revision, lock_hash, patched_noctalia=False):
    login(guest, "iso-restore" if revision else "iso-fresh")
    guest.shell(
        "test -s /boot/initramfs-linux.img && pacman -Q linux-firmware && findmnt --mountpoint /efi"
    )
    if revision:
        guest.shell(
            'test "$(uname -r)" != "$(cat ~/.local/state/nix-config/fixture-original-kernel)"'
        )
    begin_resume(guest)
    if not revision:
        prepare_first_plan(guest, patched_noctalia)
    guest.send("CONTINUE")
    guest.expect(
        "Apply this workstation deployment?", timeout=1800, exited="NACRE_RESUME_EXIT"
    )
    print("Validated the first deployment plan", flush=True)
    guest.send("y")
    started = time.monotonic()
    transcript, status = read_resume_status(
        guest, timeout=DEPLOYMENT_LIMIT[patched_noctalia]
    )
    print(f"The first deployment took {time.monotonic() - started:.0f} s", flush=True)
    # The base and the first deployment must come from one package date, so
    # the deployment changes no installed version but the patched Noctalia.
    guest.shell(version_check(patched_noctalia, "/var/log/pacman.log"))
    if status != b"0":
        error = RuntimeError(
            f"Expected resume exit 0, got {status.decode()}\n{log_tail(transcript)}"
        )
        diagnose_download(guest, transcript, finished=True)
        raise error
    guest.shell(
        "test -f /var/lib/nix-config/bootstrap/completed && test -x ~/.nix-profile/bin/nacre && "
        'generation=$(readlink -e "$HOME/.local/state/nix/profiles/home-manager") && '
        'printf "%s\\n" "$generation" > "$HOME/.local/state/nix-config/fixture-home-generation"'
    )
    print("Completed the Arch and embedded home deployment", flush=True)
    if patched_noctalia:
        verify_patched_noctalia(guest)
    if not revision:
        # The mirrors cache package files; the archive date serves the databases.
        guest.shell(
            "grep -Eq '^CacheServer = https://' /etc/pacman.d/mirrorlist && "
            "grep -Eq '^Server = https://archive\\.archlinux\\.org/repos/' /etc/pacman.d/mirrorlist"
        )
        print("Deployed the mirrors as cache servers", flush=True)
    if revision:
        # Only the arch.snapshot line moved, to the date that the base used.
        if b"Commit configuration.nix on a branch" not in transcript:
            raise RuntimeError(f"Expected the commit hint\n{log_tail(transcript)}")
        guest.shell(
            'test "$(git -C ~/.config/nacre diff --name-only HEAD)" = configuration.nix && '
            "git -C ~/.config/nacre diff --unified=0 HEAD | grep -Ev '^(---|\\+\\+\\+) ' | grep -E '^[-+]' > /tmp/fixture-diff && "
            "test $(wc -l < /tmp/fixture-diff) = 2 && "
            "! grep -Ev '^[-+] +arch\\.snapshot = \"[0-9-]+\";$' /tmp/fixture-diff && "
            "date=$(sed -n 's/^+ *arch\\.snapshot = \"\\([0-9-]*\\)\";$/\\1/p' /tmp/fixture-diff | tr - /) && "
            'grep -Fq "Server = https://archive.archlinux.org/repos/$date/" /etc/pacman.d/mirrorlist'
        )
        print("Moved only the restored arch.snapshot to the base date", flush=True)
        guest.shell(
            "cut -d' ' -f2 ~/.local/state/nacre/last-switch | grep -q -- '-dirty$' && "
            "~/.nix-profile/bin/nacre checkhealth | grep -E '^warn +switch .*run nacre switch$'"
        )
        print("Reported the uncommitted date until the next switch", flush=True)
        guest.shell(
            f'test "$(git -C ~/.config/nacre rev-parse HEAD)" = {revision} && '
            f"echo '{lock_hash}  .config/nacre/flake.lock' | sha256sum -c && "
            f"~/.nix-profile/bin/nacre --version | grep -F 'nacre {RESTORE_CORE_VERSION} (' && "
            "pacman -Q nano && grep -Fx 'restored native policy' /etc/nacre-iso-fixture && "
            "grep -Fx 'restored home policy' ~/.config/nacre-iso-fixture"
        )
    guest.send("sudo poweroff")
    guest.process.wait(timeout=120)


def start_resume(guest):
    guest.send(
        "nacre-continue; result=$?; printf '\\n%s%s:%s\\n' NACRE_RESUME_ EXIT \"$result\""
    )


def read_resume_status(guest, timeout):
    transcript = guest.expect("NACRE_RESUME_EXIT:", timeout=timeout)
    return transcript, guest.expect("\n").strip()


def finish_resume(guest, status, timeout=120):
    transcript = guest.expect("NACRE_RESUME_EXIT:", timeout=timeout)
    if guest.expect("\n").strip() != str(status).encode():
        error = RuntimeError(f"Expected resume exit {status}\n{log_tail(transcript)}")
        diagnose_download(guest, transcript, finished=True)
        raise error


def begin_resume(guest):
    start_resume(guest)
    guest.expect(
        "type CONTINUE to plan this deployment",
        timeout=1800,
        exited="NACRE_RESUME_EXIT",
    )


def reject_revisions(guest, revision, failures):
    """Resume with each rejected machine revision, then restore the request."""
    request = "/var/lib/nix-config/bootstrap/request.json"
    guest.shell(
        f"git config --global credential.helper cache && sudo cp {request} /tmp/fixture-request.json"
    )
    for index, (reason, rejected) in enumerate(failures.items()):
        guest.shell(
            f"sudo cp /tmp/fixture-request.json {request} && sudo sed -i 's/{revision}/{rejected}/' {request}"
        )
        start_resume(guest)
        if index == 0:
            guest.expect("Username for 'http", timeout=900, exited="NACRE_RESUME_EXIT")
            guest.send(USER)
            guest.expect("Password for 'http", exited="NACRE_RESUME_EXIT")
            guest.send(PASSWORD)
        guest.expect(reason, timeout=900, exited="NACRE_RESUME_EXIT")
        finish_resume(guest, status=1)
        guest.shell("test ! -e ~/.config/nacre")
    guest.shell(f"sudo cp /tmp/fixture-request.json {request}")


def verify_recovery(guest, revision, lock_hash, failures):
    login(guest, "iso-restore")
    reject_revisions(guest, revision, failures)
    # The rejected resumes prepared Nix; the next plan is the first launcher use.
    prefetch_launcher(guest)
    begin_resume(guest)
    identity = "lsblk --noheadings --raw --output PTUUID,PARTUUID /dev/vda"
    checkout = (
        f'test "$(git -C ~/.config/nacre rev-parse HEAD)" = {revision} && '
        f"echo '{lock_hash}  .config/nacre/flake.lock' | sha256sum -c && "
        "test ! -e /var/lib/nix-config/bootstrap/completed"
    )
    guest.interrupt()
    guest.expect("installation interrupted", exited="NACRE_RESUME_EXIT")
    finish_resume(guest, status=130)
    record = "~/.local/state/nix-config/fixture-partitions"
    guest.shell(f"{checkout} && {identity} > {record}")
    print("Preserved the pinned checkout after interruption", flush=True)
    # Any other change to the selected revision stops before the plan.
    guest.shell("echo '# operator edit' >> ~/.config/nacre/configuration.nix")
    start_resume(guest)
    guest.expect(
        "restore the committed machine files before continuing",
        timeout=900,
        exited="NACRE_RESUME_EXIT",
    )
    finish_resume(guest, status=1)
    guest.shell("sed -i '$d' ~/.config/nacre/configuration.nix")
    print("Refused a checkout change other than the date", flush=True)
    begin_resume(guest)
    guest.send("CONTINUE")
    guest.expect(
        "ISO fixture preparation is missing", timeout=1800, exited="NACRE_RESUME_EXIT"
    )
    finish_resume(guest, status=1)
    guest.shell(
        f"{checkout} && {identity} | cmp - {record} && "
        "sudo touch /var/lib/nix-config/iso-fixture-ready"
    )
    hook = "/etc/pacman.d/hooks/99-nacre-fixture-kernel.hook"
    helper = "/usr/local/bin/nacre-fixture-kernel-gate"
    script = (
        '#!/bin/sh\ndir="/usr/lib/modules/$(uname -r)"\n'
        '[ ! -d "$dir" ] || mv "$dir" /usr/lib/modules/nacre-fixture-pending\n'
    )
    definition = (
        "[Trigger]\nOperation = Install\nType = Package\nTarget = nano\n\n"
        f"[Action]\nWhen = PostTransaction\nExec = {helper}\n"
    )
    guest.shell(
        "uname -r > ~/.local/state/nix-config/fixture-original-kernel && "
        "sudo install -d /etc/pacman.d/hooks && "
        f"printf %s {shlex.quote(script)} | sudo tee {helper} >/dev/null && "
        f"sudo chmod 755 {helper} && printf %s {shlex.quote(definition)} | sudo tee {hook} >/dev/null"
    )
    begin_resume(guest)
    guest.send("CONTINUE")
    guest.expect(
        "Apply this workstation deployment?", timeout=1800, exited="NACRE_RESUME_EXIT"
    )
    guest.send("y")
    guest.expect(
        "reboot into the installed kernel, then run nacre-continue again",
        timeout=2700,
        exited="NACRE_RESUME_EXIT",
    )
    finish_resume(guest, status=1)
    guest.shell(
        "if test -d /usr/lib/modules/nacre-fixture-pending; then "
        'sudo mv /usr/lib/modules/nacre-fixture-pending "/usr/lib/modules/$(uname -r)"; fi && '
        f"sudo rm {hook} {helper} && pacman -Q nano linux-lts && "
        f"{checkout} && {identity} | cmp - {record}"
    )
    print(
        "Preserved the pinned checkout and disk through both prerequisite failures",
        flush=True,
    )
    # Boot the newly installed native kernel without changing the machine flake.
    guest.shell(
        "sudo mv /boot/vmlinuz-linux /boot/.nacre-fixture-vmlinuz && "
        "sudo grub-mkconfig -o /boot/grub/grub.cfg && "
        "sudo mv /boot/.nacre-fixture-vmlinuz /boot/vmlinuz-linux"
    )
    guest.send("sudo poweroff")
    guest.process.wait(timeout=120)


def verify_reboot(guest, revision):
    login(guest, "iso-restore" if revision else "iso-fresh")
    guest.shell(
        "test -f /var/lib/nix-config/bootstrap/completed && "
        "for i in $(seq 60); do pgrep -u fixture -x Hyprland >/dev/null && break; sleep 2; done && "
        "pgrep -u fixture -x Hyprland && uwsm check is-active && "
        "systemctl --user is-active graphical-session.target && "
        'readlink -e "$HOME/.local/state/nix/profiles/home-manager" | '
        'cmp - "$HOME/.local/state/nix-config/fixture-home-generation"',
        timeout=180,
    )
    if revision:
        guest.shell(
            'test "$(tr " " "\\n" < /proc/cmdline | grep -Fxc nacre_fixture=restored)" = 1'
        )
        guest.shell(
            "lsblk --noheadings --raw --output PTUUID,PARTUUID /dev/vda | cmp - ~/.local/state/nix-config/fixture-partitions"
        )
    guest.send("sudo poweroff")
    guest.process.wait(timeout=120)


def run(repo, iso, firmware, variables, mode, release_asset, patched_noctalia=False):
    if not os.access("/dev/kvm", os.R_OK | os.W_OK):
        raise RuntimeError("The installer VM needs access to /dev/kvm")
    with iso.open("rb") as image:
        if hashlib.file_digest(image, "sha256").hexdigest() != ISO_SHA256:
            raise RuntimeError("The Arch ISO does not match the pinned SHA-256")
    with tempfile.TemporaryDirectory(prefix="nacre-iso-test-") as directory:
        work = Path(directory)
        if token := os.environ.get(TOKEN_ENV):
            (work / "github-token").write_text(token)
            (work / "github-token").chmod(0o600)
        public = work / "release"
        public.mkdir()
        for member, name in (
            ("vmlinuz-linux", "vmlinuz"),
            ("initramfs-linux.img", "initramfs"),
        ):
            with (work / name).open("wb") as file:
                call("bsdtar", "-xOf", iso, f"{ISO_BOOT}/{member}", stdout=file)
        with serve(public) as port:
            selected, lock_hash, failures = release_fixture(
                repo, public, port, release_asset
            )
            install_asset = (public / "install.sh").read_bytes()
            cases = {"fresh": None, "restore": selected}
            if mode:
                cases = {mode: cases[mode]}
            for name, revision in cases.items():
                # The restore case ignores --patched-noctalia.
                patched = patched_noctalia and not revision
                memory = MEMORY[patched]
                print(
                    f"Install and boot {name} workstation: guest memory {memory} MB, "
                    f"first deployment limit {DEPLOYMENT_LIMIT[patched]} s",
                    flush=True,
                )
                case = work / name
                case.mkdir()
                shutil.copyfile(variables, case / "vars.fd")
                call(
                    "qemu-img",
                    "create",
                    "-q",
                    "-f",
                    "qcow2",
                    case / "disk.qcow2",
                    "64G",
                )
                (public / "install.sh").write_bytes(install_asset)
                with Guest(guest_command(case, firmware, iso, memory)) as guest:
                    install(guest, port, revision, public)
                if revision:
                    with Guest(guest_command(case, firmware, memory=memory)) as guest:
                        verify_recovery(guest, revision, lock_hash, failures)
                with Guest(guest_command(case, firmware, memory=memory)) as guest:
                    resume(guest, revision, lock_hash, patched)
                with Guest(guest_command(case, firmware, memory=memory)) as guest:
                    verify_reboot(guest, revision)
                (case / "disk.qcow2").unlink()
                print(f"Verified {name} workstation", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--iso", type=Path, required=True)
    parser.add_argument("--firmware", type=Path, required=True)
    parser.add_argument("--variables", type=Path, required=True)
    parser.add_argument("--mode", choices=("fresh", "restore"))
    parser.add_argument("--release-asset", type=Path)
    parser.add_argument(
        "--patched-noctalia",
        action="store_true",
        help="build the patched Noctalia in the fresh case's first deployment",
    )
    args = parser.parse_args()
    run(
        args.repo,
        args.iso,
        args.firmware,
        args.variables,
        args.mode,
        args.release_asset,
        args.patched_noctalia,
    )
