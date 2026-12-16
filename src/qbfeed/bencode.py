"""Just enough bencode to identify a .torrent file.

The reader is bounded: it checks every length against the buffer and limits
nesting, so a hostile file raises ``ValueError`` instead of exhausting memory
or the stack.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

MAX_DEPTH = 64


@dataclass(frozen=True)
class TorrentInfo:
    info_hash: str | None
    name: str | None
    size: int | None = None
    # (path inside the torrent, size) per file, in qBittorrent's order; padding files left out
    files: tuple[tuple[str, int], ...] = ()


def _decode(data: bytes, i: int, depth: int) -> tuple[object, int]:
    if depth > MAX_DEPTH:
        raise ValueError("bencode nested too deeply")
    if i >= len(data):
        raise ValueError("unexpected end of data")
    lead = data[i : i + 1]
    if lead == b"i":
        end = data.find(b"e", i + 1)
        if end < 0:
            raise ValueError("unterminated integer")
        return int(data[i + 1 : end]), end + 1
    if lead == b"l":
        i += 1
        items = []
        while data[i : i + 1] != b"e":
            value, i = _decode(data, i, depth + 1)
            items.append(value)
        return items, i + 1
    if lead == b"d":
        i += 1
        mapping = {}
        while data[i : i + 1] != b"e":
            key, i = _decode(data, i, depth + 1)
            if not isinstance(key, bytes):
                raise ValueError("dictionary key is not a string")
            mapping[key], i = _decode(data, i, depth + 1)
        return mapping, i + 1
    if lead.isdigit():
        colon = data.find(b":", i)
        if colon < 0 or colon - i > 10:
            raise ValueError("bad string length")
        length = int(data[i:colon])
        start = colon + 1
        if start + length > len(data):
            raise ValueError("string runs past end of data")
        return data[start : start + length], start + length
    raise ValueError(f"unexpected byte {lead!r} at offset {i}")


def torrent_info(data: bytes) -> TorrentInfo:
    """Return the v1 info hash and name of a .torrent file.

    Raises ``ValueError`` when ``data`` is not a torrent. Pure v2 torrents have
    no SHA-1 info hash, so ``info_hash`` is None for them.
    """
    if data[:1] != b"d":
        raise ValueError("not a bencoded dictionary")
    i = 1
    info_span: tuple[int, int] | None = None
    info: object = None
    try:
        while data[i : i + 1] != b"e":
            key, i = _decode(data, i, 1)
            start = i
            value, i = _decode(data, i, 1)
            if key == b"info":
                info_span, info = (start, i), value
    except RecursionError as exc:  # pragma: no cover - guarded by MAX_DEPTH
        raise ValueError("bencode nested too deeply") from exc
    if not isinstance(info, dict) or info_span is None:
        raise ValueError("torrent has no info dictionary")
    raw_name = info.get(b"name.utf-8") or info.get(b"name")
    name = raw_name.decode("utf-8", "replace") if isinstance(raw_name, bytes) else None
    info_hash = None
    if b"pieces" in info:
        info_hash = hashlib.sha1(data[info_span[0] : info_span[1]]).hexdigest()
    return TorrentInfo(
        info_hash=info_hash, name=name, size=_total_size(info), files=_files(info, name)
    )


def _text(value: object) -> str:
    return value.decode("utf-8", "replace") if isinstance(value, bytes) else ""


def _files(info: dict, name: str | None) -> tuple[tuple[str, int], ...]:
    """Each file's path inside the torrent and its size.

    A single-file torrent is its own name. A v1 multi-file torrent lists ``files`` in the
    order qBittorrent numbers them; BEP 47 padding files are skipped, as qBittorrent hides
    them. A pure v2 torrent's file tree is walked in key order.
    """
    if isinstance(info.get(b"length"), int):
        return ((name or "file", info[b"length"]),)
    files = info.get(b"files")
    if isinstance(files, list):
        found = []
        for entry in files:
            if not isinstance(entry, dict) or b"p" in (entry.get(b"attr") or b""):
                continue
            parts = entry.get(b"path.utf-8") or entry.get(b"path")
            length = entry.get(b"length")
            if isinstance(parts, list) and isinstance(length, int):
                found.append(("/".join(_text(p) for p in parts), length))
        return tuple(found)
    found = []

    def walk(node: object, path: list[str]) -> None:
        if not isinstance(node, dict):
            return
        leaf = node.get(b"")
        if isinstance(leaf, dict):
            length = leaf.get(b"length")
            found.append(("/".join(path), length if isinstance(length, int) else 0))
            return
        for key in sorted(node):
            walk(node[key], [*path, _text(key)])

    walk(info.get(b"file tree"), [])
    return tuple(found)


def _total_size(info: dict) -> int | None:
    """Sum of file lengths: single-file, multi-file (v1) or file tree (v2)."""
    if isinstance(info.get(b"length"), int):
        return info[b"length"]
    files = info.get(b"files")
    if isinstance(files, list):
        lengths = [
            f.get(b"length")
            for f in files
            if isinstance(f, dict) and b"p" not in (f.get(b"attr") or b"")  # BEP 47 padding
        ]
        return sum(n for n in lengths if isinstance(n, int)) or None

    def tree(node: object) -> int:
        if not isinstance(node, dict):
            return 0
        if b"" in node and isinstance(node[b""], dict):
            length = node[b""].get(b"length")
            return length if isinstance(length, int) else 0
        return sum(tree(child) for child in node.values())

    return tree(info.get(b"file tree")) or None


def is_torrent(data: bytes) -> bool:
    try:
        torrent_info(data)
    except ValueError:
        return False
    return True
