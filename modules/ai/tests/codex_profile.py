# pyright: standard
"""Run Codex against a generated llama.cpp profile and a fake Responses endpoint.

For each profile, Codex runs `exec --profile llama-cpp --strict-config` in a
new HOME and CODEX_HOME. The profile passes when Codex exits 0 and the
endpoint on 127.0.0.1:PORT got exactly one streamed POST /v1/responses for
MODEL. The probe never reads or writes the caller's ~/.codex.
"""

import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

USAGE = "usage: codex_profile.py CODEX PORT MODEL PROFILE [MODEL PROFILE ...]"
TIMEOUT_SECONDS = 60


def responses_handler(
    requests: list[dict[str, object]],
) -> type[http.server.BaseHTTPRequestHandler]:
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            pass

        def do_GET(self) -> None:
            requests.append({"method": "GET", "path": self.path})
            self.send_error(404)

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            try:
                body = json.loads(self.rfile.read(length) or b"{}")
            except ValueError:
                body = {}
            requests.append(
                {
                    "method": "POST",
                    "path": self.path,
                    "model": body.get("model"),
                    "stream": body.get("stream"),
                }
            )
            if self.path != "/v1/responses":
                self.send_error(404)
                return
            item = {
                "type": "message",
                "id": "msg_1",
                "role": "assistant",
                "status": "completed",
                "content": [
                    {"type": "output_text", "text": "PROFILE_OK", "annotations": []}
                ],
            }
            usage = {
                "input_tokens": 1,
                "input_tokens_details": None,
                "output_tokens": 1,
                "output_tokens_details": None,
                "total_tokens": 2,
            }
            events = [
                {"type": "response.created", "response": {"id": "resp_1"}},
                {"type": "response.output_item.done", "output_index": 0, "item": item},
                {
                    "type": "response.completed",
                    "response": {"id": "resp_1", "output": [item], "usage": usage},
                },
            ]
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for event in events:
                self.wfile.write(
                    f"event: {event['type']}\ndata: {json.dumps(event)}\n\n".encode()
                )
            self.wfile.flush()

    return Handler


def probe(codex: str, port: int, model: str, profile: Path) -> str | None:
    """Return None when Codex accepts the profile, or the reason it failed."""
    requests: list[dict[str, object]] = []
    try:
        server = http.server.ThreadingHTTPServer(
            ("127.0.0.1", port), responses_handler(requests)
        )
    except OSError as error:
        return f"cannot serve the fake endpoint on 127.0.0.1:{port}: {error}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with tempfile.TemporaryDirectory(prefix="codex-profile-") as scratch:
            home = Path(scratch) / "home"
            codex_home = home / ".codex"
            work = Path(scratch) / "work"
            codex_home.mkdir(parents=True)
            work.mkdir()
            shutil.copyfile(profile, codex_home / "llama-cpp.config.toml")
            environment = {
                "PATH": os.environ.get("PATH", "/usr/bin"),
                "HOME": str(home),
                "CODEX_HOME": str(codex_home),
            }
            command = [
                codex,
                "exec",
                "--profile",
                "llama-cpp",
                "--strict-config",
                "--skip-git-repo-check",
                "--ephemeral",
                "--sandbox",
                "read-only",
                "--color",
                "never",
                "say ok",
            ]
            try:
                result = subprocess.run(
                    command,
                    cwd=work,
                    env=environment,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    timeout=TIMEOUT_SECONDS,
                )
            except subprocess.TimeoutExpired as error:
                output = error.output or ""
                if isinstance(output, bytes):
                    output = output.decode(errors="replace")
                return f"Codex did not finish within {TIMEOUT_SECONDS} s\n{output}"
    finally:
        server.shutdown()
        server.server_close()
    expected = [
        {"method": "POST", "path": "/v1/responses", "model": model, "stream": True}
    ]
    if result.returncode != 0:
        return f"Codex exited {result.returncode}\n{result.stdout}"
    if requests != expected:
        return f"the endpoint expected {json.dumps(expected)}, got {json.dumps(requests)}\n{result.stdout}"
    return None


def main(arguments: list[str]) -> int:
    if len(arguments) < 4 or len(arguments) % 2:
        print(USAGE, file=sys.stderr)
        return 2
    codex, port = arguments[0], int(arguments[1])
    pairs = list(zip(arguments[2::2], arguments[3::2], strict=True))
    failed = False
    for model, profile in pairs:
        reason = probe(codex, port, model, Path(profile))
        if reason is None:
            print(f"PASS {profile}")
        else:
            failed = True
            print(f"FAIL {profile}: {reason}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
