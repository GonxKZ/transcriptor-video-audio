"""A Hugging Face of this computer, with a single small model that weighs very little.

It answers as the real one does to what huggingface_hub asks, and it can be slow or cut
a download halfway.
"""

import json
import threading
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from transcriptor.transcription.models import Model

REVISION = "0123456789abcdef0123456789abcdef01234567"
FILES = {
    "README.md": b"Nobody asks for this one\n" * 1000,
    "config.json": b"{}",
    "model.bin": bytes(range(256)) * 160_000,
    "tokenizer.json": b"{}",
    "vocabulary.txt": b"hello\n",
}
MODEL = Model(
    repository="tests/whisper",
    revision=REVISION,
    size=sum(len(data) for name, data in FILES.items() if name != "README.md"),
    languages=("en", "es"),
)


@dataclass
class Hub:
    """What the server does, and what it has been asked for."""

    url: str = ""
    # How many bytes of model.bin it sends before cutting, and how long it then waits
    cut_after: int | None = None
    wait: threading.Event = field(default_factory=threading.Event)
    requests: list[tuple[str, str, str | None]] = field(
        default_factory=list[tuple[str, str, str | None]]
    )


@contextmanager
def serve_hub() -> Generator[Hub]:
    """Start the server, and stop it at the end."""
    hub = Hub()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_HEAD(self) -> None:
            self._answer(body=False)

        def do_GET(self) -> None:
            self._answer(body=True)

        def _answer(self, body: bool) -> None:
            asked = self.headers.get("Range")
            hub.requests.append((self.command, self.path, asked))
            if self.path.startswith("/api/models/"):
                files = [{"rfilename": name} for name in FILES]
                info = {"id": MODEL.repository, "sha": REVISION, "siblings": files}
                self._send(200, json.dumps(info).encode(), {}, body)
                return
            name = self.path.rpartition("/")[2]
            data = FILES[name]
            start = int(asked[len("bytes=") : -1]) if asked else 0
            headers = {
                "ETag": f'"{sha256(data).hexdigest()}"',
                "X-Repo-Commit": REVISION,
                "Accept-Ranges": "bytes",
            }
            if asked:
                headers["Content-Range"] = f"bytes {start}-{len(data) - 1}/{len(data)}"
            self._send(206 if asked else 200, data[start:], headers, body)

        def _send(
            self, status: int, data: bytes, headers: dict[str, str], body: bool
        ) -> None:
            self.send_response(status)
            for header, value in headers.items():
                self.send_header(header, value)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            if not body:
                return
            if hub.cut_after is None or len(data) <= hub.cut_after:
                self.wfile.write(data)
                return
            self.wfile.write(data[: hub.cut_after])
            self.wfile.flush()
            hub.wait.wait(60)
            self.close_connection = True

        def log_message(self, format: str, *args: Any) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    hub.url = f"http://127.0.0.1:{server.server_port}"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield hub
    finally:
        hub.wait.set()
        server.shutdown()
        server.server_close()
