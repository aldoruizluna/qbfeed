"""Data types shared by the extractor, the client and the CLI."""

from __future__ import annotations

import os
from dataclasses import dataclass, field, replace
from urllib.parse import urlsplit, urlunsplit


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

    def dedupe_key(self) -> str:
        if self.info_hash:
            return "hash:" + self.info_hash
        if self.kind == "url":
            parts = urlsplit(self.source)
            return "url:" + urlunsplit(
                (parts.scheme.lower(), parts.netloc.lower(), parts.path, parts.query, "")
            )
        return f"{self.kind}:{self.source}"

    def display_name(self) -> str:
        if self.rename:
            return self.rename
        if self.name:
            return self.name
        if self.kind == "url":
            return redact_url(self.source)
        if self.kind == "file":
            return os.path.basename(self.source)
        if self.info_hash:
            return self.info_hash
        return self.source[:60]

    def with_defaults(self, defaults: Meta) -> Item:
        return replace(self, meta=defaults.merged(self.meta))


def redact_url(url: str) -> str:
    """Drop the query string and credentials, which may hold tracker passkeys."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    if parts.port:
        host = f"{host}:{parts.port}"
    suffix = "?…" if parts.query else ""
    return urlunsplit((parts.scheme, host, parts.path, "", "")) + suffix
