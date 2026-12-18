"""The engine every surface shares: read inputs, find torrents, talk to qBittorrent.

The CLI, the TUI and the web GUI all go through here, so they find the same torrents,
check them the same way and use the same words for what happened.
"""

from __future__ import annotations

import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field, replace
from urllib.parse import urlsplit

from . import config, rtf
from .bencode import is_torrent, torrent_info
from .client import AddResult, AuthFailed, ConnectionFailed, QBittorrentClient, QBittorrentError
from .extract import FORMAT_NAMES, FormatError, Options, dedupe, extract
from .models import Item, Meta

TORRENT_LINK_LIMIT = 16 * 1024 * 1024  # a .torrent read in memory is never larger than this

MAX_INPUT = 16 * 1024 * 1024

# One word per state, shared by every surface and by --json.
STATES = ("added", "saved", "queued", "exists", "failed", "invalid", "not_sent", "would_add")
LABELS = {
    "added": "added",
    "saved": "saved",
    "queued": "queued",
    "exists": "exists",
    "failed": "failed",
    "invalid": "invalid",
    "not_sent": "not sent",
    "would_add": "would add",
}


class InputError(Exception):
    """An input could not be read or did not match a forced format."""


@dataclass
class Source:
    """One input: text to search, or the bytes of a .torrent file."""

    label: str
    text: str | None = None
    data: bytes | None = None
    path: str | None = None  # where a .torrent file lives, for the added item
    base_dir: str | None = None  # .torrent paths in the text resolve here; None reads none
    wrapper: str | None = None  # the document the text came out of, e.g. "RTF"


def source_from_bytes(
    label: str, data: bytes, path: str | None = None, base_dir: str | None = None
) -> Source:
    """A file's bytes become a .torrent source when they are one, else text."""
    if len(data) > MAX_INPUT:
        raise InputError(f"{label} is larger than 16 MiB")
    if label.lower().endswith(".torrent") or is_torrent(data):
        return Source(label, data=data, path=path or label)
    if rtf.looks_like_rtf(data):
        return Source(label, text=rtf.to_text(data), base_dir=base_dir, wrapper="RTF")
    kind = binary_kind(data)
    if kind:
        name = os.path.basename(label)
        raise InputError(
            f"{name} is {kind}, not text; qbfeed reads text files (.txt, .json, .csv, .rtf, "
            "Markdown, HTML…) and .torrent files. Copy its text and paste it instead"
        )
    encoding = "utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    return Source(label, text=data.decode(encoding, errors="replace"), base_dir=base_dir)


_BINARY_SIGNATURES = (
    (b"%PDF-", "a PDF"),
    (b"PK\x03\x04", "a Word, Pages or zip file"),
    (b"\xd0\xcf\x11\xe0", "an old Word or Excel file"),
    (b"\x89PNG", "an image"),
    (b"\xff\xd8\xff", "an image"),
    (b"GIF8", "an image"),
)


def binary_kind(data: bytes) -> str | None:
    """What a file that can't be read as text is, in words; None for text."""
    for signature, kind in _BINARY_SIGNATURES:
        if data.startswith(signature):
            return kind
    head = data[:8192]
    if b"\x00" in head and not head.startswith((b"\xff\xfe", b"\xfe\xff")):
        return "a binary file"
    return None


def torrent_reason(exc: ValueError) -> str:
    """Why a .torrent file was refused, in words a person can act on."""
    text = str(exc)
    if "not a bencoded dictionary" in text:
        return "the file isn't a torrent"
    if "no info dictionary" in text:
        return "the file is a torrent container without the torrent's details"
    return "the torrent file is damaged"


@dataclass
class Invalid:
    item: Item
    reason: str


@dataclass
class Found:
    items: list[Item] = field(default_factory=list)
    invalid: list[Invalid] = field(default_factory=list)
    formats: list[str] = field(default_factory=list)  # machine names: json, text, torrent…
    flavors: list[str] = field(default_factory=list)  # what a person calls them
    warnings: list[str] = field(default_factory=list)
    labels: list[str] = field(default_factory=list)
    duplicates: int = 0
    web_links: int = 0
    ignored_links: list[str] = field(default_factory=list)  # the skipped web links (first 200)
    bad_magnets: int = 0
    empty_inputs: list[str] = field(default_factory=list)
    blank: bool = False  # every text input was empty

    def total_size(self, items: list[Item] | None = None) -> tuple[int, int]:
        """(known bytes, count of items whose size is unknown)."""
        chosen = self.items if items is None else items
        known = sum(i.size for i in chosen if i.size)
        return known, sum(1 for i in chosen if not i.size)


def flavor_name(flavor: str) -> str:
    return "plain text" if flavor == "text" else flavor


def find(
    sources: list[Source],
    fmt: str = "auto",
    any_url: bool = False,
    defaults: Meta | None = None,
    downloads: bool = True,
    any_file: bool = False,
) -> Found:
    """Read every source and return the torrents found, de-duplicated, with defaults applied."""
    found = Found()
    items: list[Item] = []
    texts = [s for s in sources if s.text is not None]
    for source in sources:
        if source.data is None:
            continue
        found.labels.append(source.label)
        try:
            info = torrent_info(source.data)
        except ValueError as exc:
            name = os.path.basename(source.label)
            item = Item("file", source.path or source.label, name, origin=source.label)
            found.invalid.append(Invalid(item, torrent_reason(exc)))
            continue
        items.append(
            Item(
                "file",
                source.path or source.label,
                info.name,
                info.info_hash,
                Meta(),
                None,
                source.label,
                source.data,
                info.size,
            )
        )
    if any(s.data is not None for s in sources):
        found.formats.append("torrent")
        found.flavors.append(".torrent file")
    for source in texts:
        found.labels.append(source.label)
        options = Options(
            any_url=any_url,
            base_dir=source.base_dir or "",
            read_paths=bool(source.base_dir),
            downloads=downloads,
            any_file=any_file,
        )
        try:
            result = extract(source.text or "", fmt, options)
        except FormatError as exc:
            raise InputError(
                f"{source.label} {exc}. Leave out -f to let qbfeed detect the format."
            ) from exc
        items += result.items
        found.warnings += [f"{source.label}: {w}" for w in result.warnings]
        found.web_links += result.skipped_links
        found.ignored_links = (found.ignored_links + result.skipped_urls)[:200]
        found.bad_magnets += result.bad_magnets
        found.duplicates += result.duplicates
        if not result.items:
            found.empty_inputs.append(source.label)
            continue
        if result.format not in found.formats:
            found.formats.append(result.format)
        flavor = flavor_name(result.flavor)
        if source.wrapper:
            flavor = f"{source.wrapper} ({flavor})"
        if flavor not in found.flavors:
            found.flavors.append(flavor)
    found.blank = (
        bool(texts)
        and not any(s.data is not None for s in sources)
        and all(not (s.text or "").strip() for s in texts)
    )
    unique = dedupe(items)
    found.duplicates += len(items) - len(unique)
    found.items = [i.with_defaults(defaults or Meta()) for i in unique]
    return found


@dataclass
class Connection:
    version: str
    webapi: str
    user: str | None  # None: no login, qBittorrent lets this address in


class Session:
    """Talks to one qBittorrent for one run, a TUI session or the web server."""

    def __init__(self, settings: config.Settings, timeout: float | None = None) -> None:
        self.settings = settings
        self.client = QBittorrentClient(
            settings.url,
            settings.username,
            settings.password,
            timeout or settings.timeout,
            password_hint=settings.where_password_goes(),
            login_hint=settings.login_hint(),
            password_from=settings.password_from,
        )
        self._logged_in = False
        self._categories: set[str] | None = None

    @property
    def url(self) -> str:
        return self.client.base_url

    def login(self) -> None:
        if not self._logged_in:
            try:
                self.client.login()
            except config.ConfigError as exc:  # password_command failed
                raise AuthFailed(str(exc), short="password_command failed") from exc
            self._logged_in = True

    def connect(self) -> Connection:
        """Log in and read the versions: proves qBittorrent answers before anything is sent."""
        self.login()
        return Connection(
            self.client.app_version(), self.client.webapi_version(), self.settings.username
        )

    def existing(self, items: list[Item]) -> set[str]:
        self.login()
        return self.client.existing_hashes([i.info_hash for i in items if i.info_hash])

    def ensure_category(self, name: str | None) -> None:
        """A category typed on the page that qBittorrent doesn't have yet is created first."""
        if not name:
            return
        self.login()
        if self._categories is None:
            self._categories = set(self.client.categories())
        if name not in self._categories:
            self.client.create_category(name)
            self._categories.add(name)

    def add(self, item: Item) -> AddResult:
        """Add one torrent. A refusal of a torrent qBittorrent already has reads as exists."""
        self.login()
        self.ensure_category(item.meta.category)
        return self._settle(item, self.client.add(item))

    def _settle(self, item: Item, result: AddResult) -> AddResult:
        """A refusal of a torrent qBittorrent already has reads as exists; a refused link
        names its host."""
        if result.status == "failed" and item.info_hash:
            try:
                if self.client.existing_hashes([item.info_hash]):
                    return AddResult("exists", "qBittorrent already had it")
                result.detail = {  # it is not in qBittorrent, so the refusal is about the torrent
                    "url": "qBittorrent refused the torrent this link holds",
                    "file": "qBittorrent refused the file: not a valid torrent",
                }.get(item.kind, "qBittorrent refused it: not a valid magnet")
            except QBittorrentError:
                pass
        if result.status == "failed" and item.kind == "url":
            host = urlsplit(item.source).hostname or ""
            result.detail = f"{host}: {result.detail}" if host else result.detail
        return result

    def categories(self) -> dict[str, str]:
        self.login()
        return self.client.categories()

    def tags(self) -> list[str]:
        self.login()
        return self.client.tags()

    def free_space(self) -> int | None:
        self.login()
        return self.client.free_space()

    def default_save_path(self) -> str:
        self.login()
        return self.client.default_save_path()

    def torrents(self, hashes: list[str]) -> list[dict]:
        self.login()
        return self.client.torrents(hashes) if hashes else []

    def added_since(self, since: float, limit: int = 50) -> list[dict]:
        """Torrents qBittorrent added at or after ``since`` (a Unix time), newest first."""
        self.login()
        recent = self.client.torrents(sort="added_on", reverse=True, limit=limit)
        return [t for t in recent if float(t.get("added_on") or 0) >= since - 2]

    # -- choosing files, and the torrents qbfeed added --------------------------

    def modern(self) -> bool:
        self.login()
        return self.client.modern()

    def add_choosing(self, item: Item, skip: set[str]) -> AddResult:
        """Add a torrent whose files are known, leaving out the paths in ``skip``.

        It goes in stopped, the left-out files are set to "do not download", and then it
        starts, unless it was meant to stay stopped.
        """
        if not skip or not item.info_hash:
            return self.add(item)
        self.login()
        self.ensure_category(item.meta.category)
        result = self._settle(item, self.client.add(item, stopped=True))
        if result.status != "added":
            return result
        try:
            self.apply_choice(item.info_hash, skip, start=not item.meta.paused, known=item.files)
        except QBittorrentError as exc:
            return AddResult("added", f"added with every file: {exc}")
        kept = len(item.files) - len(skip)
        return AddResult("added", f"{kept} of {len(item.files)} files")

    def hold_for_files(self, item: Item) -> AddResult:
        """Add a magnet that qBittorrent stops as soon as its file list arrives (version 5+)."""
        self.login()
        if not self.client.modern():
            raise QBittorrentError(
                "choosing a magnet's files before it starts needs qBittorrent 5 or later",
                short="needs qBittorrent 5",
            )
        self.ensure_category(item.meta.category)
        return self._settle(
            item, self.client.add(item, stopped=False, stop_condition="MetadataReceived")
        )

    def adjust(self, info_hash: str, was: Item, now: Item) -> None:
        """Bring a torrent already in qBittorrent (held for its file list) to the options
        chosen since it went in: category, tags, save path and name."""
        self.login()
        before, after = was.meta, now.meta
        hashes = [info_hash]
        if (after.category or "") != (before.category or ""):
            self.ensure_category(after.category)
            self.client.set_category(hashes, after.category or "")
        self.client.remove_tags(hashes, [t for t in before.tags if t not in after.tags])
        self.client.add_tags(hashes, [t for t in after.tags if t not in before.tags])
        if (after.save_path or "") != (before.save_path or ""):
            self.client.set_location(hashes, after.save_path or self.client.default_save_path())
        if now.rename and now.rename != was.rename:
            self.client.rename(info_hash, now.rename)

    def torrent_files(self, info_hash: str) -> list[tuple[str, int]]:
        """(path, size) per file in qBittorrent's order; [] until it has the file list."""
        self.login()
        files = sorted(self.client.files(info_hash), key=lambda f: int(f.get("index") or 0))
        return [(str(f.get("name") or ""), int(f.get("size") or 0)) for f in files]

    def apply_choice(
        self,
        info_hash: str,
        skip: set[str],
        *,
        start: bool,
        known: tuple[tuple[str, int], ...] = (),
        wait: float = 15.0,
    ) -> None:
        """Set the files in ``skip`` to "do not download", then start the torrent if asked.

        ``known`` is the file list read from the .torrent itself: positions are matched to
        qBittorrent's numbering when the sizes agree, else names are compared.
        """
        self.login()
        deadline = time.monotonic() + wait
        files = self.client.files(info_hash)
        while not files and time.monotonic() < deadline:
            time.sleep(0.3)
            files = self.client.files(info_hash)
        if not files:
            raise QBittorrentError("qBittorrent has not got this torrent's file list yet")
        files.sort(key=lambda f: int(f.get("index") or 0))
        same = len(known) == len(files) and all(
            size == int(f.get("size") or 0) for (_, size), f in zip(known, files, strict=True)
        )
        if same:
            indexes = [
                int(f["index"]) for (path, _), f in zip(known, files, strict=True) if path in skip
            ]
        else:
            indexes = [
                int(f["index"])
                for f in files
                if str(f.get("name")) in skip
                or any(str(f.get("name")).endswith("/" + path) for path in skip)
            ]
        self.client.set_file_priority(info_hash, indexes, 0)
        if start:
            self.client.start([info_hash])

    def start(self, hashes: list[str]) -> None:
        self.login()
        self.client.start(hashes)

    def stop(self, hashes: list[str]) -> None:
        self.login()
        self.client.stop(hashes)

    def remove(self, hashes: list[str]) -> None:
        """Remove from qBittorrent; the downloaded files stay on disk."""
        self.login()
        self.client.remove(hashes)


def probe(item: Item, timeout: float = 8.0) -> Item:
    """Learn what a link holds without saving anything (see probe_with_reason)."""
    return probe_with_reason(item, timeout)[0]


def probe_with_reason(item: Item, timeout: float = 8.0) -> tuple[Item, str | None]:
    """Learn what a link holds without saving anything, and why not when it can't.

    A .torrent link is read in memory: its hash, name, size and files, and the bytes are
    kept so qBittorrent is sent the same torrent. A link to a file is asked for its size.
    Anything that cannot be read leaves the item as it was (qBittorrent then fetches the
    .torrent link itself, as before) and returns the reason in plain words.
    """
    if item.kind == "url" and item.data is None:
        return _read_torrent_link(item, timeout)
    if item.kind == "download" and item.size is None:
        return _ask_size(item, timeout)
    return item, None


def _open(url: str, timeout: float, method: str = "GET", headers: dict | None = None):
    from . import __version__

    request = urllib.request.Request(
        url, method=method, headers={"User-Agent": f"qbfeed/{__version__}", **(headers or {})}
    )
    return urllib.request.urlopen(request, timeout=timeout)  # noqa: S310 - http(s) links only


def _why(exc: BaseException) -> str:
    """A failed request in plain words."""
    if isinstance(exc, urllib.error.HTTPError):
        return f"the server answered {exc.code} {exc.reason}"
    reason = getattr(exc, "reason", exc)
    if isinstance(reason, TimeoutError) or "timed out" in str(reason):
        return "the server did not answer in time"
    return f"could not connect ({reason})"


def _read_torrent_link(item: Item, timeout: float) -> tuple[Item, str | None]:
    if urlsplit(item.source).scheme.lower() not in ("http", "https"):
        return item, "only http:// and https:// links can be read"
    try:
        with _open(item.source, timeout) as response:
            if "text/html" in (response.headers.get("Content-Type") or "").lower():
                return item, "the link gave a web page, not a .torrent file"
            data = response.read(TORRENT_LINK_LIMIT + 1)
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return item, _why(exc)
    if len(data) > TORRENT_LINK_LIMIT:
        return item, "the file is larger than 16 MiB, too large for a .torrent"
    try:
        info = torrent_info(data)
    except ValueError:
        return item, "what the link gave is not a .torrent file"
    found = replace(
        item,
        data=data,
        info_hash=info.info_hash or item.info_hash,
        name=item.name or info.name,
        size=info.size or item.size,
        files=info.files,
    )
    return found, None


def _ask_size(item: Item, timeout: float) -> tuple[Item, str | None]:
    from .downloads import name_from_headers

    if urlsplit(item.source).scheme.lower() not in ("http", "https"):
        return item, "only http:// and https:// links can be downloaded"
    size = None
    headers = None
    try:
        with _open(item.source, timeout, "HEAD") as response:
            headers = response.headers
            length = headers.get("Content-Length")
            size = int(length) if length and length.isdigit() else None
    except urllib.error.HTTPError as exc:
        if exc.code not in (405, 501):
            return item, _why(exc)
        try:  # no HEAD here: ask for the first byte and read the full size from the range
            with _open(item.source, timeout, headers={"Range": "bytes=0-0"}) as response:
                headers = response.headers
                _, _, total = (headers.get("Content-Range") or "").rpartition("/")
                size = int(total) if total.isdigit() else None
        except (urllib.error.URLError, OSError, ValueError) as inner:
            return item, _why(inner)
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return item, _why(exc)
    name = name_from_headers(headers) if headers is not None else None
    if headers is not None and "text/html" in (headers.get("Content-Type") or "").lower():
        if not (name or "").lower().endswith((".html", ".htm")):
            return replace(item, size=size or item.size), "the link gives a web page, not a file"
    return replace(item, size=size or item.size, name=item.name or name), None


def check_existing(session: Session, items: list[Item]) -> tuple[set[str], QBittorrentError | None]:
    """For a preview: which torrents qBittorrent already has, or why it could not say."""
    if not any(i.info_hash for i in items):
        return set(), None
    try:
        return session.existing(items), None
    except QBittorrentError as exc:
        return set(), exc


def now() -> float:
    return time.time()


__all__ = [
    "AuthFailed",
    "ConnectionFailed",
    "FORMAT_NAMES",
    "Found",
    "InputError",
    "Invalid",
    "LABELS",
    "QBittorrentError",
    "STATES",
    "Session",
    "Source",
    "check_existing",
    "find",
    "probe",
    "probe_with_reason",
    "source_from_bytes",
]


def split(items: list[Item]) -> tuple[list[Item], list[Item]]:
    """(torrents for qBittorrent, files qbfeed downloads itself)."""
    return [i for i in items if i.kind != "download"], [i for i in items if i.kind == "download"]
