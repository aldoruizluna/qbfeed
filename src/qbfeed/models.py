"""Data types shared by the extractor, the client and the CLI."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field, replace
from typing import Any
from urllib.parse import unquote, urlsplit, urlunsplit


@dataclass(frozen=True)
class Meta:
    """Options for qBittorrent carried by the input or set on the command line."""

    category: str | None = None
    tags: tuple[str, ...] = ()
    save_path: str | None = None
    paused: bool | None = None

    def merged(self, child: Meta) -> Meta:
        """Return these options overridden by ``child``; tags are merged."""
        return Meta(
            category=child.category if child.category is not None else self.category,
            tags=_merge_tags(self.tags, child.tags),
            save_path=child.save_path if child.save_path is not None else self.save_path,
            paused=child.paused if child.paused is not None else self.paused,
        )


def parse_bool(value: Any) -> bool | None:
    """Read true/false, yes/no, on/off, 1/0; None when the value is none of them."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "yes", "y", "1", "on"}:
            return True
        if lowered in {"false", "no", "n", "0", "off"}:
            return False
    return None


def _merge_tags(a: tuple[str, ...], b: tuple[str, ...]) -> tuple[str, ...]:
    seen: dict[str, None] = {}
    for tag in (*a, *b):
        if tag:
            seen.setdefault(tag, None)
    return tuple(seen)


@dataclass
class Item:
    """One torrent to add.

    ``kind`` is ``magnet``, ``url`` or ``file``. A bare info hash becomes a
    ``magnet``. ``data`` holds the bytes of a ``file`` item.
    """

    kind: str
    source: str
    name: str | None = None
    info_hash: str | None = None
    meta: Meta = field(default_factory=Meta)
    rename: str | None = None
    origin: str = ""
    data: bytes | None = field(default=None, repr=False)
    size: int | None = None  # bytes, when the input or the .torrent says
    # (path inside the torrent, size) per file, once the torrent itself has been read
    files: tuple[tuple[str, int], ...] = field(default=(), repr=False)

    def dedupe_key(self) -> str:
        if self.info_hash:
            return "hash:" + self.info_hash
        if self.kind in ("url", "download"):
            parts = urlsplit(self.source)
            return "url:" + urlunsplit(
                (parts.scheme.lower(), parts.netloc.lower(), parts.path, parts.query, "")
            )
        return f"{self.kind}:{self.source}"

    def display_name(self) -> str:
        """A short label for human output; the full source stays in --json."""
        if self.rename:
            return self.rename
        if self.name:
            return self.name
        if self.kind in ("url", "download"):
            return short_url(self.source)
        if self.kind == "file":
            return os.path.basename(self.source)
        where = f", {self.origin}" if self.origin else ""
        if self.info_hash:
            return f"{self.info_hash[:8]}…{self.info_hash[-4:]} (no name{where})"
        return f"v2 magnet (no name{where})"

    def with_defaults(self, defaults: Meta) -> Item:
        return replace(self, meta=defaults.merged(self.meta))


def short_url(url: str) -> str:
    """The file name of a .torrent URL, else the URL without its query string."""
    parts = urlsplit(url)
    base = unquote(parts.path.rsplit("/", 1)[-1])
    if "." in base.strip("."):
        return base
    return redact_url(url).split("://", 1)[-1]


def redact_url(url: str) -> str:
    """Drop the query string and credentials, which may hold tracker passkeys."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    if parts.port:
        host = f"{host}:{parts.port}"
    suffix = "?…" if parts.query else ""
    return urlunsplit((parts.scheme, host, parts.path, "", "")) + suffix


_SIZE_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(b|kb|mb|gb|tb|kib|mib|gib|tib)?")
_UNITS = {
    "b": 1,
    "kb": 1000,
    "mb": 1000**2,
    "gb": 1000**3,
    "tb": 1000**4,
    "kib": 1024,
    "mib": 1024**2,
    "gib": 1024**3,
    "tib": 1024**4,
}


def parse_size(value: Any) -> int | None:
    """Bytes from a number or text such as "4.3 GB" or "885 MiB"; None if unreadable."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value) if value > 0 else None
    if not isinstance(value, str):
        return None
    match = _SIZE_RE.fullmatch(value.strip().lower().replace(",", ""))
    if not match:
        return None
    amount, unit = float(match.group(1)), match.group(2) or "b"
    return int(amount * _UNITS[unit]) if amount > 0 else None


def format_size(size: int | None) -> str:
    """Binary units, as qBittorrent shows them: 885 MiB, 4.3 GiB."""
    if size is None:
        return "unknown"
    value = float(size)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if value < 1024 or unit == "TiB":
            return (
                f"{value:.0f} {unit}"
                if unit in ("B", "KiB") or value >= 100
                else f"{value:.1f} {unit}"
            )
        value /= 1024
    return f"{size} B"
