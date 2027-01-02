# pyright: standard
"""The speech program with stand-ins for the recorder and the recognizer.

No test opens a microphone. Each test starts the program as systemd does, with
the listening socket as file 3, and asks /proc whether the recorder is gone.
"""

import contextlib
import itertools
import json
import os
import shutil
import signal
import socket
import socketserver
import statistics
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any

from testing import read_calls, running

INPUTS = json.loads(os.environ["TEST_INPUTS"])
SECRET = "SPOKEN-MARKER"

# Each block holds one value, so the recognizer sees a block that is missing.
# Like PipeWire, it drops a block that nobody takes in time. Like `pw-record`,
# it goes on without a reader when it inherits an ignored SIGPIPE, which Python
# hides: so a shell looks first.
RECORDER = f"""#!{shutil.which("sh")}
''':'
SIGNALS=$(while read -r name value; do
  [ "$name" != SigIgn: ] || echo "$value"
done </proc/$$/status) exec {sys.executable} "$0"
'''
import json, os, signal, struct, sys, time
mode = os.environ["RECORDER"]
ignored = int(os.environ["SIGNALS"], 16) >> signal.SIGPIPE - 1 & 1
with open(os.environ["RECORDS"], "a") as log:
    log.write(json.dumps({{"pid": os.getpid()}}) + "\\n")
if mode == "fails":
    raise SystemExit(1)
if mode == "stubborn":
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
if not ignored:
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)
os.set_blocking(1, False)
start = time.monotonic()
for block in range(10_000):
    value = 3 if mode == "quiet" else 1000 + 50 * block
    try:
        os.write(1, struct.pack("<h", value) * 2048)
    except (BlockingIOError, BrokenPipeError):
        pass
    time.sleep(max(0, start + (block + 1) * 2048 / 48000 - time.monotonic()))
"""

RUNTIME = """
import os, time
mode = os.environ["RECOGNIZER"]
if mode == "slow":
    # Without a child, this is an error: the recorder must run before the import.
    os.waitid(os.P_ALL, 0, os.WEXITED | os.WNOHANG | os.WNOWAIT)
    time.sleep(0.3)
    begin = time.monotonic()
    sum(range(10_000_000))
    speed = 10_000_000 / (time.monotonic() - begin)
    # One call in C for 2.5 s: no other thread runs, and the sound must wait.
    sum(range(int(2.5 * speed)))
if mode == "broken":
    time.sleep(0.5)
    raise ImportError(os.environ["SECRET"])
if mode == "crash":
    time.sleep(0.5)
    os.abort()


class Stream:
    def accept_waveform(self, rate, samples):
        blocks = (samples[: len(samples) // 2048 * 2048] * 32768).reshape(-1, 2048)
        values = [1000 + 50 * block for block in range(len(blocks))]
        whole = rate == 48000 and blocks[:, 0].round().astype(int).tolist() == values
        text = "这周还有哪些工作" if whole else "a block is missing"
        self.result = type("Result", (), {"text": f" {text}{os.environ['SECRET']}"})


class OfflineRecognizer:
    @classmethod
    def from_fixture(cls, model, tokens, language, num_threads):
        assert open(model).read() == "model" and language == "zh"
        return cls()

    def create_stream(self):
        return Stream()

    def decode_stream(self, stream):
        if mode == "raises":
            raise ValueError(stream.result.text)
"""


class Compositor(socketserver.ThreadingUnixStreamServer):
    """The part of Hyprland that tells its clients of a session lock."""

    daemon_threads = True

    def __init__(self, path, interface="hyprland_lock_notifier_v1"):
        super().__init__(str(path), Display)
        self.interface = interface.encode() + b"\0"
        self.is_locked = False
        self.stalls = False
        self.watchers = []
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def lock(self, locked):
        self.is_locked = locked
        for watcher in self.watchers:
            watcher.event(watcher.notification, 0 if locked else 1)


class Display(socketserver.StreamRequestHandler):
    """Each request has its target, its number, its size and its arguments."""

    def event(self, source, number, *values):
        body = struct.pack(f"={len(values)}I", *values)
        self.wfile.write(struct.pack("=II", source, 8 + len(body) << 16 | number))
        self.wfile.write(body)

    def handle(self):
        server: Any = self.server
        registry = notifier = None
        while header := self.rfile.read(8):
            target, word = struct.unpack("=II", header)
            body = self.rfile.read((word >> 16) - 8)
            new = struct.unpack("=I", body[-4:])[0]
            match target, word & 0xFFFF:
                case 1, 1:
                    registry = new
                    name = server.interface
                    text = struct.pack("=II", 7, len(name)) + name
                    text += bytes(-len(name) % 4) + struct.pack("=I", 1)
                    size = 8 + len(text) << 16
                    self.wfile.write(struct.pack("=II", registry, size) + text)
                case 1, 0:
                    # Events that go on, and never the answer.
                    while server.stalls:
                        self.event(1, 1, 0)
                        time.sleep(0.05)

                    self.event(new, 0, 0)
                case target, 0 if target == registry:
                    notifier = new
                case target, 1 if target == notifier:
                    self.notification = new
                    server.watchers.append(self)
                    if server.is_locked:
                        self.event(new, 0)

        if self in server.watchers:
            server.watchers.remove(self)


LAUNCHER = """
import json, os, sys
os.dup2(int(sys.argv[1]), 3)
sys.path[:0] = json.loads(sys.argv[2])
from pathlib import Path
from testing import load_module
program = load_module("speech", Path(sys.argv[3]))
for name, value in json.loads(sys.argv[5]).items():
    assert hasattr(program, name)
    setattr(program, name, value)
program.start([sys.argv[4]])
"""


class SpeechTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.model = {"kind": "fixture", "files": {}, "options": {"language": "zh"}}
        for name in ("model", "tokens"):
            self.model["files"][name] = self.prepared(name)

        recorder = self.root / "pw-record"
        recorder.write_text(RECORDER)
        recorder.chmod(0o755)
        (self.root / "fakes").mkdir()
        (self.root / "fakes/sherpa_onnx.py").write_text(RUNTIME)
        self.path = self.root / "speech.sock"
        self.compositor = Compositor(self.root / "wayland-9")
        self.addCleanup(self.compositor.server_close)
        self.addCleanup(self.compositor.shutdown)

    def prepared(self, name):
        """A file and its receipt, as modules/ai/prepare.py leaves them."""
        path = self.root / name
        path.write_text(name)
        info = path.stat()
        file = {"repository": "r", "revision": "1", "file": name, "sha256": "0"}
        times = f"{int(info.st_mtime)}:{int(info.st_ctime)}"
        receipt = [
            *file.values(),
            f"{info.st_dev}:{info.st_ino}:{info.st_size}:{times}",
        ]
        Path(f"{path}.nix-config-receipt").write_text("\n".join(receipt) + "\n")

        return {**file, "path": str(path)}

    def start(
        self, recorder="speech", recognizer="", secret="", leaves_after=b"", **limits
    ):
        """Connect, as the panel does, and then start the program. The client can
        be gone before the program reads its lines."""
        settings = self.root / "settings.json"
        settings.write_text(
            json.dumps(
                {
                    "recorder": str(self.root / "pw-record"),
                    "timeout": shutil.which("timeout"),
                    "model": self.model,
                }
            )
        )
        listener = socket.socket(socket.AF_UNIX)
        listener.bind(str(self.path))
        listener.listen()
        self.addCleanup(listener.close)
        client = self.connect()
        if leaves_after:
            client.sendall(leaves_after)
            client.shutdown(socket.SHUT_RDWR)

        self.output = self.enterContext(tempfile.TemporaryFile())
        self.before = set(self.root.rglob("*"))
        modules = [str(self.root / "fakes"), os.environ["PYTHONPATH"]]
        self.program = subprocess.Popen(
            [
                *(sys.executable, "-I", "-B", "-c", LAUNCHER, str(listener.fileno())),
                *(json.dumps(modules), INPUTS["speech"], str(settings)),
                json.dumps(limits),
            ],
            env={
                "LISTEN_FDS": "1",
                "RECORDER": recorder,
                "RECORDS": str(self.root / "records"),
                "RECOGNIZER": recognizer,
                "SECRET": secret,
                "XDG_RUNTIME_DIR": str(self.root),
                "WAYLAND_DISPLAY": "wayland-9",
            },
            pass_fds=[listener.fileno()],
            stdout=self.output,
            stderr=self.output,
        )
        self.addCleanup(self.program.wait, 10)
        self.addCleanup(self.program.kill)

        return client

    def connect(self):
        client = socket.socket(socket.AF_UNIX)
        client.connect(str(self.path))
        client.settimeout(10)
        self.addCleanup(client.close)
        self.lines = client.makefile("r", encoding="utf-8")
        self.addCleanup(self.lines.close)

        return client

    def say(self, client, action):
        client.sendall(json.dumps({"do": action}).encode() + b"\n")

    def read(self, kind):
        """The messages up to the first one of the kind, each with its time."""
        messages = []
        for line in self.lines:
            messages.append({**json.loads(line), "at": time.monotonic()})
            if messages[-1]["is"] == kind:
                return messages

        self.fail(f"no {kind}: {messages}")

    def recorders(self):
        return read_calls(self.root / "records")

    def assert_closed(self, seconds):
        """Each recorder ends within the time."""
        records = self.recorders()
        self.assertGreater(len(records), 0)
        deadline = time.monotonic() + seconds
        while any(running(record["pid"]) for record in records):
            self.assertLess(time.monotonic(), deadline, "the microphone is open")
            time.sleep(0.01)

    def record(self, client, blocks=10):
        """Listen until the recorder gave so many blocks."""
        self.say(client, "listen")
        messages = self.read("mic")
        for _ in range(blocks):
            messages += self.read("level")

        return messages

    def test_speech_becomes_levels_and_traditional_chinese(self):
        client = self.start()
        messages = self.record(client, 20)
        self.say(client, "stop")
        messages += self.read("text")
        kinds = [message["is"] for message in messages if message["is"] != "level"]
        self.assertEqual(kinds, ["mic", "mic", "text"])
        switches = [message["on"] for message in messages if message["is"] == "mic"]
        self.assertEqual(switches, [True, False])
        self.assertEqual(messages[-1]["text"], "這週還有哪些工作")
        self.assertFalse(messages[-1]["stopped"])
        self.assert_closed(0)
        levels = [message for message in messages if message["is"] == "level"]
        values = [message["value"] for message in levels]
        self.assertEqual(values, sorted(set(values)))
        self.assertAlmostEqual(values[0], 1000 / 32768, places=3)
        steps = [
            after["at"] - before["at"] for before, after in itertools.pairwise(levels)
        ]
        self.assertTrue(0.033 <= statistics.median(steps) <= 0.045, steps)

    def test_a_cold_start_loses_no_sound(self):
        client = self.start(recognizer="slow")
        self.record(client, 80)
        self.say(client, "stop")
        self.assertEqual(self.read("text")[-1]["text"], "這週還有哪些工作")

    def test_a_short_or_silent_recording_gives_nothing(self):
        client = self.start(recorder="quiet")
        self.record(client, 1)
        self.say(client, "stop")
        self.assertEqual(self.read("nothing")[-1]["why"], "short")
        self.record(client, 10)
        self.say(client, "stop")
        self.assertEqual(self.read("nothing")[-1]["why"], "silence")

    def test_the_limit_closes_the_microphone_and_marks_the_text(self):
        client = self.start(HOLD_SECONDS=1)
        self.record(client, 1)
        messages = self.read("text")
        self.assertIn(False, [message.get("on") for message in messages])
        self.assertTrue(messages[-1]["stopped"])
        self.assert_closed(0)

    def test_no_model_and_no_recorder_open_no_microphone(self):
        for broken, code in (
            (lambda: (self.root / "pw-record").unlink(), "no-microphone"),
            (lambda: setattr(self.compositor, "stalls", True), "no-lock-state"),
            (lambda: setattr(self.compositor, "stalls", False), "no-microphone"),
            (
                lambda: setattr(self.compositor, "interface", b"wl_seat\0"),
                "no-lock-state",
            ),
            (lambda: (self.root / "wayland-9").unlink(), "no-lock-state"),
            (lambda: (self.root / "tokens").write_text("longer text"), "changed-model"),
            (lambda: (self.root / "tokens").unlink(), "changed-model"),
            (lambda: setattr(self, "model", None), "no-model"),
        ):
            with self.subTest(code):
                broken()
                self.path.unlink(missing_ok=True)
                self.say(self.start(), "listen")
                messages = self.read("error")
                self.assertEqual([message["is"] for message in messages], ["error"])
                self.assertEqual(messages[0]["code"], code)
                self.assertEqual(self.recorders(), [])

    def test_a_recorder_that_ends_is_an_error(self):
        client = self.start(recorder="fails")
        self.say(client, "listen")
        messages = self.read("error")
        switches = [message["on"] for message in messages if message["is"] == "mic"]
        self.assertEqual(switches, [True, False])
        self.assertEqual(messages[-1]["code"], "no-microphone")

    def test_a_drop_gives_no_text_and_the_next_recording_works(self):
        client = self.start()
        self.record(client)
        self.say(client, "drop")
        self.read("mic")
        self.assert_closed(0)
        self.record(client)
        self.say(client, "stop")
        kinds = [message["is"] for message in self.read("text")]
        self.assertEqual([kind for kind in kinds if kind != "level"], ["mic", "text"])

    def test_a_lost_client_closes_the_microphone_and_the_program_ends_idle(self):
        client = self.start(IDLE_SECONDS=1)
        self.record(client)
        client.shutdown(socket.SHUT_RDWR)
        self.assert_closed(1)
        self.assertEqual(self.program.wait(5), 0)

    def test_a_client_that_left_opens_no_microphone(self):
        listen = b'{"do":"listen"}\n'
        self.start(leaves_after=listen * 2)
        time.sleep(1)
        self.assertFalse(any(running(call["pid"]) for call in self.recorders()))
        self.record(self.connect(), 1)

    def test_a_lock_of_the_session_drops_the_recording(self):
        client = self.start()
        self.record(client)
        self.compositor.lock(True)
        messages = self.read("nothing")
        self.assertEqual(messages[-1]["why"], "locked")
        self.assertFalse(messages[-2]["on"])
        self.assert_closed(0)
        # While it is locked, nothing records.
        self.say(client, "stop")
        self.say(client, "listen")
        self.assertEqual([m["is"] for m in self.read("nothing")], ["nothing"])
        self.assertEqual(len(self.recorders()), 1)
        self.compositor.lock(False)
        self.record(client)
        self.say(client, "stop")
        self.read("text")
        # Without a recording, the program does not watch the session.
        self.assertEqual(self.compositor.watchers, [])

    def test_a_second_client_gets_no_speech(self):
        client = self.start()
        self.record(client, 1)
        first = self.lines
        self.connect()
        self.assertEqual(self.read("error")[-1]["code"], "busy")
        self.lines = first
        self.read("level")

    def test_the_microphone_closes_when_the_program_ends_or_hangs(self):
        for name, recorder, end, seconds in (
            ("stops", "speech", signal.SIGTERM, 1),
            ("dies", "speech", signal.SIGKILL, 1),
            ("stops", "stubborn", signal.SIGTERM, 3),
            # Nobody reads, and only the limit of the recorder is left.
            ("hangs", "speech", signal.SIGSTOP, 3),
            ("hangs", "stubborn", signal.SIGSTOP, 4),
        ):
            with self.subTest(name, recorder=recorder):
                self.path.unlink(missing_ok=True)
                (self.root / "records").unlink(missing_ok=True)
                self.record(self.start(recorder=recorder, CLOSE_SECONDS=2), 5)
                self.program.send_signal(end)
                self.assert_closed(seconds)

    def test_the_microphone_closes_when_the_recognizer_fails(self):
        # An abort takes the whole program, as a fault in a C++ library does.
        for recognizer in ("broken", "crash"):
            with self.subTest(recognizer):
                self.path.unlink(missing_ok=True)
                (self.root / "records").unlink(missing_ok=True)
                client = self.start(recognizer=recognizer)
                self.say(client, "listen")
                messages = [json.loads(line) for line in self.until_end(client)]
                self.assert_closed(1)
                if recognizer == "broken":
                    self.assertEqual(messages[-1]["code"], "failed")

    def until_end(self, client):
        """The lines until an error or the end of the program."""
        with contextlib.suppress(OSError):
            for line in self.lines:
                yield line
                if '"error"' in line:
                    return

    def test_no_spoken_text_leaves_the_program_but_to_the_client(self):
        for recognizer in ("", "raises", "broken"):
            with self.subTest(recognizer):
                self.path.unlink(missing_ok=True)
                client = self.start(recognizer=recognizer, secret=SECRET)
                self.say(client, "listen")
                if recognizer != "broken":
                    for _ in range(10):
                        self.read("level")

                    self.say(client, "stop")

                answer = self.read("error" if recognizer else "text")[-1]
                self.assertEqual(SECRET in json.dumps(answer), not recognizer)
                self.program.terminate()
                self.program.wait(5)
                self.output.seek(0)
                logged = self.output.read().decode()
                self.assertNotIn(SECRET, logged)
                self.assertIn("error: failed" if recognizer else "recorded", logged)
                created = set(self.root.rglob("*")) - self.before
                self.assertLessEqual(created, {self.root / "records"})


if __name__ == "__main__":
    unittest.main()
