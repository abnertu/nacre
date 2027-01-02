# pyright: standard
"""The panel in Quickshell, against a scripted assistant on a real socket.

The engine of QML lacks functions that node has, so the node tests alone do not
prove that the panel runs.
"""

import contextlib
import json
import os
import re
import shutil
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any

INPUTS = json.loads(os.environ["TEST_INPUTS"])
SESSION = "panel:1"
REPLY = "Three **tasks**:\n\n- one\n- `two`\n\n```sh\nls | wc -l\n```\n\nSee [the page](https://example.org/)."


class Assistant(socketserver.StreamRequestHandler):
    """Answers by the text of the question. The server holds the log."""

    def send(self, **message):
        line = json.dumps({"jsonrpc": "2.0", **message}, ensure_ascii=False)
        self.wfile.write(line.encode() + b"\n")

    def update(self, kind, **change):
        update = {"sessionUpdate": kind, **change}
        self.send(
            method="session/update", params={"sessionId": SESSION, "update": update}
        )

    def handle(self):
        self.requests = 0
        self.server.connections += 1  # type: ignore[attr-defined]
        for line in self.rfile:
            message = json.loads(line)
            match message.get("method"):
                case "initialize":
                    self.send(id=message["id"], result={"protocolVersion": 1})
                case "session/new":
                    self.send(id=message["id"], result={"sessionId": SESSION})
                case "session/prompt":
                    self.prompt = message["id"]
                    text = message["params"]["prompt"][0]["text"]
                    self.server.prompts.append(text)  # type: ignore[attr-defined]
                    if text == "lose":
                        return

                    if text == "slow":
                        time.sleep(1)

                    self.answer(text)
                    if text == "delete Vanish":
                        time.sleep(2)

                        return

                case None:
                    outcome = message["result"]["outcome"]
                    self.server.decisions.append(outcome)  # type: ignore[attr-defined]
                    allowed = outcome.get("optionId") == "yes"
                    if allowed and self.more:
                        self.ask_for(self.more.pop())
                        continue

                    self.send(
                        id=self.prompt,
                        result={"stopReason": "end_turn" if allowed else "cancelled"},
                    )

    def ask_for(self, task):
        self.requests += 1
        call = {
            "toolCallId": f"r:{self.requests}",
            "title": "delete_task",
            "rawInput": {"task": task, "lines": task.split("\n")},
        }
        self.update("tool_call", status="pending", **call)
        options = [
            {"optionId": "yes", "name": "Allow once", "kind": "allow_once"},
            {"optionId": "no", "name": "Reject", "kind": "reject_once"},
        ]
        self.send(
            id=self.requests,
            method="session/request_permission",
            params={"sessionId": SESSION, "toolCall": call, "options": options},
        )

    def answer(self, text):
        kind, _, task = text.partition(" ")
        self.more = [task] if kind == "two" else []
        if kind in ("delete", "two"):
            self.ask_for("Report" if self.more else task)

            return

        if kind == "flood":
            # The panel closes the connection before the end.
            with contextlib.suppress(OSError):
                for _ in range(64):
                    self.wfile.write(b"a" * 65536)

            return

        if text.startswith("work"):
            call = {"toolCallId": "w", "title": "notion_list_tasks"}
            time.sleep(0.3)
            self.update("tool_call", status="in_progress", **call)
            time.sleep(0.3)
            self.update("tool_call_update", toolCallId="w", status="completed")
            time.sleep(0.3)

        content = {"type": "text", "text": "*a" * 50000 if kind == "long" else REPLY}
        self.update("agent_message_chunk", messageId="m", content=content)
        if text.startswith("work"):
            time.sleep(0.3)

        self.send(id=self.prompt, result={"stopReason": "end_turn"})


class Program(socketserver.StreamRequestHandler):
    """The speech program: `say` of the server writes a text after a recording."""

    def send(self, kind, **fields):
        line = json.dumps({"is": kind, **fields}, ensure_ascii=False)
        self.wfile.write(line.encode() + b"\n")

    def handle(self):
        server: Any = self.server
        for line in self.rfile:
            action = json.loads(line)["do"]
            server.log.append(action)
            if action == "listen":
                self.send("later", value=1)
                self.send("mic", on=True)
                self.send("level", value=0.1)

            if action == "stop" or (action == "listen" and server.answer["stopped"]):
                time.sleep(server.delay)
                self.send("mic", on=False)
                time.sleep(server.delay)
                self.send(**server.answer)

        server.log.append("gone")


CLOUD = f"""#!{sys.executable}
import os, signal, socket, sys
if "stubborn" in sys.argv[0]:
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
with open(os.environ["HOME"] + "/cloud", "a") as log:
    log.write(os.environ.get("QT_QUICK_BACKEND", "default") + "\\n")
    client = socket.socket(socket.AF_UNIX)
    client.connect(os.environ["CLOUD_SOCKET"])
    for line in client.makefile():
        log.write(line)
        log.flush()
        # A renderer that hangs.
        while "stubborn" in sys.argv[0]:
            signal.pause()
"""
TURN = [["press"], ["microphone"], ["release"], ["done"]]


class PanelTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.socket = self.root / "acp.sock"
        configuration = self.root / "panel"
        shutil.copytree(INPUTS["configuration"], configuration)
        configuration.chmod(0o755)
        # It logs the state that the bar button finds after each message.
        noctalia = self.root / "bin/noctalia"
        noctalia.parent.mkdir()
        noctalia.write_text(
            '#!/bin/sh\n[ "$2" != plugin ] || '
            'echo "[$(cat "$XDG_RUNTIME_DIR/nix-config-assistant/state")]" >> "$HOME/states"\n'
        )
        noctalia.chmod(0o755)
        self.shell = (configuration / "shell.qml").read_text()
        (configuration / "shell.qml").unlink()
        shutil.copy(INPUTS["harness"], configuration / "shell.qml")

    def serve(self) -> Any:
        server = socketserver.ThreadingUnixStreamServer(str(self.socket), Assistant)
        server.daemon_threads = True
        server.connections, server.decisions = 0, []  # type: ignore[attr-defined]
        server.prompts = []  # type: ignore[attr-defined]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        return server

    def decisions(self, server):
        return [outcome.get("optionId") for outcome in server.decisions]

    def program(self, kind="text", delay=0.0, path="speech.sock", **answer: Any) -> Any:
        """The speech program, with its answer to each recording."""
        server = socketserver.ThreadingUnixStreamServer(str(self.root / path), Program)
        server.daemon_threads = True
        server.log, server.delay = [], delay  # type: ignore[attr-defined]
        server.answer = {"kind": kind, "stopped": False, **answer}  # type: ignore[attr-defined]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        return server

    def ask(self, *questions, cloud=""):
        """Ask in the panel and return its messages. A warning of QML fails."""
        runtime = self.root / "runtime"
        runtime.mkdir(mode=0o700)
        (runtime / "nix-config-assistant").mkdir()
        result = subprocess.run(
            ["quickshell", "--no-color", "-p", str(self.root / "panel/shell.qml")],
            env={
                "PATH": f"{self.root / 'bin'}:{os.environ['PATH']}",
                "HOME": str(self.root),
                "XDG_RUNTIME_DIR": str(runtime),
                "QT_QPA_PLATFORM": "offscreen",
                "QT_QUICK_BACKEND": "software",
                "SOCKET": str(self.socket),
                "SPEECH": str(self.root / "speech.sock"),
                "CLOUD": cloud,
                "QUESTIONS": json.dumps(questions),
            },
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=120,
            check=False,
        )
        self.output = result.stdout
        self.assertNotIn("WARN scene", result.stdout)
        found = [line for line in result.stdout.splitlines() if "RESULT " in line]
        self.assertEqual(len(found), 1, result.stdout)

        return json.loads(found[0].partition("RESULT ")[2])

    def test_a_reply_after_a_lost_turn(self):
        server = self.serve()
        shown = self.ask("first", "lose", "again")
        self.assertEqual(
            [kind for kind, _, _ in shown["messages"]],
            ["question", "reply", "question", "error", "note", "question", "reply"],
        )
        self.assertEqual(shown["messages"][1][1], REPLY)
        self.assertGreater(shown["height"], 300)
        self.assertEqual(server.connections, 2)  # type: ignore[attr-defined]

    def test_a_request_takes_no_click_and_no_key_at_first(self):
        # The server asks twice in the turn of "two". Without the pause, the
        # first click would allow what the harness then rejects.
        server = self.serve()
        shown = self.ask("delete Reopen", "delete Report", "two Reopen")
        self.assertEqual(self.decisions(server), ["no", "yes", "yes", "no"])
        self.assertEqual(shown["messages"][-1][:2], ["note", "Rejected"])

    def test_the_bar_button_learns_the_state_behind_a_closed_panel(self):
        # Opening the panel ends the first mark, and a lost connection the second.
        # A request in the open panel makes none. The last turn has no request.
        self.serve()
        self.ask("delete Reopen", "delete Report", "delete Vanish", "work, closed")
        self.assertEqual(
            re.findall(r"\w+", (self.root / "states").read_text()),
            ["idle", "waits", "idle", "waits", "idle", "works", "idle"],
        )

    def signs(self):
        return re.findall(r"SIGN (.*);", self.output)

    def test_the_sign_follows_the_open_turn(self):
        self.serve()
        self.ask("work", "delete Report", "work, closed")
        work = ["Thinks", "Notion: list tasks", "Thinks", "hidden"]
        # No sign while a request is open, and none in a closed panel.
        self.assertEqual(self.signs(), [*work, "Thinks", "hidden", "Thinks", "ended"])

    def test_a_reply_does_not_move_what_a_person_reads(self):
        self.serve()
        self.assertFalse(self.ask("long", "work, read above")["end"])

    def test_long_arguments_need_a_look_at_their_end(self):
        server = self.serve()
        # A short request before: a look at it is no look at the next one.
        self.ask("two " + "x\n" * 60)
        self.assertEqual(self.decisions(server), ["yes", "yes"])
        self.assertLess(self.output.index("SCROLLED"), self.output.rindex("DECIDED"))

    def test_a_line_without_an_end_closes_the_connection(self):
        self.serve()
        shown = self.ask("flood")
        self.assertEqual(shown["messages"][-1][0], "error")

    def test_a_long_reply_is_cut(self):
        self.serve()
        shown = self.ask("long")
        self.assertEqual(len(shown["messages"][1][1]), 50000)
        self.assertEqual([kind for kind, _, _ in shown["messages"][2:]], ["note"])

    def test_a_missing_assistant_gives_the_question_back(self):
        shown = self.ask("kept")
        self.assertEqual(shown["messages"][-1][0], "error")
        self.assertEqual(shown["draft"], "kept")

    def test_a_spoken_text_becomes_one_question(self):
        server, program = self.serve(), self.program(text="說出來的話")
        # The reply to the first one is there before the second one starts.
        shown = self.ask(*TURN, "typed", *TURN)
        self.assertEqual(server.prompts, ["說出來的話", "typed", "說出來的話"])
        self.assertEqual(program.log, ["listen", "stop", "gone"] * 2)
        self.assertEqual(shown["draft"], "")
        # The turn of the typed question shows no cloud.
        looks = ["listens closed", "listens open", "thinks open", "thinks closed"]
        self.assertEqual(shown["looks"], [" closed", *[*looks, " closed"] * 2])
        signs = {name: sign for name, *_, sign in shown["seen"]}
        self.assertTrue(signs["microphone"])
        self.assertFalse(signs["done"])

    def test_the_cloud_takes_the_place_of_the_sign(self):
        server = self.serve()
        self.program(text="work")
        self.ask(*TURN)
        self.assertEqual(server.prompts, ["work"])
        self.assertEqual(self.signs(), [])

    def test_a_text_that_nobody_expects_to_leave_waits_in_the_field(self):
        cases = {
            "draft": ([["draft", "a draft"], *TURN], "a draft words", []),
            "closed": ([*TURN[:3], ["shown", False], ["done"]], "words", []),
            "turn": ([*TURN[:3], ["ask", "slow"], ["done"]], "words", ["slow"]),
            "limit": ([*TURN[:2], ["done"], ["release"]], "words", []),
        }
        for name, (steps, draft, prompts) in cases.items():
            with self.subTest(name):
                self.setUp()
                server = self.serve()
                self.program(text="words", delay=0.3, stopped=name == "limit")
                shown = self.ask(*steps)
                self.assertEqual(shown["draft"], draft)
                self.assertEqual(server.prompts, prompts)
                self.assertIn("field" if name != "limit" else "28", shown["notice"])

    def test_closing_the_panel_or_escape_drops_a_recording(self):
        for step in (["shown", False], ["escape"]):
            with self.subTest(step):
                self.setUp()
                server = self.serve()
                program = self.program(text="words")
                shown = self.ask(*TURN[:2], step, ["release"], "typed")
                self.assertEqual(program.log, ["listen", "drop", "gone"])
                self.assertEqual(server.prompts, ["typed"])
                self.assertEqual(shown["looks"][-1], " closed")

    def test_an_open_turn_or_request_keeps_the_microphone_closed(self):
        server, program = self.serve(), self.program(text="words")
        waits = ["ask", "slow"], ["press"], ["idle"]
        asks = ["ask", "delete Report"], ["request"], ["press"], ["release"]
        shown = self.ask(*waits, *asks)
        self.assertEqual(program.log, [])
        notices = [step[2] for step in shown["seen"] if step[0] == "press"]
        self.assertEqual(
            notices, ["Wait for the reply first", "Answer the request first"]
        )
        self.assertEqual(self.decisions(server), ["yes"])

    def test_a_text_answers_no_request(self):
        server = self.serve()
        self.program(text="yes", delay=0.2)
        shown = self.ask(*TURN[:3], ["ask", "delete Report"], ["request"], ["done"])
        self.assertTrue(shown["seen"][-1][3])
        self.assertEqual(server.prompts, ["delete Report"])
        self.assertEqual(shown["draft"], "yes")

    def test_a_request_closes_the_microphone(self):
        server = self.serve()
        # The text comes after the turn, and still does not leave the field.
        program = self.program(text="words", delay=1.5)
        shown = self.ask(*TURN[:2], ["ask", "delete Report"], ["request"], ["done"])
        self.assertEqual(program.log, ["listen", "stop", "gone"])
        self.assertEqual(server.prompts, ["delete Report"])
        self.assertFalse(shown["seen"][-1][3])
        self.assertEqual(shown["draft"], "words")

    def test_speech_that_gives_no_text_says_why(self):
        cases: Any = (
            ({"kind": "nothing", "why": "short"}, "Hold SUPER + V to speak"),
            ({"kind": "nothing", "why": "silence"}, "Heard nothing"),
            ({"kind": "nothing", "why": "locked"}, "The session is locked, "),
            ({"kind": "error", "code": "no-model"}, "Speech has no model yet"),
            ({"kind": "error", "code": "a later one"}, "The speech recognizer failed"),
            (None, "The speech program does not run"),
        )
        for answer, notice in cases:
            with self.subTest(notice):
                self.setUp()
                if answer:
                    self.program(**answer)

                shown = self.ask(*(TURN if answer else [["press"], ["done"]]))
                self.assertIn(notice, shown["notice"])
                self.assertEqual(shown["messages"], [])

    def test_the_process_of_the_cloud_gets_the_state_and_no_text(self):
        program = self.root / "bin/cloud"
        program.write_text(CLOUD)
        program.chmod(0o755)
        server = self.serve()
        # The program needs a moment to start.
        self.program(text="words", delay=0.5)
        self.ask(*TURN[:2], ["pause", 10], *TURN[2:], cloud=str(program))
        self.assertEqual(server.prompts, ["words"])
        backend, *lines = (self.root / "cloud").read_text().splitlines()
        self.assertEqual(backend, "default")
        states = [json.loads(line) for line in lines]
        self.assertEqual(
            list(dict.fromkeys(state["voice"] for state in states)),
            ["listens", "thinks", ""],
        )
        self.assertEqual(states[0]["loudness"], 0.1)
        self.assertNotIn("words", "".join(lines))

    def test_a_cloud_process_that_hangs_does_not_stay(self):
        program = self.root / "bin/stubborn"
        program.write_text(CLOUD)
        program.chmod(0o755)
        self.serve()
        self.program(text="words", delay=0.3)
        # One process at a time: a second one proves the end of the first.
        gone = ["pause", 30]
        self.ask(*TURN, gone, *TURN, gone, cloud=str(program))
        lines = (self.root / "cloud").read_text().splitlines()
        self.assertEqual(lines.count("default"), 2)

    def test_the_key_opens_the_panel_and_holds_the_microphone(self):
        # The real shell.qml. Only Hyprland and its layer surface are stand-ins.
        panel = self.root / "panel"
        shutil.copytree(INPUTS["standIn"], panel / "stand-in")
        imports = "import Quickshell.Hyprland\n"
        self.assertIn(imports, self.shell)
        shell = self.shell.replace(imports, 'import "stand-in"\n')
        (panel / "shell.qml").unlink()
        (panel / "shell.qml").write_text(shell)
        settings = json.loads((panel / "settings.json").read_text())
        (panel / "settings.json").unlink()
        settings["socket"] = str(self.socket)
        (panel / "settings.json").write_text(json.dumps(settings))
        for name in ("nix-config", "nix-config-assistant"):
            (self.root / "runtime" / name).mkdir(parents=True)

        server = self.serve()
        program = self.program(
            text="words", path="runtime/nix-config/assistant-speech.sock"
        )
        command = ["quickshell", "--no-color"]
        environment = {
            "PATH": f"{self.root / 'bin'}:{os.environ['PATH']}",
            "HOME": str(self.root),
            "XDG_RUNTIME_DIR": str(self.root / "runtime"),
            "QT_QPA_PLATFORM": "offscreen",
            "QT_QUICK_BACKEND": "software",
        }
        process = subprocess.Popen(
            [*command, "-p", str(panel / "shell.qml")],
            env=environment,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.addCleanup(process.wait, 10)
        self.addCleanup(process.kill)

        def key(action):
            call = ["ipc", "--pid", str(process.pid), "call", "assistant-talk", action]
            result = subprocess.run(
                [*command, *call], env=environment, capture_output=True, check=False
            )

            return result.returncode == 0

        self.wait_for(lambda: key("press"))
        self.wait_for(lambda: program.log)
        time.sleep(0.3)
        self.assertEqual(program.log, ["listen"])
        self.assertTrue(key("release"))
        # A closed panel would keep the words in its field.
        self.wait_for(lambda: server.prompts)
        self.assertEqual(server.prompts, ["words"])
        self.assertEqual(program.log[:2], ["listen", "stop"])

    def wait_for(self, condition):
        deadline = time.monotonic() + 20
        while not condition():
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.05)

    def test_speech_works_without_the_process_of_the_cloud(self):
        server = self.serve()
        self.program(text="words")
        shown = self.ask(*TURN, cloud=str(self.root / "missing"))
        self.assertEqual(server.prompts, ["words"])
        self.assertIn("listens open", shown["looks"])


if __name__ == "__main__":
    unittest.main()
