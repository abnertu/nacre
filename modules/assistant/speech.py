"""Turn speech into text for the panel of the assistant.

systemd starts this program at a connection to its socket. The program records
while the panel asks for it, holds the sound in memory and answers with the
text. It writes no file and logs no text.

The microphone must close on each path. This program ends the recorder and waits
until it is gone. If this program hangs, `timeout` ends the recorder. If this
program dies, its socket closes and systemd stops the rest of the unit. A lock of
the session ends the recording too.
"""

from __future__ import annotations

import contextlib
import importlib
import json
import math
import os
import select
import signal
import socket
import struct
import subprocess
import sys
import time
from array import array
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from types import FrameType
from typing import Any, NoReturn, TypedDict, cast

HOLD_SECONDS = 28.0
"""sherpa-onnx drops all sound after 30 seconds for a Whisper model."""
CLOSE_SECONDS = 30.0
"""The limit of the recorder itself, for the case that this program hangs."""
SHORT_SECONDS = 0.3
END_SECONDS = 1.5
"""How long the recorder may take to end before a stronger signal."""
IDLE_SECONDS = 300.0
SEND_SECONDS = 1.0
LOCK_SECONDS = 1.0
"""How long the compositor may take to say whether the session is locked."""
SILENCE_LEVEL = 0.005
"""Without a block over this level, nobody spoke. A guess until a test with the
microphone of a user."""
RATE = 48_000
BLOCK_BYTES = 4096
"""One write of `pw-record`: 43 ms."""
BUFFER_BYTES = 1 << 20
"""The sound that waits while the import of the runtime holds this program.
PipeWire drops what does not fit."""
LINE_BYTES = 65_536
THREADS = 4


class ModelFile(TypedDict):
    """One file, as the preparation of a model records it in its receipt."""

    repository: str
    revision: str
    file: str
    sha256: str
    path: str


class Model(TypedDict):
    """A recognizer of sherpa-onnx: `OfflineRecognizer.from_<kind>` takes the
    files by the names of its arguments, and the options."""

    kind: str
    files: dict[str, ModelFile]
    options: dict[str, Any]


class Settings(TypedDict):
    recorder: str
    timeout: str
    model: Model | None


class Failure(Exception):
    """An error that the panel shows in its language. The code goes to the log."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def log(text: str) -> None:
    print(text, file=sys.stderr, flush=True)


def check_model(model: Model | None) -> Model:
    """Return the model when each file is the one that the preparation verified."""
    if model is None:
        raise Failure("no-model")

    for file in model["files"].values():
        path = Path(file["path"])
        try:
            info = path.stat()
            receipt = Path(f"{path}.nix-config-receipt").read_text("utf-8")
        except OSError:
            receipt, info = "", None

        # The format of modules/ai/prepare.py.
        identity = (file["repository"], file["revision"], file["file"], file["sha256"])
        if info is None or receipt.splitlines() != [
            *identity,
            f"{info.st_dev}:{info.st_ino}:{info.st_size}"
            f":{int(info.st_mtime)}:{int(info.st_ctime)}",
        ]:
            raise Failure("changed-model")

    return model


class Recognizer:
    """The model. The first use loads it and the libraries, which takes seconds."""

    def __init__(self, model: Model) -> None:
        self.model = model
        self.engine: Any = None
        self.numpy: Any = None
        self.converter: Any = None

    def load(self) -> None:
        if self.engine is not None:
            return

        self.numpy = importlib.import_module("numpy")
        runtime = importlib.import_module("sherpa_onnx")
        # Premura writes its replies with the same conversion.
        self.converter = importlib.import_module("opencc").OpenCC("s2tw")
        create = getattr(runtime.OfflineRecognizer, f"from_{self.model['kind']}")
        self.engine = create(
            **{name: file["path"] for name, file in self.model["files"].items()},
            **self.model["options"],
            num_threads=THREADS,
        )

    def write(self, sound: bytes) -> str:
        self.load()
        samples = self.numpy.frombuffer(sound, "<i2").astype("float32") / 32768
        stream = self.engine.create_stream()
        # sherpa-onnx converts the rate to the one of the model.
        stream.accept_waveform(RATE, samples)
        self.engine.decode_stream(stream)

        return str(self.converter.convert(stream.result.text)).strip()


def request(target: int, opcode: int, *arguments: int | str) -> bytes:
    """Encode one Wayland request."""
    body = b""
    for argument in arguments:
        if isinstance(argument, int):
            body += struct.pack("=I", argument)
        else:
            text = argument.encode() + b"\0"
            body += struct.pack("=I", len(text)) + text + bytes(-len(text) % 4)

    return struct.pack("=II", target, (8 + len(body)) << 16 | opcode) + body


class SessionLock:
    """Whether the session is locked, as Hyprland itself tells its clients.

    Each locker counts, and a lock arrives as an event. This program asks, and not
    the panel, because this program holds the microphone. Without an answer, the
    microphone stays closed.
    """

    DISPLAY, REGISTRY, LISTED, NOTIFIER, NOTIFICATION, ASKED = range(1, 7)
    INTERFACE = "hyprland_lock_notifier_v1"

    def __init__(self) -> None:
        self.locked = False
        self.ready = False
        self.found = False
        self.received = b""
        self.connection = socket.socket(socket.AF_UNIX)
        self.connection.settimeout(LOCK_SECONDS)
        deadline = time.monotonic() + LOCK_SECONDS
        try:
            runtime = Path(os.environ["XDG_RUNTIME_DIR"])
            self.connection.connect(str(runtime / os.environ["WAYLAND_DISPLAY"]))
            # wl_display.get_registry, and wl_display.sync for the end of its list
            self.connection.sendall(
                request(self.DISPLAY, 1, self.REGISTRY)
                + request(self.DISPLAY, 0, self.LISTED)
            )
            while not self.ready:
                # One limit for the whole answer, not for each part of it.
                if (left := deadline - time.monotonic()) <= 0:
                    raise Failure("no-lock-state")

                self.connection.settimeout(left)
                self.read()
        except (KeyError, OSError, Failure):
            self.connection.close()

            raise Failure("no-lock-state") from None

    def read(self) -> None:
        """Take the events that are there, and wait for one without any."""
        try:
            data = self.connection.recv(LINE_BYTES)
        except OSError:
            data = b""

        if not data:
            raise Failure("no-lock-state")

        self.received += data
        while len(self.received) >= 8:
            source, word = struct.unpack_from("=II", self.received)
            size = word >> 16
            if size < 8:
                raise Failure("no-lock-state")

            if len(self.received) < size:
                return

            body, self.received = self.received[8:size], self.received[size:]
            self.take(source, word & 0xFFFF, body)

    def take(self, source: int, event: int, body: bytes) -> None:
        match source, event:
            # wl_display.error
            case self.DISPLAY, 0:
                raise Failure("no-lock-state")
            # wl_registry.global: number, interface, version
            case self.REGISTRY, 0:
                number, length = struct.unpack_from("=II", body)
                if body[8 : 7 + length].decode() == self.INTERFACE:
                    self.found = True
                    # The answer to the sync comes after the event of a lock that
                    # is there already.
                    self.connection.sendall(
                        request(
                            self.REGISTRY, 0, number, self.INTERFACE, 1, self.NOTIFIER
                        )
                        + request(self.NOTIFIER, 1, self.NOTIFICATION)
                        + request(self.DISPLAY, 0, self.ASKED)
                    )
            case self.LISTED, 0 if not self.found:
                raise Failure("no-lock-state")
            case self.NOTIFICATION, 0:
                self.locked = True
            case self.NOTIFICATION, 1:
                self.locked = False
            case self.ASKED, 0:
                self.ready = True
            case _:
                pass


class Recorder:
    """The open microphone: `pw-record` below `timeout`, in a process group."""

    def __init__(self, settings: Settings) -> None:
        command = [
            settings["timeout"],
            "--kill-after=1",
            str(CLOSE_SECONDS),
            settings["recorder"],
            "--raw",
            f"--rate={RATE}",
            "--channels=1",
            "--format=s16",
            "-",
        ]
        if not os.access(settings["recorder"], os.X_OK):
            raise Failure("no-microphone")

        self.sound = bytearray()
        self.peak = 0.0
        self.measured = 0
        self.started = time.monotonic()
        # A pipe holds 0.7 s, and the kernel refuses a larger one when the pipes of
        # the account hold 64 MB together. A socket has no such limit.
        self.output, theirs = socket.socketpair()
        self.output.setblocking(False)
        theirs.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, BUFFER_BYTES)
        with theirs:
            # Popen gives SIGPIPE its default action back, which Python ignores.
            self.process = subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=theirs.fileno(),
                process_group=0,
            )

    def read(self) -> bool:
        """Take the sound that is there. False at the end of the recorder."""
        try:
            data = self.output.recv(BUFFER_BYTES)
        except BlockingIOError:
            return True

        self.sound += data

        return data != b""

    def levels(self) -> list[float]:
        """The loudness of each complete block that is new: its RMS, 0 to 1."""
        levels: list[float] = []
        while len(self.sound) - self.measured >= BLOCK_BYTES:
            end = self.measured + BLOCK_BYTES
            block = array("h", bytes(self.sound[self.measured : end]))
            levels.append(math.sqrt(math.sumprod(block, block) / len(block)) / 32768)
            self.measured = end

        self.peak = max([self.peak, *levels])

        return levels

    def drain(self) -> bool:
        """Whether the socket closed in time, so that no process records."""
        deadline = time.monotonic() + END_SECONDS
        while (left := deadline - time.monotonic()) > 0:
            if select.select([self.output], [], [], left)[0] and not self.read():
                return True

        return False

    def end(self) -> None:
        """Close the microphone and return when the recorder is gone."""
        if self.process.returncode is not None:
            return

        # Nobody reaped the process yet, so it and its group keep their number.
        # `timeout` passes the signal on. The last sound is still on its way.
        os.kill(self.process.pid, signal.SIGTERM)
        closed = self.drain()
        os.killpg(self.process.pid, signal.SIGKILL)

        if not closed and not self.drain():
            # The end of this program stops the unit, and with it the recorder.
            raise RuntimeError("the recorder did not end")

        self.process.wait()
        self.output.close()


class Speech:
    """The one client, the microphone and the work on the last recording."""

    def __init__(self, listener: socket.socket, settings: Settings) -> None:
        self.listener = listener
        self.settings = settings
        self.recognizer: Recognizer | None = None
        self.recorder: Recorder | None = None
        # It is connected while the microphone is open.
        self.lock: SessionLock | None = None
        self.client: socket.socket | None = None
        self.received = b""
        # One thread, so a dropped recording ends before the next one starts.
        self.executor = ThreadPoolExecutor(1)
        self.loading: Future[None] | None = None
        self.writing: Future[str] | None = None
        self.seconds = 0.0
        self.stopped = False
        self.bell, self.ring = os.pipe()
        self.idle_since = time.monotonic()

    def run(self) -> None:
        """Serve until nobody was connected for the idle time."""
        while (left := self.time_left()) is None or left > 0:
            sources: list[Any] = [self.listener, self.bell]
            if self.client is not None:
                sources.append(self.client)

            if self.recorder is not None:
                sources.append(self.recorder.output)

            if self.lock is not None:
                sources.append(self.lock.connection)

            ready = select.select(sources, [], [], left)[0]
            # Before the client: a release at the same moment sends nothing.
            if self.lock is not None and self.lock.connection in ready:
                self.look(self.lock)

            # First the old client, which can leave just before a new one comes.
            if self.client in ready:
                self.take()

            if self.recorder is not None and self.recorder.output in ready:
                self.hear(self.recorder)

            if self.bell in ready:
                os.read(self.bell, 64)
                self.finish()

            if self.listener in ready:
                self.accept()

            self.limit()

    def exit(self, _signal: int, _frame: FrameType | None) -> NoReturn:
        """End at once. Python swallows an exception that a signal raises while it
        frees an object, and the program would go on."""
        if self.recorder is not None and self.recorder.process.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(self.recorder.process.pid, signal.SIGKILL)

        os._exit(0)

    def time_left(self) -> float | None:
        """Seconds until the next limit: the end of a recording or of the program."""
        if self.recorder is not None:
            return max(0.001, self.recorder.started + HOLD_SECONDS - time.monotonic())

        if self.client is not None:
            return None

        return self.idle_since + IDLE_SECONDS - time.monotonic()

    def limit(self) -> None:
        recorder = self.recorder
        if recorder and time.monotonic() - recorder.started >= HOLD_SECONDS:
            self.stop(stopped=True)

    def accept(self) -> None:
        connection = self.listener.accept()[0]
        # A panel that hangs must not keep the microphone open.
        connection.settimeout(SEND_SECONDS)
        if self.client is None:
            self.client, self.received = connection, b""

            return

        with connection, contextlib.suppress(OSError):
            connection.sendall(encode("error", code="busy"))

    def send(self, kind: str, **fields: object) -> None:
        if self.client is None:
            return

        try:
            self.client.sendall(encode(kind, **fields))
        except OSError:
            self.leave()

    def leave(self) -> None:
        """The client is gone. Nobody waits for the text."""
        if self.client is not None:
            self.client.close()

        self.client = None
        self.idle_since = time.monotonic()
        self.drop()

    def take(self) -> None:
        client = self.client
        assert client is not None
        try:
            data = client.recv(LINE_BYTES)
        except OSError:
            data = b""

        *lines, self.received = (self.received + data).split(b"\n")
        for line in lines:
            # An action can find out that the client is gone.
            if self.client is not client:
                return

            self.act(line)

        if not data or len(self.received) > LINE_BYTES:
            self.leave()

    def act(self, line: bytes) -> None:
        """Do what a message says. An unknown one is for a later version."""
        try:
            message: object = json.loads(line)
        except ValueError:
            return

        if not isinstance(message, dict):
            return

        match cast(dict[str, object], message).get("do"):
            case "listen":
                self.listen()
            case "stop":
                self.stop(stopped=False)
            case "drop":
                self.drop()
            case _:
                pass

    def listen(self) -> None:
        if self.recorder is not None:
            return

        if self.writing is not None:
            self.fail(Failure("busy"))

            return

        try:
            model = check_model(self.settings["model"])
            self.lock = SessionLock()
            if self.lock.locked:
                self.locked()

                return

            # First the microphone: the model loads while the user speaks.
            self.recorder = Recorder(self.settings)
        except Failure as failure:
            self.close()
            self.fail(failure)

            return

        self.send("mic", on=True)
        if self.recognizer is None:
            self.recognizer = Recognizer(model)

        self.loading = self.executor.submit(self.recognizer.load)
        self.loading.add_done_callback(self.wake)

    def look(self, lock: SessionLock) -> None:
        try:
            lock.read()
        except Failure as failure:
            self.drop()
            self.fail(failure)

            return

        if lock.locked:
            self.locked()

    def hear(self, recorder: Recorder) -> None:
        alive = recorder.read()
        for level in recorder.levels():
            self.send("level", value=round(level, 4))

        # A limit of its own or a fault ended the recorder, not this program.
        if not alive and time.monotonic() - recorder.started < HOLD_SECONDS:
            self.close()
            self.fail(Failure("no-microphone"))

    def close(self) -> Recorder | None:
        """Close the microphone, and say so only when it is closed."""
        if self.lock is not None:
            self.lock.connection.close()
            self.lock = None

        recorder = self.recorder
        if recorder is not None:
            recorder.end()
            self.recorder = None
            self.send("mic", on=False)

        return recorder

    def locked(self) -> None:
        """Nobody at a locked session expects an open microphone."""
        self.drop()
        log("the session is locked")
        self.send("nothing", why="locked")

    def drop(self) -> None:
        self.loading = self.writing = None
        self.close()

    def stop(self, *, stopped: bool) -> None:
        """Close the microphone and write the text of the recording."""
        held = time.monotonic() - self.recorder.started if self.recorder else 0
        recorder = self.close()
        # A lost client dropped the recording.
        if recorder is None or self.client is None or self.recognizer is None:
            return

        recorder.levels()
        self.seconds = len(recorder.sound) / 2 / RATE
        self.stopped = stopped
        log(f"recorded {self.seconds:.1f} s")
        if held < SHORT_SECONDS:
            self.send("nothing", why="short")
        elif recorder.peak < SILENCE_LEVEL:
            self.send("nothing", why="silence")
        else:
            sound = bytes(recorder.sound)
            self.writing = self.executor.submit(self.recognizer.write, sound)
            self.writing.add_done_callback(self.wake)

    def wake(self, _work: Future[Any]) -> None:
        os.write(self.ring, b".")

    def finish(self) -> None:
        """Answer with the result of the work, unless a drop made it useless."""
        if self.loading is not None and self.loading.done():
            error, self.loading = self.loading.exception(), None
            if error is not None:
                self.writing = None
                self.close()
                self.fail_work(error)

        if self.writing is not None and self.writing.done():
            work, self.writing = self.writing, None
            error = work.exception()
            if error is not None:
                self.fail_work(error)
            elif text := work.result():
                seconds = round(self.seconds, 1)
                self.send("text", text=text, seconds=seconds, stopped=self.stopped)
                log("wrote the text")
            else:
                self.send("nothing", why="silence")

    def fail_work(self, error: BaseException) -> None:
        # Only the type: the message of a library can hold what it worked on.
        log(f"the recognizer failed: {type(error).__name__}")
        self.fail(Failure("failed"))

    def fail(self, failure: Failure) -> None:
        log(f"error: {failure.code}")
        self.send("error", code=failure.code)


def encode(kind: str, **fields: object) -> bytes:
    return json.dumps({"is": kind, **fields}, ensure_ascii=False).encode() + b"\n"


def main(argv: list[str]) -> int:
    # systemd passes the listening socket as the first file after the standard ones.
    if len(argv) != 1 or os.environ.get("LISTEN_FDS") != "1":
        log("assistant-speech must be started through its systemd socket")

        return 2

    settings: Settings = json.loads(Path(argv[0]).read_text("utf-8"))
    speech = Speech(socket.socket(fileno=3), settings)
    signal.signal(signal.SIGTERM, speech.exit)
    try:
        speech.run()
    finally:
        if speech.recorder is not None:
            speech.recorder.end()

    return 0


def start(argv: list[str]) -> NoReturn:
    try:
        code = main(argv)
    except Exception as error:
        # A message of an exception can hold a value.
        log(f"assistant-speech failed: {type(error).__name__}")
        code = 1

    # A thread that still recognizes would hold a normal exit for seconds.
    os._exit(code)


if __name__ == "__main__":
    start(sys.argv[1:])
