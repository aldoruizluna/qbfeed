"""The engine every surface shares: read inputs, find torrents, talk to qBittorrent.

The CLI, the TUI and the web GUI all go through here, so they find the same torrents,
check them the same way and use the same words for what happened.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from . import config
from .bencode import is_torrent, torrent_info
from .client import AddResult, AuthFailed, ConnectionFailed, QBittorrentClient, QBittorrentError
from .extract import FORMAT_NAMES, FormatError, Options, dedupe, extract
from .models import Item, Meta

MAX_INPUT = 16 * 1024 * 1024

# One word per state, shared by every surface and by --json.
STATES = ("added", "queued", "exists", "failed", "invalid", "not_sent", "would_add")
LABELS = {
    "added": "added",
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


def source_from_bytes(
    label: str, data: bytes, path: str | None = None, base_dir: str | None = None
) -> Source:
    """A file's bytes become a .torrent source when they are one, else text."""
    if len(data) > MAX_INPUT:
        raise InputError(f"{label} is larger than 16 MiB")
    if label.lower().endswith(".torrent") or is_torrent(data):
        return Source(label, data=data, path=path or label)
    return Source(label, text=data.decode("utf-8-sig", errors="replace"), base_dir=base_dir)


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
    sources: list[Source], fmt: str = "auto", any_url: bool = False, defaults: Meta | None = None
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
            any_url=any_url, base_dir=source.base_dir or "", read_paths=bool(source.base_dir)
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
        found.bad_magnets += result.bad_magnets
        found.duplicates += result.duplicates
        if not result.items:
            found.empty_inputs.append(source.label)
            continue
        if result.format not in found.formats:
            found.formats.append(result.format)
        if flavor_name(result.flavor) not in found.flavors:
            found.flavors.append(flavor_name(result.flavor))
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

    def add(self, item: Item) -> AddResult:
        """Add one torrent. A refusal of a torrent qBittorrent already has reads as exists."""
        self.login()
        result = self.client.add(item)
        if result.status == "failed" and item.info_hash:
            try:
                if self.client.existing_hashes([item.info_hash]):
                    return AddResult("exists", "qBittorrent already had it")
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
    "source_from_bytes",
]
