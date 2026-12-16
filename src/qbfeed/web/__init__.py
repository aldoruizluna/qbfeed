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
import shutil
import socket
import ssl
import sys
import threading
import time
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from .. import __version__, config, history
from ..client import AddResult, AuthFailed, QBittorrentError
from ..downloads import DownloadManager, Job, name_from_url, safe_name, short_home
from ..engine import (
    InputError,
    Session,
    Source,
    check_existing,
    find,
    probe_with_reason,
    source_from_bytes,
    split,
)
from ..extract import FORMATS
from ..models import Item, Meta, redact_url

DEFAULT_PORT = 8765
MAX_BODY = 24 * 1024 * 1024  # 16 MiB of input, base64 and JSON around it
PBKDF2_ROUNDS = 600_000
LOGIN_LIMIT, LOGIN_LOCK = 5, 60.0
STATUS_TTL = 20.0
FILE_LIST_CAP = 2000  # files listed per torrent in the page; the rest are counted
PROBE_WORKERS = 6
PROBE_LIMIT = 300  # links read per batch to learn sizes; more are left to qBittorrent
HOLD_WAIT = 120.0  # seconds to wait for a magnet's file list
HELD_WAITING = "stopped in qBittorrent, getting its file list"
HELD_READY = "stopped in qBittorrent until you add it"
RELEASED = "released: its file list was fetched, but it was never added"
STATIC_TYPES = {
    "app.css": "text/css; charset=utf-8",
    "app.js": "text/javascript; charset=utf-8",
    "icon.svg": "image/svg+xml",
    "nunito-latin.woff2": "font/woff2",
    "nunito-latin-ext.woff2": "font/woff2",
    "nunito-OFL.txt": "text/plain; charset=utf-8",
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
    pending: set[str] = field(default_factory=set)  # download jobs still running
    finished: bool = False
    stopped: set[str] = field(default_factory=set)
    recorded: bool = False
    statuses: dict[str, str] = field(default_factory=dict)  # before adding: would_add, exists
    probing: bool = False  # links are still being read for sizes and file lists
    held: dict[str, str] = field(default_factory=dict)  # row id -> hash of a magnet waiting
    fetching: set[str] = field(default_factory=set)  # held rows still waiting for files
    problems: dict[str, str] = field(default_factory=dict)  # row id -> why its link can't be read
    details: dict[str, str] = field(default_factory=dict)  # row id -> note shown before adding


class State:
    """Everything the server remembers between requests."""

    def __init__(self, settings: config.Settings, lan: bool) -> None:
        self.settings = settings
        self.lan = lan
        self.token = secrets.token_urlsafe(32)
        self.sessions: set[str] = set()
        self.failures: dict[str, tuple[int, float]] = {}
        self.batches: dict[str, Batch] = {}
        self.added: dict[str, float] = load_watched()  # info hash -> when it was added here
        self.sources: dict[str, Item] = {}  # info hash -> what was added, so Remove can be undone
        self.skips: dict[str, set[str]] = {}  # info hash -> the files left out when it was added
        self.stopped_at_removal: dict[str, bool] = {}  # info hash -> it was stopped when removed
        self.added_before_removal: dict[str, float] = {}  # info hash -> when it was first added
        self.link_adds: list[float] = []  # when link-based torrents were sent (hash unknown)
        self.lock = threading.RLock()  # one conversation with qBittorrent at a time
        self.record_lock = threading.Lock()  # a batch reaches the history once
        self.session = Session(settings)
        self._status: tuple[float, dict] | None = None
        self.downloads = DownloadManager(workers=2, on_done=self.download_done)

    def download_done(self, job: Job) -> None:
        """A download ended: keep its result, and write the batch's history once all are done."""
        batch_id, _, item_id = job.id.partition(":")
        batch = self.batches.get(batch_id)
        if batch is None:
            return
        item = batch.items[item_id]
        result = item_json(item_id, item, job.state, job.detail)
        result["stamped"] = job.finished
        with self.record_lock:
            batch.results[item_id] = result
            batch.pending.discard(job.id)
        self.record_when_done(batch)

    def record_when_done(self, batch: Batch) -> int:
        """Write the batch to the history once it is finished and no download is running.

        Returns how many results were written (0 while downloads are still running).
        """
        with self.record_lock:
            if not batch.finished or batch.pending or batch.recorded:
                return 0
            batch.recorded = True
        return record_batch(batch)

    def watch(self, info_hash: str, when: float) -> None:
        """Keep a torrent on the Watching list, across restarts of the server."""
        self.added[info_hash] = when
        save_watched(self.added)

    def unwatch(self, info_hash: str) -> None:
        self.added.pop(info_hash, None)
        save_watched(self.added)

    def probe_one(self, batch: Batch, item_id: str) -> None:
        """Read one link for its size and files; keep the reason when it can't be read."""
        found, reason = probe_with_reason(batch.items[item_id])
        batch.items[item_id] = found
        if reason:
            batch.problems[item_id] = reason
        else:
            batch.problems.pop(item_id, None)
        if found.kind == "download" and found.size and self.already_saved(found):
            batch.statuses[item_id] = "exists"
            batch.details[item_id] = "already in the download folder"

    def already_saved(self, item: Item) -> bool:
        """A file of the same name and size is already in the download folder."""
        folder = self.settings.download_dir
        names = {name_from_url(item.source), safe_name(item.name or "")} - {"", "download"}
        for name in names:
            target = folder / name
            try:
                if target.is_file() and target.stat().st_size == item.size:
                    return True
            except OSError:
                continue
        return False

    def probe_batch(self, batch: Batch, ids: list[str]) -> None:
        """Read .torrent links in memory and ask file servers for sizes, in the background."""
        try:
            with ThreadPoolExecutor(PROBE_WORKERS) as pool:
                list(pool.map(lambda item_id: self.probe_one(batch, item_id), ids))
            hashes = [batch.items[i] for i in ids if batch.items[i].info_hash]
            if hashes:
                with self.lock:
                    existing, problem = check_existing(self.session, hashes)
                    if problem is not None:
                        self.session = Session(self.settings)
                    sizes = self.sizes_in_qbittorrent(
                        [i for i in hashes if i.info_hash in existing]
                    )
                for item_id in ids:
                    item = batch.items[item_id]
                    if item.info_hash in existing:
                        batch.statuses[item_id] = "exists"
                        if not item.size and item.info_hash in sizes:
                            batch.items[item_id] = replace(item, size=sizes[item.info_hash])
        finally:
            batch.probing = False

    def hold(self, batch: Batch, item_id: str, edits: dict[str, Any]) -> dict[str, Any]:
        """Put a magnet into qBittorrent, stopped as soon as its file list arrives."""
        item = apply_edits(batch.items[item_id], edits)
        batch.items[item_id] = item
        if item_id not in batch.held:
            with self.lock:
                try:
                    if not batch.connected:
                        self.session.connect()
                        batch.connected = True
                    outcome = self.session.hold_for_files(item)
                except QBittorrentError as exc:
                    self.session = Session(self.settings)
                    raise HTTPError(502, str(exc), qbittorrent=error_info(exc)) from exc
            if outcome.status == "exists":
                batch.statuses[item_id] = "exists"
                batch.details[item_id] = outcome.detail
                return batch_row(batch, item_id)
            if outcome.status == "failed":
                batch.problems[item_id] = outcome.detail
                return batch_row(batch, item_id)
            batch.held[item_id] = item.info_hash or ""
            batch.fetching.add(item_id)  # on Watching only once it is added
            threading.Thread(
                target=self.wait_for_files,
                args=(batch, item_id, item.info_hash),
                daemon=True,
            ).start()
        return batch_row(batch, item_id)

    def release(self, batch: Batch, ids: list[str] | None = None) -> list[str]:
        """Take held magnets that were never added back out of qBittorrent."""
        released = []
        for item_id in list(batch.held):
            if ids is not None and item_id not in ids:
                continue
            info_hash = batch.held.pop(item_id)
            batch.fetching.discard(item_id)
            with self.lock:
                try:
                    self.session.remove([info_hash])
                except QBittorrentError:
                    self.session = Session(self.settings)
            self.unwatch(info_hash)
            released.append(item_id)
        return released

    def sizes_in_qbittorrent(self, items: list[Item]) -> dict[str, int]:
        """The size qBittorrent reports for torrents it already has (call holding the lock)."""
        wanted = [i.info_hash for i in items if i.info_hash and not i.size]
        if not wanted:
            return {}
        try:
            torrents = self.session.torrents(wanted)
        except QBittorrentError:
            return {}
        sizes = {}
        for torrent in torrents:
            size = torrent.get("total_size") or torrent.get("size")
            for key in ("hash", "infohash_v1"):
                value = str(torrent.get(key) or "").lower()
                if value and isinstance(size, int) and size > 0:
                    sizes[value] = size
        return sizes

    def wait_for_files(self, batch: Batch, item_id: str, info_hash: str) -> None:
        """Poll qBittorrent until a held magnet's file list arrives."""
        deadline = time.monotonic() + HOLD_WAIT
        try:
            while time.monotonic() < deadline:
                try:
                    with self.lock:
                        files = self.session.torrent_files(info_hash)
                except QBittorrentError:
                    files = []
                if files:
                    item = batch.items[item_id]
                    batch.items[item_id] = replace(
                        item, files=tuple(files), size=sum(n for _, n in files)
                    )
                    return
                time.sleep(1.0)
        finally:
            batch.fetching.discard(item_id)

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

    def download_status(self) -> dict[str, Any]:
        """Where qbfeed saves files itself, and the free space there."""
        folder = self.settings.download_dir
        try:
            free = shutil.disk_usage(folder if folder.exists() else folder.parent).free
        except OSError:
            free = None
        return {
            "dir": short_home(folder),
            "free_space": free,
            "from": self.settings.download_dir_from,
        }


def error_info(exc: QBittorrentError) -> dict[str, str]:
    return {
        "kind": "auth" if isinstance(exc, AuthFailed) else "connection",
        "message": str(exc),
        "short": exc.short,
        "hint": exc.hint,
    }


def item_json(item_id: str, item: Item, status: str, detail: str = "") -> dict[str, Any]:
    if item.kind in ("url", "download"):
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
        "files": [{"path": path, "size": size} for path, size in item.files[:FILE_LIST_CAP]],
        "file_count": len(item.files),
    }


def batch_row(batch: Batch, item_id: str) -> dict[str, Any]:
    """One row of a batch as the page sees it before it is added."""
    item = batch.items[item_id]
    if item_id in batch.held:
        fetching = item_id in batch.fetching
        row = item_json(item_id, item, "held", HELD_WAITING if fetching else HELD_READY)
        row["held"], row["fetching"] = True, fetching
    else:
        status = batch.statuses.get(item_id, "would_add")
        row = item_json(item_id, item, status, batch.details.get(item_id, ""))
    if item_id in batch.problems:
        row["problem"] = batch.problems[item_id]
    return row


def watched_path() -> Path:
    return config.state_dir() / "watched.json"


def load_watched() -> dict[str, float]:
    try:
        data = json.loads(watched_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(k): float(v) for k, v in data.items() if isinstance(v, (int, float))}


def save_watched(added: dict[str, float]) -> None:
    """The newest 500 torrents added from the page, readable only by this user."""
    newest = dict(sorted(added.items(), key=lambda kv: kv[1])[-500:])
    path = watched_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path.with_suffix(".tmp"), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(newest, handle)
        os.replace(path.with_suffix(".tmp"), path)
    except OSError:
        pass  # Watching then forgets on restart, nothing worse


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
                    "downloads": state.download_status(),
                },
            )

        def api_settings(self) -> None:
            """Change the defaults and the download folder, in the config file."""
            data = self.read_json()
            raw = data.get("defaults") if isinstance(data.get("defaults"), dict) else {}

            def text(value: Any, what: str) -> str:
                value = str(value or "").strip()
                if len(value) > 4096 or any(ord(ch) < 0x20 for ch in value):
                    raise HTTPError(400, f"the {what} holds characters a setting can't")
                return value

            category = text(raw.get("category"), "category")
            if category and not valid_category(category):
                raise HTTPError(
                    400,
                    "a category can't hold a backslash, two slashes in a row, "
                    "or start or end with a slash",
                )
            tags = [text(t, "tags") for t in clean_tags(raw.get("tags"))]
            save_path = text(raw.get("save_path"), "save path")
            paused = raw.get("paused")
            if paused not in (True, False, None):
                raise HTTPError(400, "stopped must be true or false")
            # The folder is changed only when the request names it: a folder chosen by a
            # flag for this run must never be written into the file by saving something else.
            folder_given = "download_dir" in data
            folder_text = text(data.get("download_dir"), "download folder")
            folder = Path(folder_text).expanduser() if folder_text else None
            if folder is not None and not folder.is_absolute():
                raise HTTPError(400, "the download folder must be a full path, such as ~/Downloads")
            if folder is not None and not folder.is_dir():
                raise HTTPError(400, f"{short_home(folder)} is not a folder on this computer")
            path = state.settings.config_path or config.default_config_path()[0]
            values = {
                "defaults": {
                    "category": category or None,
                    "tags": tags or None,
                    "save_path": save_path or None,
                    "paused": True if paused else None,
                },
            }
            if folder_given:
                values["downloads"] = {"dir": str(folder) if folder else None}
            try:
                config.set_tables(path, values)
            except (OSError, config.ConfigError) as exc:
                raise HTTPError(500, f"the settings could not be saved: {exc}") from exc
            state.settings.config_path = path
            state.settings.defaults = Meta(
                category or None, tuple(tags), save_path or None, True if paused else None
            )
            note = ""
            if not folder_given:
                pass
            elif state.settings.download_dir_from in ("--download-dir", "QBFEED_DOWNLOAD_DIR"):
                note = (
                    f"{state.settings.download_dir_from} still chooses the download folder "
                    "while this qbfeed runs."
                )
            else:
                state.settings.download_dir = folder or Path.home() / "Downloads"
                state.settings.download_dir_from = "config" if folder else "default"
            self.send_json(200, {"ok": True, "config": state.settings.config_name(), "note": note})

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
            original = batch.items.get(str(data.get("id") or ""))
            if original is None:
                raise HTTPError(404, "that torrent is not in this list")
            edits = data.get("edits") or {}
            item = apply_edits(original, edits)
            item_id = str(data["id"])
            batch.items[item_id] = item
            skip = skipped_files(item, edits)
            if item.kind == "download":
                job_id = f"{batch.id}:{data['id']}"
                with state.record_lock:
                    batch.pending.add(job_id)
                state.downloads.submit(job_id, item, state.settings.download_dir)
                where = short_home(state.settings.download_dir)
                result = item_json(str(data["id"]), item, "queued", f"downloading to {where}")
                result["job"] = job_id
                result["stamped"] = time.time()
                return self.send_json(200, result)
            with state.lock:
                try:
                    if not batch.connected:
                        state.session.connect()
                        batch.connected = True
                    held = batch.held.get(item_id)
                    if held:
                        # It went in with the options of the moment it was held; send what changed.
                        state.session.adjust(held, original, item)
                        if skip:
                            state.session.apply_choice(held, skip, start=not item.meta.paused)
                        elif not item.meta.paused:
                            state.session.start([held])
                        kept = f"{len(item.files) - len(skip)} of {len(item.files)} files"
                        outcome = AddResult("added", kept if skip else "")
                        del batch.held[item_id]
                    elif skip:
                        outcome = state.session.add_choosing(item, skip)
                    else:
                        outcome = state.session.add(item)
                except QBittorrentError as exc:
                    state.session = Session(state.settings)
                    raise HTTPError(502, str(exc), qbittorrent=error_info(exc)) from exc
            stamped = time.time()
            if outcome.status in ("added", "queued", "exists"):
                if item.info_hash:
                    state.watch(item.info_hash, stamped)
                    state.sources[item.info_hash] = item
                    state.skips[item.info_hash] = skip
                else:
                    state.link_adds.append(stamped)
            result = item_json(str(data["id"]), item, outcome.status, outcome.detail)
            result["stamped"] = stamped
            if skip and item.files:
                result["size"] = sum(size for path, size in item.files if path not in skip)
            batch.results[str(data["id"])] = result
            self.send_json(200, result)

        def api_batch(self) -> None:
            """What reading the links has learned since Find: sizes, names, files, exists."""
            query = parse_qs(urlsplit(self.path).query)
            batch = state.batches.get((query.get("batch") or [""])[0])
            if batch is None:
                raise HTTPError(410, "this list is no longer on the server")
            rows = [batch_row(batch, item_id) for item_id in batch.order]
            self.send_json(200, {"probing": batch.probing, "items": rows})

        def batch_and_id(self, data: dict[str, Any]) -> tuple[Batch, str]:
            batch = state.batches.get(str(data.get("batch") or ""))
            item_id = str(data.get("id") or "")
            if batch is None or item_id not in batch.items:
                raise HTTPError(410, "this list is no longer on the server; find again")
            return batch, item_id

        def api_files_fetch(self) -> None:
            """Put a magnet in qBittorrent, stopped as soon as its file list arrives."""
            data = self.read_json()
            batch, item_id = self.batch_and_id(data)
            item = batch.items[item_id]
            if item.kind != "magnet" or not item.info_hash:
                raise HTTPError(400, "only a magnet with a BitTorrent v1 hash waits for its files")
            self.send_json(200, state.hold(batch, item_id, data.get("edits") or {}))

        def api_files_fetch_all(self) -> None:
            """Get sizes and file lists for every magnet in the list that has none yet."""
            data = self.read_json()
            batch = state.batches.get(str(data.get("batch") or ""))
            if batch is None:
                raise HTTPError(410, "this list is no longer on the server; find again")
            edits = data.get("edits") if isinstance(data.get("edits"), dict) else {}
            wanted = data.get("ids") if isinstance(data.get("ids"), list) else batch.order
            rows = []
            for item_id in [str(i) for i in wanted if str(i) in batch.items]:
                item = batch.items[item_id]
                if item.kind != "magnet" or not item.info_hash or item.size:
                    continue
                if batch.statuses.get(item_id, "would_add") != "would_add":
                    continue
                rows.append(state.hold(batch, item_id, edits.get(item_id) or {}))
            self.send_json(200, {"items": rows})

        def api_release(self) -> None:
            """Take held magnets the user doesn't want back out of qBittorrent."""
            data = self.read_json()
            batch = state.batches.get(str(data.get("batch") or ""))
            if batch is None:
                return self.send_json(200, {"released": []})
            ids = data.get("ids") if isinstance(data.get("ids"), list) else None
            released = state.release(batch, [str(i) for i in ids] if ids is not None else None)
            self.send_json(200, {"released": released})

        def api_probe(self) -> None:
            """Try reading one link again."""
            data = self.read_json()
            batch, item_id = self.batch_and_id(data)
            state.probe_one(batch, item_id)
            item = batch.items[item_id]
            if item.info_hash and item_id not in batch.problems:
                with state.lock:
                    existing, _ = check_existing(state.session, [item])
                if item.info_hash in existing:
                    batch.statuses[item_id] = "exists"
            self.send_json(200, batch_row(batch, item_id))

        def api_space(self) -> None:
            """Free space for a save path, when qBittorrent runs on this computer."""
            path = (parse_qs(urlsplit(self.path).query).get("path") or [""])[0]
            host = (urlsplit(state.settings.url).hostname or "").lower()
            if host not in ("127.0.0.1", "localhost", "::1"):
                return self.send_json(
                    200, {"free": None, "why": "qBittorrent is on another computer"}
                )
            folder = Path(path).expanduser()
            while not folder.exists() and folder != folder.parent:
                folder = folder.parent
            try:
                free = shutil.disk_usage(folder).free
            except OSError:
                return self.send_json(200, {"free": None, "why": "that folder can't be read"})
            self.send_json(200, {"free": free})

        def api_torrents_readd(self) -> None:
            """Undo a Remove: add the same torrent again, as it was sent."""
            data = self.read_json()
            info_hash = str(data.get("hash") or "").lower()
            item = state.sources.get(info_hash)
            if item is None:
                raise HTTPError(404, "that torrent can no longer be added again from here")
            first_added = state.added_before_removal.pop(info_hash, time.time())
            if state.stopped_at_removal.pop(info_hash, False):  # it comes back as it was
                item = replace(item, meta=replace(item.meta, paused=True))
            skip = state.skips.get(info_hash, set())
            with state.lock:
                try:
                    if skip:
                        outcome = state.session.add_choosing(item, skip)
                    else:
                        outcome = state.session.add(item)
                except QBittorrentError as exc:
                    state.session = Session(state.settings)
                    raise HTTPError(502, str(exc), qbittorrent=error_info(exc)) from exc
            if outcome.status in ("added", "queued", "exists"):
                state.watch(info_hash, first_added)  # its place on Watching is kept
            self.send_json(200, {"status": outcome.status, "detail": outcome.detail})

        def torrents_action(self, action: str) -> None:
            data = self.read_json()
            wanted = data.get("hashes") if isinstance(data.get("hashes"), list) else []
            hashes = [str(h).lower() for h in wanted if str(h).lower() in state.added]
            if not hashes:
                raise HTTPError(404, "none of these torrents was added from this page")
            with state.lock:
                try:
                    if action == "remove":  # remember which were stopped, for Undo
                        for row in state.session.torrents(hashes):
                            word = str(row.get("state") or "")
                            info_hash = str(row.get("hash") or "").lower()
                            state.stopped_at_removal[info_hash] = word.startswith(
                                ("paused", "stopped")
                            )
                    getattr(state.session, action)(hashes)
                except QBittorrentError as exc:
                    state.session = Session(state.settings)
                    raise HTTPError(502, str(exc), qbittorrent=error_info(exc)) from exc
            if action == "remove":
                for info_hash in hashes:
                    state.added_before_removal[info_hash] = state.added.get(info_hash, time.time())
                    state.unwatch(info_hash)
            self.send_json(200, {"ok": True, "hashes": hashes})

        def api_torrents_start(self) -> None:
            self.torrents_action("start")

        def api_torrents_stop(self) -> None:
            self.torrents_action("stop")

        def api_torrents_remove(self) -> None:
            self.torrents_action("remove")

        def api_finish(self) -> None:
            data = self.read_json()
            batch = state.batches.get(str(data.get("batch") or ""))
            if batch is None:
                raise HTTPError(410, "this list is no longer on the server")
            for item_id in state.release(batch):
                batch.results[item_id] = item_json(
                    item_id, batch.items[item_id], "not_sent", RELEASED
                )
            for item_id in batch.order:  # what was given, not only what was sent
                if item_id not in batch.results and batch.statuses.get(item_id) == "exists":
                    batch.results[item_id] = item_json(
                        item_id, batch.items[item_id], "exists", batch.details.get(item_id, "")
                    )
            with state.record_lock:
                batch.stopped = {str(i) for i in data.get("not_sent") or []}
                batch.finished = True
                waiting = len(batch.pending)
            recorded = state.record_when_done(batch)
            self.send_json(200, {"ok": True, "recorded": recorded, "waiting_for": waiting})

        def api_download_stop(self) -> None:
            data = self.read_json()
            state.downloads.stop(str(data.get("job") or ""))
            self.send_json(200, {"ok": True})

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
                # Magnets held for their file lists are not added yet: never listed.
                held = {h for b in state.batches.values() for h in b.held.values()}
                try:
                    hashes = [h for h in state.added if h not in held]
                    torrents = state.session.torrents(hashes)
                    if state.link_adds:
                        seen = {t.get("hash") for t in torrents}
                        recent = state.session.added_since(min(state.link_adds))
                        torrents += [
                            t
                            for t in recent
                            if t.get("hash") not in seen and t.get("hash") not in held
                        ]
                except QBittorrentError as exc:
                    state.session = Session(state.settings)
                    raise HTTPError(502, str(exc), qbittorrent=error_info(exc)) from exc
            fields = ("hash", "name", "progress", "dlspeed", "upspeed", "eta", "state", "size")
            rows = [{k: t.get(k) for k in (*fields, "category", "added_on")} for t in torrents]
            for (
                row
            ) in rows:  # added means when Add was pressed here, not when qBittorrent first saw it
                if row.get("hash") in state.added:
                    row["added_on"] = int(state.added[row["hash"]])
            for row in rows:
                row["kind"] = "torrent"
            for job in state.downloads.snapshot():
                rows.append(
                    {
                        "kind": "download",
                        "hash": job["id"],
                        "name": job["name"],
                        "progress": job["progress"],
                        "dlspeed": job["speed"],
                        "state": job["state"],
                        "size": job["size"],
                        "received": job["received"],
                        "detail": job["detail"],
                        "added_on": job["started"],
                    }
                )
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
        ("POST", "/api/settings"): Handler.api_settings,
        ("POST", "/api/add"): Handler.api_add,
        ("POST", "/api/finish"): Handler.api_finish,
        ("POST", "/api/download/stop"): Handler.api_download_stop,
        ("GET", "/api/batch"): Handler.api_batch,
        ("POST", "/api/files/fetch"): Handler.api_files_fetch,
        ("POST", "/api/files/fetch-all"): Handler.api_files_fetch_all,
        ("POST", "/api/release"): Handler.api_release,
        ("POST", "/api/probe"): Handler.api_probe,
        ("GET", "/api/space"): Handler.api_space,
        ("POST", "/api/torrents/readd"): Handler.api_torrents_readd,
        ("POST", "/api/torrents/start"): Handler.api_torrents_start,
        ("POST", "/api/torrents/stop"): Handler.api_torrents_stop,
        ("POST", "/api/torrents/remove"): Handler.api_torrents_remove,
        ("GET", "/api/source"): Handler.api_source,
        ("GET", "/api/watch"): Handler.api_watch,
        ("GET", "/api/history"): Handler.api_history,
        ("POST", "/api/history/reload"): Handler.api_history_reload,
        ("POST", "/api/history/delete"): Handler.api_history_delete,
        ("POST", "/api/history/clear"): Handler.api_history_clear,
        ("POST", "/api/logout"): Handler.logout,
    }
    return Handler


def record_batch(batch: Batch) -> int:
    """Write a finished batch to the history: every result, what was stopped, and the rows
    that were left out (unticked, or a link that could not be read), with why."""
    record = dict(batch.record)
    record["results"] = []
    for item_id in batch.order:
        item = batch.items[item_id]
        if item_id in batch.results:
            result = batch.results[item_id]
            row = history.result_record(item, result["status"], result["detail"])
            if result.get("size") is not None:  # the files chosen, not the whole torrent
                row["size"] = result["size"]
            record["results"].append(row)
        elif item_id in batch.stopped:
            record["results"].append(history.result_record(item, "not_sent"))
        elif batch.statuses.get(item_id, "would_add") == "would_add":
            # The Add tab's own words: "Not ticked", or the Problem and its reason.
            problem = batch.problems.get(item_id)
            status, why = ("problem", problem) if problem else ("unticked", "left unticked")
            record["results"].append(history.result_record(item, status, why))
    if record["results"]:
        history.record(record)
    return len(record["results"])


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


def valid_category(name: str) -> bool:
    """qBittorrent's rule for category names (they may nest with single slashes)."""
    return (
        bool(name)
        and "\\" not in name
        and "//" not in name
        and not name.startswith("/")
        and not name.endswith("/")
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
    return replace(item, meta=meta, rename=rename)


def skipped_files(item: Item, edits: dict[str, Any]) -> set[str]:
    """The files the user unticked, limited to files the torrent has; never all of them."""
    raw = edits.get("skip_files") if isinstance(edits, dict) else None
    if not isinstance(raw, list) or not item.files:
        return set()
    known = {path for path, _ in item.files}
    skip = {str(p) for p in raw} & known
    return skip if len(skip) < len(known) else set()


def find_batch(
    state: State, sources: list[Source], data: dict[str, Any], text: str
) -> dict[str, Any]:
    fmt = str(data.get("format") or "auto")
    if fmt not in FORMATS:
        raise HTTPError(400, f"unknown format {fmt}")
    try:
        found = find(
            sources,
            fmt,
            bool(data.get("any_url")),
            defaults_from(data, state.settings),
            any_file=bool(data.get("any_file")),
        )
    except InputError as exc:
        raise HTTPError(400, str(exc)) from exc
    torrents, _ = split(found.items)
    with state.lock:
        existing, problem = check_existing(state.session, torrents)
        if problem is not None:
            state.session = Session(state.settings)
        sizes = state.sizes_in_qbittorrent([i for i in torrents if i.info_hash in existing])
    found.items = [
        replace(i, size=sizes[i.info_hash]) if not i.size and i.info_hash in sizes else i
        for i in found.items
    ]
    batch_id = secrets.token_hex(6)
    items = {f"t{n}": item for n, item in enumerate(found.items)}
    labels = [s.label for s in sources]
    record = history.new_batch("web", labels, text)
    record["id"] = batch_id
    batch = Batch(batch_id, items, list(items), record)
    batch.statuses = {
        item_id: "exists" if item.info_hash and item.info_hash in existing else "would_add"
        for item_id, item in items.items()
    }
    state.remember(batch)
    unread = [
        item_id
        for item_id, item in items.items()
        if (item.kind == "url" and item.data is None) or (item.kind == "download" and not item.size)
    ][:PROBE_LIMIT]
    if unread:
        batch.probing = True
        threading.Thread(target=state.probe_batch, args=(batch, unread), daemon=True).start()
    rows = [item_json(item_id, item, batch.statuses[item_id]) for item_id, item in items.items()]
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
            "links": [redact_url(url) for url in found.ignored_links],
        },
        "probing": batch.probing,
        "warnings": found.warnings,
        "checked": (problem is None) if any(i.info_hash for i in torrents) else None,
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
    parser.add_argument(
        "--download-dir", help="where direct file links are saved (default ~/Downloads)"
    )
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
        settings = config.load(
            args.config, url=args.url, username=args.username, download_dir=args.download_dir
        )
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
