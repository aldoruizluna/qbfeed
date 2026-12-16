"""An in-process stand-in for qBittorrent's WebUI API v2, for tests.

``style="legacy"`` answers like WebAPI < 2.14 (``Ok.``/``Fails.``), and
``style="json"`` answers like WebAPI >= 2.14 (JSON bodies, 202/409/401).
"""

from __future__ import annotations

import email.parser
import email.policy
import json
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from qbfeed.bencode import torrent_info

# What a magnet turns out to hold once its metadata arrives: (path under its name, size)
MAGNET_FILES = (("video.mkv", 880_000_000), ("sample.mkv", 4_900_000), ("subs/en.srt", 51_000))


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
    categories: dict[str, str] = field(
        default_factory=lambda: {"films": "/data/films", "linux": ""}
    )
    tags: list[str] = field(default_factory=lambda: ["inbox", "4k"])
    free_space: int = 1_900_000_000_000
    default_save_path: str = "/data/downloads"
    # hash -> torrent fields as torrents/info reports them; added magnets land here too
    torrents: dict[str, dict] = field(default_factory=dict)
    add_delay: float = 0.0  # seconds each torrents/add takes, to test stopping mid-batch
    webapi: str | None = None  # overrides the version the style implies
    # hash -> files as torrents/files reports them ([] while a magnet fetches its metadata)
    files: dict[str, list[dict]] = field(default_factory=dict)
    metadata_delay: float = 0.0  # seconds before a magnet's file list arrives
    pending_metadata: dict[str, float] = field(default_factory=dict)  # hash -> when it arrives
    actions: list[tuple[str, str]] = field(default_factory=list)  # (endpoint, hashes)

    def magnet_files(self, info_hash: str) -> list[dict]:
        """A magnet's files once its metadata has 'arrived' (immediately with no delay)."""
        due = self.pending_metadata.get(info_hash)
        if due is not None:
            if time.time() < due:
                return []
            del self.pending_metadata[info_hash]
            torrent = self.torrents.get(info_hash)
            if torrent is not None and torrent.get("state") == "metaDL":
                torrent["state"] = "stoppedDL"  # stopCondition=MetadataReceived
        return self.files.get(info_hash, [])

    def torrent(self, info_hash: str) -> dict:
        return self.torrents.get(info_hash) or {
            "hash": info_hash,
            "infohash_v1": info_hash,
            "name": info_hash,
            "size": 0,
            "progress": 1.0,
            "dlspeed": 0,
            "upspeed": 0,
            "eta": 8640000,
            "state": "uploading",
            "category": "",
            "tags": "",
            "added_on": 0,
        }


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
                    default = "2.14.0" if state.style == "json" else "2.11.2"
                    return self._send(200, state.webapi or default)
                if url.path == "/api/v2/torrents/files":
                    info_hash = parse_qs(url.query).get("hash", [""])[0].lower()
                    if info_hash not in state.torrents and info_hash not in state.files:
                        return self._send(404, "Not Found")
                    return self._send(200, json.dumps(state.magnet_files(info_hash)))
                if url.path == "/api/v2/torrents/info":
                    query = parse_qs(url.query)
                    known = set(state.existing) | set(state.torrents)
                    if "hashes" in query:
                        wanted = [h for h in query["hashes"][0].split("|") if h in known]
                    else:
                        wanted = sorted(known)
                    found = [state.torrent(h) for h in wanted]
                    if query.get("sort") == ["added_on"]:
                        newest = query.get("reverse") == ["true"]
                        found.sort(key=lambda t: t["added_on"], reverse=newest)
                    if "limit" in query:
                        found = found[: int(query["limit"][0])]
                    return self._send(200, json.dumps(found))
                if url.path == "/api/v2/torrents/categories":
                    cats = {n: {"name": n, "savePath": p} for n, p in state.categories.items()}
                    return self._send(200, json.dumps(cats))
                if url.path == "/api/v2/torrents/tags":
                    return self._send(200, json.dumps(state.tags))
                if url.path == "/api/v2/app/defaultSavePath":
                    return self._send(200, state.default_save_path)
                if url.path == "/api/v2/sync/maindata":
                    server = {"free_space_on_disk": state.free_space}
                    return self._send(200, json.dumps({"rid": 1, "server_state": server}))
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
                form = {k: v[0] for k, v in parse_qs(body.decode()).items()}
                if path == "/api/v2/torrents/createCategory":
                    name = form.get("category", "")
                    if not name or name in state.categories:
                        return self._send(409, "Conflict")
                    state.categories[name] = form.get("savePath", "")
                    state.actions.append(("createCategory", name))
                    return self._send(200)
                if path == "/api/v2/torrents/filePrio":
                    info_hash = form.get("hash", "").lower()
                    files = state.magnet_files(info_hash)
                    if info_hash not in state.torrents:
                        return self._send(404, "Not Found")
                    if not files:
                        return self._send(409, "Conflict")
                    ids = {int(i) for i in form.get("id", "").split("|") if i}
                    for entry in files:
                        if entry["index"] in ids:
                            entry["priority"] = int(form.get("priority", "1"))
                    state.actions.append(("filePrio", form.get("id", "")))
                    return self._send(200)
                hashes = [h for h in form.get("hashes", "").lower().split("|") if h]
                options = {
                    "/api/v2/torrents/setCategory": ("category", "category"),
                    "/api/v2/torrents/addTags": ("tags", "tags"),
                    "/api/v2/torrents/removeTags": ("tags", "tags"),
                    "/api/v2/torrents/setAutoManagement": ("enable", "auto_tmm"),
                    "/api/v2/torrents/setLocation": ("location", "save_path"),
                }
                if path in options:
                    key, field_name = options[path]
                    value = form.get(key, "")
                    if path.endswith("setCategory") and value and value not in state.categories:
                        return self._send(409, "Conflict")
                    state.actions.append((path.rsplit("/", 1)[1], value))
                    for info_hash in hashes:
                        torrent = state.torrents.get(info_hash)
                        if torrent is None:
                            continue
                        if field_name == "tags":
                            have = [t for t in str(torrent.get("tags") or "").split(",") if t]
                            given = [t for t in value.split(",") if t]
                            if path.endswith("addTags"):
                                have += [t for t in given if t not in have]
                            else:
                                have = [t for t in have if t not in given]
                            torrent["tags"] = ",".join(have)
                        else:
                            torrent[field_name] = value
                    return self._send(200)
                if path == "/api/v2/torrents/rename":
                    info_hash = form.get("hash", "").lower()
                    if info_hash in state.torrents:
                        state.torrents[info_hash]["name"] = form.get("name", "")
                    state.actions.append(("rename", form.get("name", "")))
                    return self._send(200)
                verbs = {
                    "/api/v2/torrents/start": "downloading",
                    "/api/v2/torrents/resume": "downloading",
                    "/api/v2/torrents/stop": "stoppedDL",
                    "/api/v2/torrents/pause": "pausedDL",
                }
                if path in verbs or path == "/api/v2/torrents/delete":
                    state.actions.append((path.rsplit("/", 1)[1], "|".join(hashes)))
                    for info_hash in hashes:
                        if path == "/api/v2/torrents/delete":
                            state.torrents.pop(info_hash, None)
                            state.files.pop(info_hash, None)
                            state.existing.discard(info_hash)
                        elif info_hash in state.torrents:
                            state.torrents[info_hash]["state"] = verbs[path]
                    return self._send(200)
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
                if state.add_delay:
                    time.sleep(state.add_delay)
                urls = fields.get("urls", "")
                stopped = fields.get("stopped") == "true"

                def register(info_hash: str, name: str, size: int, files: list) -> None:
                    waiting = fields.get("stopCondition") == "MetadataReceived"
                    state.torrents[info_hash] = {
                        "hash": info_hash,
                        "infohash_v1": info_hash,
                        "name": name,
                        "size": size,
                        "progress": 0.0,
                        "dlspeed": 0,
                        "upspeed": 0,
                        "eta": 8640000,
                        "state": "metaDL"
                        if waiting
                        else ("stoppedDL" if stopped else "downloading"),
                        "category": fields.get("category", ""),
                        "tags": fields.get("tags", ""),
                        "added_on": int(time.time()),
                    }
                    state.files[info_hash] = [
                        {"index": n, "name": path, "size": length, "priority": 1, "progress": 0}
                        for n, (path, length) in enumerate(files)
                    ]
                    if waiting:
                        state.pending_metadata[info_hash] = time.time() + state.metadata_delay

                if "btih:" in urls and "reject" not in urls:
                    info_hash = urls.split("btih:")[1][:40].lower()
                    query = urls.split("?", 1)[1] if "?" in urls else ""
                    name = parse_qs(query).get("dn", [info_hash])[0]
                    inside = [(f"{name}/{path}", size) for path, size in MAGNET_FILES]
                    register(info_hash, name, 885_000_000, inside)
                for _, data in files:
                    try:
                        info = torrent_info(data)
                    except ValueError:
                        continue
                    if info.info_hash:
                        single = len(info.files) == 1 and info.files[0][0] == info.name
                        listed = [
                            (path if single else f"{info.name}/{path}", size)
                            for path, size in info.files
                        ]
                        register(info.info_hash, info.name or "", info.size or 0, listed)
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
