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
import tempfile
import threading
import time
import unittest
from pathlib import Path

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
                    if text == "lose":
                        return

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
        (configuration / "shell.qml").unlink()
        shutil.copy(INPUTS["harness"], configuration / "shell.qml")

    def serve(self):
        server = socketserver.ThreadingUnixStreamServer(str(self.socket), Assistant)
        server.daemon_threads = True
        server.connections, server.decisions = 0, []  # type: ignore[attr-defined]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        return server

    def decisions(self, server):
        return [outcome.get("optionId") for outcome in server.decisions]

    def ask(self, *questions):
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


if __name__ == "__main__":
    unittest.main()
