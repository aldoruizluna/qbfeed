"""An in-process stand-in for qBittorrent's WebUI API v2, for tests.

``style="legacy"`` answers like WebAPI < 2.14 (``Ok.``/``Fails.``), and
``style="json"`` answers like WebAPI >= 2.14 (JSON bodies, 202/409/401).
"""

from __future__ import annotations

import email.parser
import email.policy
import json
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit


@dataclass
class AddCall:
    fields: dict[str, str]
    files: list[tuple[str, bytes]]


@dataclass
class FakeState:
    style: str = "legacy"
    username: str | None = "admin"
    password: str = "secret"
    existing: set[str] = field(default_factory=set)
    adds: list[AddCall] = field(default_factory=list)
    referers: list[str | None] = field(default_factory=list)
    logins: int = 0


class FakeQBittorrent:
    def __init__(self, **kwargs) -> None:
        self.state = FakeState(**kwargs)
        state = self.state

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args) -> None:  # keep test output quiet
                pass

            def _send(self, code: int, body: str = "", headers: dict | None = None) -> None:
                data = body.encode()
                self.send_response(code)
                self.send_header("Content-Length", str(len(data)))
                for key, value in (headers or {}).items():
                    self.send_header(key, value)
                self.end_headers()
                self.wfile.write(data)

            def _authed(self) -> bool:
                if state.username is None:
                    return True
                return "SID=valid" in (self.headers.get("Cookie") or "")

            def _body(self) -> bytes:
                return self.rfile.read(int(self.headers.get("Content-Length") or 0))

            def do_GET(self) -> None:  # noqa: N802
                state.referers.append(self.headers.get("Referer"))
                url = urlsplit(self.path)
                if not self._authed():
                    return self._send(403, "Forbidden")
                if url.path == "/api/v2/app/version":
                    return self._send(200, "v5.0.4")
                if url.path == "/api/v2/app/webapiVersion":
                    return self._send(200, "2.14.0" if state.style == "json" else "2.11.2")
                if url.path == "/api/v2/torrents/info":
                    wanted = parse_qs(url.query).get("hashes", [""])[0].split("|")
                    found = [
                        {"hash": h, "infohash_v1": h, "name": h}
                        for h in wanted
                        if h in state.existing
                    ]
                    return self._send(200, json.dumps(found))
                return self._send(404, "Not Found")

            def do_POST(self) -> None:  # noqa: N802
                state.referers.append(self.headers.get("Referer"))
                path = urlsplit(self.path).path
                body = self._body()
                if path == "/api/v2/auth/login":
                    form = {k: v[0] for k, v in parse_qs(body.decode()).items()}
                    state.logins += 1
                    if (
                        form.get("username") == state.username
                        and form.get("password") == state.password
                    ):
                        return self._send(200, "Ok.", {"Set-Cookie": "SID=valid; path=/"})
                    if state.style == "json":
                        return self._send(401, "Unauthorized")
                    return self._send(200, "Fails.")
                if not self._authed():
                    return self._send(403, "Forbidden")
                if path == "/api/v2/torrents/add":
                    return self._add(body)
                return self._send(404, "Not Found")

            def _add(self, body: bytes) -> None:
                message = email.parser.BytesParser(policy=email.policy.HTTP).parsebytes(
                    b"Content-Type: " + self.headers["Content-Type"].encode() + b"\r\n\r\n" + body
                )
                fields: dict[str, str] = {}
                files: list[tuple[str, bytes]] = []
                for part in message.iter_parts():
                    name = part.get_param("name", header="content-disposition")
                    payload = part.get_payload(decode=True) or b""
                    if part.get_filename():
                        files.append((part.get_filename(), payload))
                    else:
                        fields[name] = payload.decode()
                state.adds.append(AddCall(fields, files))
                bad_file = any(not data.startswith(b"d") for _, data in files)
                rejected = "reject" in fields.get("urls", "")
                if bad_file:
                    return self._send(415, "Torrent file is not valid")
                if state.style == "legacy":
                    return self._send(200, "Fails." if rejected else "Ok.")
                if rejected:
                    return self._send(409, "Conflict")
                if fields.get("urls", "").startswith("http"):
                    payload = {
                        "success_count": 0,
                        "failure_count": 0,
                        "pending_count": 1,
                        "added_torrent_ids": [],
                    }
                    return self._send(202, json.dumps(payload))
                payload = {
                    "success_count": 1,
                    "failure_count": 0,
                    "pending_count": 0,
                    "added_torrent_ids": ["x"],
                }
                return self._send(200, json.dumps(payload))

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self._server.server_address[1]}"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    def __enter__(self) -> FakeQBittorrent:
        self._thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self._server.shutdown()
        self._server.server_close()
