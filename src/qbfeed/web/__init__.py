"""qbfeed web: the browser interface, served by the Python standard library.

By default it listens on 127.0.0.1 only and needs no login: requests must name this
server as their Host (no DNS rebinding) and carry the page's token (no cross-site
requests). ``--lan`` listens on the network and then requires the web password set with
``qbfeed web --set-password``. The qBittorrent password never reaches the browser.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import getpass
import hashlib
import hmac
import ipaddress
import json
import os
import secrets
import socket
import ssl
import sys
import threading
import time
import webbrowser
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from typing import Any
from urllib.parse import parse_qs, urlsplit

from .. import __version__, config, history
from ..client import AuthFailed, QBittorrentError
from ..engine import InputError, Session, Source, check_existing, find, source_from_bytes
from ..extract import FORMATS
from ..models import Item, Meta, redact_url

DEFAULT_PORT = 8765
MAX_BODY = 24 * 1024 * 1024  # 16 MiB of input, base64 and JSON around it
PBKDF2_ROUNDS = 600_000
LOGIN_LIMIT, LOGIN_LOCK = 5, 60.0
STATUS_TTL = 20.0
STATIC_TYPES = {
    "app.css": "text/css; charset=utf-8",
    "app.js": "text/javascript; charset=utf-8",
    "icon.svg": "image/svg+xml",
}
CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
)


# -- passwords ----------------------------------------------------------------


def hash_password(password: str, rounds: int = PBKDF2_ROUNDS) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, rounds)
    encode = base64.b64encode
    return f"pbkdf2_sha256${rounds}${encode(salt).decode()}${encode(digest).decode()}"


def check_password(password: str, stored: str) -> bool:
    try:
        scheme, rounds, salt, digest = stored.split("$")
        if scheme != "pbkdf2_sha256":
            return False
        expected = base64.b64decode(digest)
        actual = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), base64.b64decode(salt), int(rounds)
        )
    except (ValueError, binascii.Error):
        return False
    return hmac.compare_digest(actual, expected)


# -- state ----------------------------------------------------------------------


@dataclass
class Batch:
    id: str
    items: dict[str, Item]
    order: list[str]
    record: dict[str, Any]
    started: float = field(default_factory=time.time)
    connected: bool = False
    results: dict[str, dict[str, Any]] = field(default_factory=dict)


class State:
    """Everything the server remembers between requests."""

    def __init__(self, settings: config.Settings, lan: bool) -> None:
        self.settings = settings
        self.lan = lan
        self.token = secrets.token_urlsafe(32)
        self.sessions: set[str] = set()
        self.failures: dict[str, tuple[int, float]] = {}
        self.batches: dict[str, Batch] = {}
        self.added: dict[str, float] = {}  # info hash → when it was added here
        self.link_adds: list[float] = []  # when link-based torrents were sent (hash unknown)
        self.lock = threading.RLock()  # one conversation with qBittorrent at a time
        self.session = Session(settings)
        self._status: tuple[float, dict] | None = None

    def remember(self, batch: Batch) -> None:
        self.batches[batch.id] = batch
        while len(self.batches) > 20:
            self.batches.pop(next(iter(self.batches)))

    def status(self, fresh: bool = False) -> dict[str, Any]:
        with self.lock:
            if not fresh and self._status and time.time() - self._status[0] < STATUS_TTL:
                return self._status[1]
            info: dict[str, Any] = {"url": self.session.url, "ok": False}
            try:
                connection = self.session.connect()
                info.update(
                    ok=True,
                    version=connection.version,
                    webapi=connection.webapi,
                    user=connection.user,
                    categories=self.session.categories(),
                    tags=self.session.tags(),
                    default_save_path=self.session.default_save_path(),
                    free_space=self.session.free_space(),
                )
            except QBittorrentError as exc:
                self.session = Session(self.settings)  # log in again next time
                info["error"] = error_info(exc)
            self._status = (time.time(), info)
            return info


def error_info(exc: QBittorrentError) -> dict[str, str]:
    return {
        "kind": "auth" if isinstance(exc, AuthFailed) else "connection",
        "message": str(exc),
        "short": exc.short,
        "hint": exc.hint,
    }


def item_json(item_id: str, item: Item, status: str, detail: str = "") -> dict[str, Any]:
    if item.kind == "url":
        source = redact_url(item.source)
    elif item.kind == "file":
        source = os.path.basename(item.source)
    else:
        source = "magnet link" if "&" not in item.source else "magnet link with trackers"
    return {
        "id": item_id,
        "name": item.rename or item.name,
        "display_name": item.display_name(),
        "kind": item.kind,
        "origin": item.origin,
        "source": source,
        "size": item.size,
        "info_hash": item.info_hash,
        "category": item.meta.category,
        "tags": list(item.meta.tags),
        "save_path": item.meta.save_path,
        "paused": item.meta.paused,
        "rename": item.rename,
        "status": status,
        "detail": detail,
    }


# -- request handling -------------------------------------------------------------


class HTTPError(Exception):
    def __init__(self, status: int, message: str, **extra: Any) -> None:
        super().__init__(message)
        self.status = status
        self.extra = extra


def make_handler(state: State, static: Any) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = f"qbfeed/{__version__}"
        sys_version = ""

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return  # requests are not logged; sources can hold passkeys

        # -- plumbing -----------------------------------------------------

        def _headers(self, status: int, content_type: str, length: int, extra: dict) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(length))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Cache-Control", "no-store")
            for key, value in extra.items():
                self.send_header(key, value)
            self.end_headers()

        def send_json(self, status: int, payload: Any, extra: dict | None = None) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode()
            self._headers(status, "application/json; charset=utf-8", len(body), extra or {})
            self.wfile.write(body)

        def send_bytes(self, status: int, body: bytes, content_type: str) -> None:
            extra = {"Content-Security-Policy": CSP} if content_type.startswith("text/html") else {}
            self._headers(status, content_type, len(body), extra)
            self.wfile.write(body)

        def client_ip(self) -> str:
            return self.client_address[0]

        def check_host(self) -> None:
            """Refuse requests addressed to another name: DNS rebinding from a web page."""
            host = (self.headers.get("Host") or "").strip()
            name = urlsplit(f"//{host}").hostname or ""
            if state.lan:
                return  # every request needs the web login instead
            loopback = name in ("localhost", "127.0.0.1", "::1") or name.endswith(".localhost")
            if not loopback:
                raise HTTPError(403, "this address is not served here")

        def check_origin(self) -> None:
            origin = self.headers.get("Origin")
            if origin and urlsplit(origin).netloc != (self.headers.get("Host") or ""):
                raise HTTPError(403, "requests from other sites are refused")
            given = self.headers.get("X-Qbfeed-Token", "").encode("utf-8", "replace")
            if not hmac.compare_digest(given, state.token.encode()):
                raise HTTPError(403, "this page is out of date; reload it")

        def session_cookie(self) -> str:
            for part in (self.headers.get("Cookie") or "").split(";"):
                key, _, value = part.strip().partition("=")
                if key == "qbfeed_session":
                    return value
            return ""

        def logged_in(self) -> bool:
            return not state.lan or self.session_cookie() in state.sessions

        def read_json(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                raise HTTPError(413, "that is more than 16 MiB of input")
            raw = self.rfile.read(length) if length else b"{}"
            try:
                data = json.loads(raw or b"{}")
            except json.JSONDecodeError as exc:
                raise HTTPError(400, "the request was not JSON") from exc
            if not isinstance(data, dict):
                raise HTTPError(400, "the request was not a JSON object")
            return data

        # -- routing ------------------------------------------------------

        def do_GET(self) -> None:  # noqa: N802
            self.handle_request("GET")

        def do_POST(self) -> None:  # noqa: N802
            self.handle_request("POST")

        def handle_request(self, method: str) -> None:
            try:
                self.check_host()
                path = urlsplit(self.path).path
                if method == "GET" and path in ("/", "/index.html"):
                    return self.page()
                if method == "GET" and path.startswith("/static/"):
                    return self.static_file(path.removeprefix("/static/"))
                if not path.startswith("/api/"):
                    raise HTTPError(404, "not found")
                if method == "POST":
                    self.check_origin()
                if path == "/api/login" and method == "POST":
                    return self.login()
                if not self.logged_in():
                    raise HTTPError(401, "log in first", login=True)
                route = ROUTES.get((method, path))
                if route is None:
                    raise HTTPError(404, "not found")
                route(self)
            except HTTPError as exc:
                self.send_json(exc.status, {"error": {"message": str(exc), **exc.extra}})
            except (ConnectionError, BrokenPipeError):
                return
            except Exception as exc:  # noqa: BLE001 - the page shows it; the server keeps going
                self.send_json(500, {"error": {"message": f"internal error: {exc}"}})

        def page(self) -> None:
            html = (static / "index.html").read_text(encoding="utf-8")
            html = html.replace("{{TOKEN}}", state.token).replace("{{VERSION}}", __version__)
            self.send_bytes(200, html.encode(), "text/html; charset=utf-8")

        def static_file(self, name: str) -> None:
            if name not in STATIC_TYPES:
                raise HTTPError(404, "not found")
            self.send_bytes(200, (static / name).read_bytes(), STATIC_TYPES[name])

        # -- login (network mode) ------------------------------------------

        def login(self) -> None:
            if not state.lan:
                return self.send_json(200, {"ok": True})
            ip = self.client_ip()
            count, until = state.failures.get(ip, (0, 0.0))
            if until > time.time():
                wait = int(until - time.time()) + 1
                raise HTTPError(429, f"too many wrong passwords; try again in {wait} s")
            password = str(self.read_json().get("password") or "")
            if not state.settings.web_password_hash or not check_password(
                password, state.settings.web_password_hash
            ):
                count += 1
                lock = time.time() + LOGIN_LOCK if count >= LOGIN_LIMIT else 0.0
                state.failures[ip] = (0 if lock else count, lock)
                raise HTTPError(401, "that password is not right", login=True)
            state.failures.pop(ip, None)
            token = secrets.token_urlsafe(32)
            state.sessions.add(token)
            secure = "; Secure" if isinstance(self.request, ssl.SSLSocket) else ""
            cookie = f"qbfeed_session={token}; HttpOnly; SameSite=Strict; Path=/{secure}"
            self.send_json(200, {"ok": True}, {"Set-Cookie": cookie})

        def logout(self) -> None:
            state.sessions.discard(self.session_cookie())
            cookie = "qbfeed_session=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0"
            self.send_json(200, {"ok": True}, {"Set-Cookie": cookie})

        # -- API ------------------------------------------------------------

        def api_status(self) -> None:
            fresh = parse_qs(urlsplit(self.path).query).get("fresh") == ["1"]
            self.send_json(
                200,
                {
                    "version": __version__,
                    "lan": state.lan,
                    "config": state.settings.config_name(),
                    "history": history_path_text(),
                    "defaults": meta_json(state.settings.defaults),
                    "qbittorrent": state.status(fresh),
                },
            )

        def api_find(self) -> None:
            data = self.read_json()
            sources = sources_from(data)
            self.send_json(200, find_batch(state, sources, data, surface_text(data)))

        def api_add(self) -> None:
            data = self.read_json()
            batch = state.batches.get(str(data.get("batch") or ""))
            if batch is None:
                raise HTTPError(
                    410, "this list is no longer on the server; find the torrents again"
                )
            item = batch.items.get(str(data.get("id") or ""))
            if item is None:
                raise HTTPError(404, "that torrent is not in this list")
            item = apply_edits(item, data.get("edits") or {})
            batch.items[str(data["id"])] = item
            with state.lock:
                try:
                    if not batch.connected:
                        state.session.connect()
                        batch.connected = True
                    outcome = state.session.add(item)
                except QBittorrentError as exc:
                    state.session = Session(state.settings)
                    raise HTTPError(502, str(exc), qbittorrent=error_info(exc)) from exc
            stamped = time.time()
            if outcome.status in ("added", "queued", "exists"):
                if item.info_hash:
                    state.added[item.info_hash] = stamped
                else:
                    state.link_adds.append(stamped)
            result = item_json(str(data["id"]), item, outcome.status, outcome.detail)
            result["stamped"] = stamped
            batch.results[str(data["id"])] = result
            self.send_json(200, result)

        def api_finish(self) -> None:
            data = self.read_json()
            batch = state.batches.get(str(data.get("batch") or ""))
            if batch is None:
                raise HTTPError(410, "this list is no longer on the server")
            stopped = {str(i) for i in data.get("not_sent") or []}
            record = dict(batch.record)
            record["results"] = []
            for item_id in batch.order:
                item = batch.items[item_id]
                if item_id in batch.results:
                    result = batch.results[item_id]
                    record["results"].append(
                        history.result_record(item, result["status"], result["detail"])
                    )
                elif item_id in stopped:
                    record["results"].append(history.result_record(item, "not_sent"))
            if record["results"]:
                history.record(record)
            self.send_json(200, {"ok": True, "recorded": len(record["results"])})

        def api_source(self) -> None:
            query = parse_qs(urlsplit(self.path).query)
            batch = state.batches.get((query.get("batch") or [""])[0])
            item = batch.items.get((query.get("id") or [""])[0]) if batch else None
            if item is None:
                raise HTTPError(404, "that torrent is no longer on the server")
            source = os.path.basename(item.source) if item.kind == "file" else item.source
            self.send_json(200, {"source": source})

        def api_watch(self) -> None:
            with state.lock:
                try:
                    hashes = list(state.added)
                    torrents = state.session.torrents(hashes)
                    if state.link_adds:
                        seen = {t.get("hash") for t in torrents}
                        recent = state.session.added_since(min(state.link_adds))
                        torrents += [t for t in recent if t.get("hash") not in seen]
                except QBittorrentError as exc:
                    state.session = Session(state.settings)
                    raise HTTPError(502, str(exc), qbittorrent=error_info(exc)) from exc
            fields = ("hash", "name", "progress", "dlspeed", "upspeed", "eta", "state", "size")
            rows = [{k: t.get(k) for k in (*fields, "category", "added_on")} for t in torrents]
            rows.sort(key=lambda t: -(t.get("added_on") or 0))
            self.send_json(200, {"torrents": rows})

        def api_history(self) -> None:
            batches = history.load()
            self.send_json(200, {"batches": [history_summary(b) for b in batches]})

        def api_history_reload(self) -> None:
            data = self.read_json()
            batch = history.get(str(data.get("id") or ""))
            if batch is None:
                raise HTTPError(404, "that batch is no longer in the history")
            if batch.get("text"):
                text = batch["text"]
            else:
                text = "\n".join(
                    r.get("source") or ""
                    for r in batch.get("results", [])
                    if r.get("kind") != "file"
                )
            sources = [Source("history", text=text)]
            self.send_json(200, find_batch(state, sources, {"defaults": {}}, text))

        def api_history_delete(self) -> None:
            data = self.read_json()
            self.send_json(200, {"ok": history.delete(str(data.get("id") or ""))})

        def api_history_clear(self) -> None:
            self.read_json()
            history.clear()
            self.send_json(200, {"ok": True})

    ROUTES = {
        ("GET", "/api/status"): Handler.api_status,
        ("POST", "/api/find"): Handler.api_find,
        ("POST", "/api/add"): Handler.api_add,
        ("POST", "/api/finish"): Handler.api_finish,
        ("GET", "/api/source"): Handler.api_source,
        ("GET", "/api/watch"): Handler.api_watch,
        ("GET", "/api/history"): Handler.api_history,
        ("POST", "/api/history/reload"): Handler.api_history_reload,
        ("POST", "/api/history/delete"): Handler.api_history_delete,
        ("POST", "/api/history/clear"): Handler.api_history_clear,
        ("POST", "/api/logout"): Handler.logout,
    }
    return Handler


def history_path_text() -> str:
    return config.short_path(history.history_path())


def meta_json(meta: Meta) -> dict[str, Any]:
    return {
        "category": meta.category,
        "tags": list(meta.tags),
        "save_path": meta.save_path,
        "paused": meta.paused,
    }


def surface_text(data: dict[str, Any]) -> str:
    text = data.get("text")
    return text if isinstance(text, str) else ""


def sources_from(data: dict[str, Any]) -> list[Source]:
    sources = []
    text = surface_text(data)
    if text.strip():
        sources.append(Source("pasted text", text=text))  # never reads local paths
    for entry in data.get("files") or []:
        if not isinstance(entry, dict):
            continue
        name = os.path.basename(str(entry.get("name") or "file"))
        try:
            raw = base64.b64decode(str(entry.get("data") or ""), validate=True)
        except (binascii.Error, ValueError) as exc:
            raise HTTPError(400, f"{name} could not be read") from exc
        try:
            sources.append(source_from_bytes(name, raw))
        except InputError as exc:
            raise HTTPError(400, str(exc)) from exc
    if not sources:
        raise HTTPError(400, "paste some text or choose files first")
    return sources


def defaults_from(data: dict[str, Any], settings: config.Settings) -> Meta:
    raw = data.get("defaults") or {}
    base = settings.defaults
    if not isinstance(raw, dict):
        return base
    category = raw.get("category")
    tags = raw.get("tags")
    save_path = raw.get("save_path")
    paused = raw.get("paused")
    return Meta(
        category=base.category if category is None else (str(category) or None),
        tags=base.tags if tags is None else tuple(t for t in clean_tags(tags)),
        save_path=base.save_path if save_path is None else (str(save_path).strip() or None),
        paused=base.paused if paused is None else bool(paused),
    )


def clean_tags(value: Any) -> list[str]:
    if isinstance(value, str):
        value = value.split(",")
    if not isinstance(value, list):
        return []
    return [str(t).strip() for t in value if str(t).strip()]


def apply_edits(item: Item, edits: dict[str, Any]) -> Item:
    if not isinstance(edits, dict):
        return item
    meta = item.meta
    if "category" in edits:
        meta = Meta(str(edits["category"] or "") or None, meta.tags, meta.save_path, meta.paused)
    if "tags" in edits:
        meta = Meta(meta.category, tuple(clean_tags(edits["tags"])), meta.save_path, meta.paused)
    if "save_path" in edits:
        path = str(edits["save_path"] or "").strip() or None
        meta = Meta(meta.category, meta.tags, path, meta.paused)
    if "paused" in edits:
        meta = Meta(meta.category, meta.tags, meta.save_path, bool(edits["paused"]))
    rename = item.rename
    if "rename" in edits:
        rename = str(edits["rename"] or "").strip() or None
    return Item(
        item.kind,
        item.source,
        item.name,
        item.info_hash,
        meta,
        rename,
        item.origin,
        item.data,
        item.size,
    )


def find_batch(
    state: State, sources: list[Source], data: dict[str, Any], text: str
) -> dict[str, Any]:
    fmt = str(data.get("format") or "auto")
    if fmt not in FORMATS:
        raise HTTPError(400, f"unknown format {fmt}")
    try:
        found = find(sources, fmt, bool(data.get("any_url")), defaults_from(data, state.settings))
    except InputError as exc:
        raise HTTPError(400, str(exc)) from exc
    with state.lock:
        existing, problem = check_existing(state.session, found.items)
        if problem is not None:
            state.session = Session(state.settings)
    batch_id = secrets.token_hex(6)
    items = {f"t{n}": item for n, item in enumerate(found.items)}
    labels = [s.label for s in sources]
    record = history.new_batch("web", labels, text)
    record["id"] = batch_id
    batch = Batch(batch_id, items, list(items), record)
    state.remember(batch)
    rows = [
        item_json(
            item_id,
            item,
            "exists" if item.info_hash and item.info_hash in existing else "would_add",
        )
        for item_id, item in items.items()
    ]
    rows += [
        item_json(f"x{n}", bad.item, "invalid", bad.reason) for n, bad in enumerate(found.invalid)
    ]
    return {
        "batch": batch_id,
        "items": rows,
        "flavors": found.flavors,
        "ignored": {
            "duplicates": found.duplicates,
            "web_links": found.web_links,
            "bad_magnets": found.bad_magnets,
            "empty_inputs": found.empty_inputs,
        },
        "warnings": found.warnings,
        "checked": (problem is None) if any(i.info_hash for i in found.items) else None,
        "check_error": error_info(problem) if problem else None,
        "blank": found.blank,
    }


def history_summary(batch: dict[str, Any]) -> dict[str, Any]:
    counts: dict[str, int] = {}
    for result in batch.get("results", []):
        counts[result.get("status", "")] = counts.get(result.get("status", ""), 0) + 1
    results = [
        {
            k: (redact_url(v) if k == "source" and isinstance(v, str) and "://" in v else v)
            for k, v in r.items()
        }
        for r in batch.get("results", [])
    ]
    return {
        "id": batch.get("id"),
        "started": batch.get("started"),
        "finished": batch.get("finished"),
        "surface": batch.get("surface"),
        "inputs": batch.get("inputs") or [],
        "counts": counts,
        "results": results,
        "reloadable": bool(batch.get("text"))
        or any(r.get("kind") in ("magnet", "url") for r in batch.get("results", [])),
    }


# -- command line -----------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="qbfeed web",
        description="Open qbfeed in the browser. It listens on this computer only unless "
        "--lan is given.",
    )
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="port (default 8765)")
    parser.add_argument(
        "--lan",
        action="store_true",
        help="also listen on the network, for phones and tablets; needs --set-password first",
    )
    parser.add_argument("--set-password", action="store_true", help="set the web password and exit")
    parser.add_argument("--cert", help="TLS certificate file (PEM), to serve https")
    parser.add_argument("--key", help="TLS key file (PEM) for --cert")
    parser.add_argument("--no-open", action="store_true", help="don't open a browser")
    parser.add_argument("--url", help="qBittorrent Web UI address (env QBT_URL)")
    parser.add_argument("--username", help="qBittorrent user (env QBT_USERNAME)")
    parser.add_argument("--config", help="config file (env QBFEED_CONFIG)")
    return parser


def lan_addresses() -> list[str]:
    addresses = set()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 9))  # no packet is sent; this picks the outgoing address
            addresses.add(probe.getsockname()[0])
    except OSError:
        pass
    return sorted(a for a in addresses if not ipaddress.ip_address(a).is_loopback)


def serve(
    state: State, host: str, port: int, cert: str | None, key: str | None
) -> ThreadingHTTPServer:
    static = resources.files("qbfeed.web") / "static"
    handler = make_handler(state, static)
    last_error: OSError | None = None
    for candidate in [port] + ([port + n for n in range(1, 10)] if port else []):
        try:
            server = ThreadingHTTPServer((host, candidate), handler)
            break
        except OSError as exc:
            last_error = exc
    else:
        raise SystemExit(f"qbfeed web: no free port from {port} to {port + 9} ({last_error})")
    server.daemon_threads = True
    if cert:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
        server.socket = context.wrap_socket(server.socket, server_side=True)
    return server


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        settings = config.load(args.config, url=args.url, username=args.username)
    except config.ConfigError as exc:
        sys.stderr.write(f"qbfeed: {exc}\n")
        return 2
    for warning in settings.warnings:
        sys.stderr.write(f"qbfeed: warning: {warning}\n")

    if args.set_password:
        path = settings.config_path or config.default_config_path()[0]
        first = getpass.getpass("New web password: ")
        if len(first) < 10:
            sys.stderr.write("qbfeed: use at least 10 characters.\n")
            return 2
        if getpass.getpass("Again: ") != first:
            sys.stderr.write("qbfeed: the two passwords differ; nothing was changed.\n")
            return 2
        config.set_web_password_hash(path, hash_password(first))
        print(f"Saved in {config.short_path(path)}. Start with: qbfeed web --lan")
        return 0
    if args.lan and not settings.web_password_hash:
        sys.stderr.write(
            "qbfeed: --lan needs a web password first: run 'qbfeed web --set-password'.\n"
        )
        return 2
    if bool(args.cert) != bool(args.key):
        sys.stderr.write("qbfeed: --cert and --key go together.\n")
        return 2

    state = State(settings, lan=args.lan)
    host = "0.0.0.0" if args.lan else "127.0.0.1"  # noqa: S104 - network mode is opt-in
    server = serve(state, host, args.port, args.cert, args.key)
    scheme = "https" if args.cert else "http"
    port = server.server_address[1]
    local = f"{scheme}://127.0.0.1:{port}/"
    print(f"qbfeed web is running at {local}")
    if args.lan:
        for address in lan_addresses():
            print(f"  on your network: {scheme}://{address}:{port}/ (web password required)")
        if not args.cert:
            print("  traffic on the network is not encrypted; add --cert and --key for https")
    print("Press Ctrl-C to stop.")
    if not args.no_open and sys.stdout.isatty():
        webbrowser.open(local)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()
    return 0
