# pyright: standard
"""A local download host for the container test: serves one file with ranges.

usage: slow_server.py PORT FILE LOG

The first request gets 100 KB/s, which is below the speed limit of the
download entry; later requests get full speed. LOG gets one line for each
request: its Range header, or `-` without one.
"""

import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

port, served, log = int(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
content = served.read_bytes()
# 10 KB every 0.1 s: 100 KB/s.
CHUNK = 10_000
PAUSE = 0.1


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        header = self.headers.get("Range")
        number = len(log.read_text().splitlines()) if log.exists() else 0
        with log.open("a") as record:
            record.write(f"{header or '-'}\n")
        start = 0
        if header and header.startswith("bytes=") and header.endswith("-"):
            start = int(header.removeprefix("bytes=").removesuffix("-"))
        body = content[start:]
        self.send_response(206 if start else 200)
        if start:
            self.send_header(
                "Content-Range", f"bytes {start}-{len(content) - 1}/{len(content)}"
            )
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            if number == 0:
                for offset in range(0, len(body), CHUNK):
                    self.wfile.write(body[offset : offset + CHUNK])
                    self.wfile.flush()
                    time.sleep(PAUSE)
            else:
                self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, format: str, *args: object) -> None:
        pass


ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
