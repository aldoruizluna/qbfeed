"""Find torrents in a block of text of any common format."""

from __future__ import annotations

import csv
import io
import json
import os
import re
import tomllib
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

from . import links
from .bencode import torrent_info
from .models import Item, Meta, parse_bool, parse_size

FORMATS = ("auto", "json", "jsonl", "csv", "xml", "toml", "text")

MAX_TORRENT_FILE = 16 * 1024 * 1024


def norm_key(key: object) -> str:
    """Lowercase a key and drop everything but letters and digits."""
    return re.sub(r"[^0-9a-z]", "", str(key).lower())


# Keys whose value is a link to the torrent itself.
MAGNET_KEYS = {"magnet", "magneturi", "magneturl", "magnetlink"}
DOWNLOAD_KEYS = {
    "torrent",
    "torrenturl",
    "torrentlink",
    "torrentfile",
    "download",
    "downloadurl",
    "downloadlink",
    "dl",
    "dlurl",
    "dllink",
    "enclosure",
    "enclosureurl",
    "file",
}
HASH_KEYS = {"hash", "hashes", "infohash", "infohashes", "infohashv1", "btih", "hashv1"}
# Keys that hold a link that might be the torrent, or might be a web page.
GENERIC_URL_KEYS = {"link", "links", "url", "urls", "href", "uri"}
NAME_KEYS = ("name", "title", "dn", "displayname", "filename")
CATEGORY_KEYS = {"category", "qbcategory", "qbitcategory"}
TAG_KEYS = {"tags", "tag", "qbtags"}
SAVE_PATH_KEYS = {
    "savepath",
    "savedir",
    "downloaddir",
    "downloadpath",
    "downloadfolder",
    "destination",
    "dest",
    "folder",
    "directory",
    "dir",
}
PAUSED_KEYS = {"paused", "stopped", "startpaused", "addpaused", "addstopped"}
RENAME_KEYS = {"rename"}
SIZE_KEYS = ("size", "length", "totalsize", "contentlength", "bytes", "filesize", "sizebytes")
# Keys that only appear in records describing a torrent (indexer results).
TORRENT_SHAPE_KEYS = {
    "seeders",
    "seeds",
    "leechers",
    "leechs",
    "peers",
    "indexer",
    "indexerid",
    "tracker",
    "trackerid",
    "grabs",
    "infohash",
    "magneturi",
    "magneturl",
    "downloadvolumefactor",
}
KNOWN_KEYS = (
    MAGNET_KEYS
    | DOWNLOAD_KEYS
    | HASH_KEYS
    | GENERIC_URL_KEYS
    | set(NAME_KEYS)
    | CATEGORY_KEYS
    | TAG_KEYS
    | SAVE_PATH_KEYS
    | PAUSED_KEYS
    | RENAME_KEYS
    | set(SIZE_KEYS)
    | TORRENT_SHAPE_KEYS
)
RECORD_KEYS = MAGNET_KEYS | DOWNLOAD_KEYS | HASH_KEYS | GENERIC_URL_KEYS

# Lower number wins when one record holds several links to the same torrent.
PRIORITY = {
    "magnet": 0,
    "file": 1,
    "torrent_url": 2,
    "download_url": 3,
    "hash": 4,
    "generic_url": 5,
    "direct": 6,
}

FENCE_RE = re.compile(
    r"^(?P<fence>```|~~~)[ \t]*(?P<lang>[\w+.-]*)[^\n]*\n(?P<body>.*?)^(?P=fence)[ \t]*$",
    re.MULTILINE | re.DOTALL,
)
FENCE_LANGS = {
    "json": "json",
    "json5": "json",
    "jsonc": "json",
    "jsonl": "jsonl",
    "ndjson": "jsonl",
    "csv": "csv",
    "tsv": "csv",
    "xml": "xml",
    "rss": "xml",
    "atom": "xml",
    "toml": "toml",
}


@dataclass
class Options:
    any_url: bool = False
    base_dir: str = "."
    read_paths: bool = True  # look for .torrent files named in the text (never for the web)
    downloads: bool = True  # direct links to files become downloads qbfeed saves itself
    any_file: bool = False  # every other web link is a file to download (pages are refused)


@dataclass
class Extraction:
    items: list[Item] = field(default_factory=list)
    format: str = "text"
    warnings: list[str] = field(default_factory=list)
    flavor: str = "text"  # what a person would call the input: Markdown, RSS, TSV…
    skipped_links: int = 0  # web links that did not look like torrents
    bad_magnets: int = 0  # magnet links without a BitTorrent hash
    duplicates: int = 0  # torrents written more than once in this input
    skipped_urls: list[str] = field(default_factory=list)  # the skipped web links themselves


@dataclass
class _Candidate:
    kind: str  # one of PRIORITY's keys
    value: str
    key: str | None = None  # original key, for name-from-key mappings


class _Context:
    def __init__(self, options: Options) -> None:
        self.options = options
        self.warnings: list[str] = []
        self.skipped = 0
        self.skipped_urls: list[str] = []
        self.bad_magnets = 0
        self.flavor = "text"

    def skip(self, *urls: str) -> None:
        """Count web links left out, and keep them so they can be shown."""
        self.skipped += len(urls)
        self.skipped_urls.extend(urls)

    def checkpoint(self) -> tuple[int, int, int, int]:
        return len(self.warnings), self.skipped, self.bad_magnets, len(self.skipped_urls)

    def rollback(self, point: tuple[int, int, int, int]) -> None:
        """Forget what a parse attempt that was not used reported."""
        del self.warnings[point[0] :]
        self.skipped, self.bad_magnets = point[1], point[2]
        del self.skipped_urls[point[3] :]

    # -- classification ---------------------------------------------------

    def classify(self, raw: str, nkey: str | None) -> _Candidate | None:
        """Classify a string that is entirely one link, or return None."""
        text = raw.strip()
        if not text or len(text) > 8192:
            return None
        if not any(c.isspace() for c in text):
            if links.is_magnet(text):
                return _Candidate("magnet", links.clean_link(text))
            if links.is_http_url(text):
                return self._classify_url(links.clean_link(text), nkey)
            if nkey in HASH_KEYS:
                info_hash = links.normalize_hash(text)
                if info_hash:
                    return _Candidate("hash", info_hash)
        if text.lower().endswith(".torrent") and "://" not in text:
            path = self._torrent_path(text)
            if path:
                return _Candidate("file", path)
        return None

    def _classify_url(self, url: str, nkey: str | None) -> _Candidate | None:
        if links.is_torrent_url(url):
            return _Candidate("torrent_url", url)
        if links.is_download_url(url):
            if self.options.downloads:
                return _Candidate("direct", url)
            self.skip(url)
            return None
        if nkey in DOWNLOAD_KEYS or self.options.any_url:
            return _Candidate("download_url", url)
        if self.options.any_file and self.options.downloads:
            return _Candidate("direct", url)
        if nkey in GENERIC_URL_KEYS:
            return _Candidate("generic_url", url)
        self.skip(url)
        return None

    def string_candidates(self, raw: str, nkey: str | None) -> list[tuple[_Candidate, bool]]:
        """Return (candidate, embedded) pairs for a string value."""
        whole = self.classify(raw, nkey)
        if whole:
            return [(whole, False)]
        stripped = raw.strip()
        if links.is_http_url(stripped):
            return []  # one web link, already judged (and counted) by classify
        return [(c, True) for c in self.scan_line(raw)]

    def scan_line(self, line: str) -> list[_Candidate]:
        found: list[_Candidate] = []
        for match in links.MAGNET_RE.finditer(line):
            found.append(_Candidate("magnet", links.clean_link(match.group())))
        # Tracker URLs inside a magnet are not torrents of their own.
        for match in links.HTTP_URL_RE.finditer(links.MAGNET_RE.sub(" ", line)):
            url = links.clean_link(match.group())
            if links.is_torrent_url(url):
                found.append(_Candidate("torrent_url", url))
            elif links.is_download_url(url) and self.options.downloads:
                found.append(_Candidate("direct", url))
            elif self.options.any_url and not links.is_download_url(url):
                found.append(_Candidate("download_url", url))
            elif self.options.any_file and self.options.downloads:
                found.append(_Candidate("direct", url))
            else:
                self.skip(url)
        # A magnet's own "btih:" is not a second, labelled hash.
        for match in links.LABELED_HASH_RE.finditer(links.MAGNET_RE.sub(" ", line)):
            found.append(_Candidate("hash", match.group(1).lower()))
        lone = links.LONE_HASH_RE.match(line)
        if lone:
            found.append(_Candidate("hash", lone.group(1).lower()))
        found.extend(self._paths_in_line(line))
        return found

    def _paths_in_line(self, line: str) -> list[_Candidate]:
        if ".torrent" not in line.lower():
            return []
        stripped = line.strip().strip("\"'`")
        options = [stripped] if stripped.lower().endswith(".torrent") else []
        options += [t.strip("\"'`(),;") for t in line.split()]
        seen: set[str] = set()
        found = []
        for token in options:
            if "://" in token or not token.lower().endswith(".torrent"):
                continue
            path = self._torrent_path(token)
            if path and path not in seen:
                seen.add(path)
                found.append(_Candidate("file", path))
        return found

    def _torrent_path(self, text: str) -> str | None:
        if not self.options.read_paths:
            return None
        path = os.path.expanduser(text)
        if not os.path.isabs(path):
            path = os.path.join(self.options.base_dir, path)
        try:
            if os.path.isfile(path) and os.path.getsize(path) <= MAX_TORRENT_FILE:
                return os.path.abspath(path)
        except OSError:
            return None
        return None

    # -- building items ---------------------------------------------------

    def to_item(
        self,
        cand: _Candidate,
        meta: Meta,
        origin: str,
        name: str | None = None,
        rename: str | None = None,
        size: int | None = None,
    ) -> Item | None:
        if cand.kind == "magnet":
            valid, info_hash, dn = links.parse_magnet(cand.value)
            if not valid:
                self.bad_magnets += 1
                self.warnings.append(f"{origin}: skipped magnet without a BitTorrent hash")
                return None
            item = Item("magnet", cand.value, name or dn, info_hash, meta, rename, origin)
            item.size = size or links.magnet_size(cand.value)
            return item
        if cand.kind == "hash":
            uri = links.hash_to_magnet(cand.value, name)
            item = Item("magnet", uri, name, cand.value, meta, rename, origin)
            item.size = size
            return item
        if cand.kind == "file":
            return self.file_item(cand.value, meta, origin, name, rename)
        kind = "download" if cand.kind == "direct" else "url"
        item = Item(kind, cand.value, name, None, meta, rename, origin)
        item.size = size
        return item

    def file_item(
        self,
        path: str,
        meta: Meta,
        origin: str,
        name: str | None = None,
        rename: str | None = None,
    ) -> Item | None:
        try:
            with open(path, "rb") as handle:
                data = handle.read(MAX_TORRENT_FILE + 1)
        except OSError as exc:
            self.warnings.append(f"{origin}: cannot read {path}: {exc.strerror}")
            return None
        if len(data) > MAX_TORRENT_FILE:
            self.warnings.append(f"{origin}: {path} is larger than 16 MiB, skipped")
            return None
        try:
            info = torrent_info(data)
        except ValueError as exc:
            self.warnings.append(f"{origin}: {path} is not a valid torrent ({exc})")
            return None
        return Item(
            "file", path, name or info.name, info.info_hash, meta, rename, origin, data, info.size
        )

    # -- structured data --------------------------------------------------

    def walk(self, node: Any, meta: Meta, path: str, nkey: str | None, out: list[Item]) -> None:
        if isinstance(node, dict):
            self.walk_record(node, meta, path, out)
        elif isinstance(node, list):
            for index, value in enumerate(node):
                child_path = f"{path}[{index}]"
                if isinstance(value, str):
                    for cand, _ in self.string_candidates(value, nkey):
                        self._append(out, self.to_item(cand, meta, child_path))
                else:
                    self.walk(value, meta, child_path, nkey, out)
        elif isinstance(node, str):
            for cand, _ in self.string_candidates(node, nkey):
                self._append(out, self.to_item(cand, meta, path))

    def walk_record(
        self,
        record: dict,
        inherited: Meta,
        path: str,
        out: list[Item],
        read_meta: bool = True,
    ) -> None:
        nkeys = {norm_key(k): k for k in record}
        meta = inherited.merged(record_meta(record)) if read_meta else inherited
        name = _first_string(record, NAME_KEYS)
        rename = _first_string(record, tuple(RENAME_KEYS)) if read_meta else None
        by_norm = {norm_key(k): v for k, v in record.items()}
        size = next((parse_size(by_norm[k]) for k in SIZE_KEYS if k in by_norm), None)

        scalar: list[_Candidate] = []
        listed: list[tuple[str, _Candidate]] = []
        children: list[tuple[str, str, Any]] = []
        for key, value in record.items():
            nkey = norm_key(key)
            child_path = f"{path}.{key}" if path else str(key)
            if isinstance(value, str):
                for cand, embedded in self.string_candidates(value, nkey):
                    if embedded:
                        listed.append((child_path, cand))
                    else:
                        cand.key = str(key)
                        scalar.append(cand)
            elif isinstance(value, list) and value and all(isinstance(v, str) for v in value):
                for index, entry in enumerate(value):
                    for cand, _ in self.string_candidates(entry, nkey):
                        listed.append((f"{child_path}[{index}]", cand))
            elif isinstance(value, (dict, list)):
                children.append((child_path, nkey, value))

        # A bare "link"/"url" may be a web page; trust it only in indexer-like records.
        if not (TORRENT_SHAPE_KEYS & nkeys.keys() or self.options.any_url):
            kept_scalar = [c for c in scalar if c.kind != "generic_url"]
            kept_listed = [(p, c) for p, c in listed if c.kind != "generic_url"]
            self.skip(
                *[c.value for c in scalar if c.kind == "generic_url"],
                *[c.value for _, c in listed if c.kind == "generic_url"],
            )
            scalar, listed = kept_scalar, kept_listed

        origin = path or "$"
        # Each direct file link is a file of its own; only torrent links collapse into one.
        direct = [c for c in scalar if c.kind == "direct"]
        scalar = [c for c in scalar if c.kind != "direct"]
        for cand in direct:
            alone = len(direct) == 1 and not scalar and not listed
            self._append(
                out,
                self.to_item(
                    cand,
                    meta,
                    f"{origin}.{cand.key}",
                    name if alone else None,
                    rename if alone else None,
                    size if alone else None,
                ),
            )
        if len(scalar) >= 2 and all(norm_key(c.key) not in KNOWN_KEYS for c in scalar):
            # {"Ubuntu": "magnet:…", "Fedora": "magnet:…"}: name → link pairs.
            for cand in scalar:
                self._append(out, self.to_item(cand, meta, f"{origin}.{cand.key}", cand.key))
        elif scalar:
            best = min(scalar, key=lambda c: PRIORITY[c.kind])
            self._append(out, self.to_item(best, meta, origin, name, rename, size))
        elif len(listed) == 1:
            # The record's only torrent, written in a column qbfeed has no name for: the
            # record's name and size are still its own.
            child_path, cand = listed[0]
            self._append(out, self.to_item(cand, meta, child_path, name, rename, size))
            listed = []
        for child_path, cand in listed:
            self._append(out, self.to_item(cand, meta, child_path))

        for child_path, nkey, value in children:
            self.walk(value, meta, child_path, nkey, out)

    @staticmethod
    def _append(out: list[Item], item: Item | None) -> None:
        if item is not None:
            out.append(item)


def _first_string(record: dict, keys: Iterable[str]) -> str | None:
    by_norm = {norm_key(k): v for k, v in record.items()}
    for key in keys:
        value = by_norm.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _parse_tags(value: Any) -> tuple[str, ...]:
    if isinstance(value, str):
        parts = value.split(",")
    elif isinstance(value, list):
        parts = [v for v in value if isinstance(v, str)]
    else:
        return ()
    return tuple(p.strip() for p in parts if p.strip())


def record_meta(record: dict) -> Meta:
    category = tags = save_path = paused = None
    for key, value in record.items():
        nkey = norm_key(key)
        if nkey in CATEGORY_KEYS and isinstance(value, str) and value.strip():
            category = value.strip()
        elif nkey in TAG_KEYS:
            tags = _parse_tags(value)
        elif nkey in SAVE_PATH_KEYS and isinstance(value, str) and value.strip():
            if "://" not in value and not value.lower().startswith("magnet:"):
                save_path = value.strip()
        elif nkey in PAUSED_KEYS:
            paused = parse_bool(value)
    return Meta(category, tags or (), save_path, paused)


# -- format parsers ---------------------------------------------------------
# Each returns None when the text is not in its format, else the items found.

Parser = Callable[[str, _Context], "list[Item] | None"]


def _parse_json(text: str, ctx: _Context) -> list[Item] | None:
    stripped = text.strip()
    if not stripped or stripped[0] not in "[{":
        return None
    try:
        data = json.loads(stripped)
    except (json.JSONDecodeError, RecursionError):
        return None
    out: list[Item] = []
    ctx.walk(data, Meta(), "$", None, out)
    ctx.flavor = "JSON"
    return out


def _parse_jsonl(text: str, ctx: _Context) -> list[Item] | None:
    lines = [(n, line) for n, line in enumerate(text.splitlines(), 1) if line.strip()]
    if not lines:
        return None
    out: list[Item] = []
    for number, line in lines:
        if line.lstrip()[:1] not in "[{":
            return None
        try:
            data = json.loads(line)
        except (json.JSONDecodeError, RecursionError):
            return None
        ctx.walk(data, Meta(), f"line {number}", None, out)
    ctx.flavor = "JSON Lines"
    return out


def _parse_xml(text: str, ctx: _Context) -> list[Item] | None:
    stripped = text.strip()
    if not stripped.startswith("<"):
        return None
    head = stripped[:4096].upper()
    if "<!DOCTYPE" in head or "<!ENTITY" in stripped.upper():
        return None  # never parse DTDs; HTML falls through to text scanning
    try:
        root = ET.fromstring(stripped)
    except ET.ParseError:
        return None
    records = [el for el in root.iter() if _local(el.tag) in {"item", "entry"}]
    if not records:
        return None
    out: list[Item] = []
    for index, element in enumerate(records):
        ctx.walk_record(_xml_record(element), Meta(), f"item {index + 1}", out, read_meta=False)
    ctx.flavor = {"rss": "RSS", "feed": "Atom"}.get(_local(root.tag), "XML")
    return out


def _local(tag: object) -> str:
    return str(tag).rsplit("}", 1)[-1].lower()


def _xml_record(element: ET.Element) -> dict[str, Any]:
    """Flatten an RSS <item> or Atom <entry> into a record (first value wins)."""
    record: dict[str, Any] = {}

    def add(key: str, value: str | None) -> None:
        if value and value.strip() and key not in record:
            record[key] = value.strip()

    for child in element:
        key = _local(child.tag)
        kind = (child.get("type") or "").lower()
        if key in {"enclosure", "link"} and "bittorrent" in kind:
            key = "enclosure"
        elif key == "enclosure" and kind:
            continue  # a podcast's audio, not a torrent
        add(key, child.text)
        for attr in ("url", "href"):
            add(key, child.get(attr))
        for grandchild in child:
            add(_local(grandchild.tag), grandchild.text)
    return record


def _parse_csv(text: str, ctx: _Context) -> list[Item] | None:
    stripped = text.strip()
    lines = stripped.splitlines()
    if len(lines) < 2:
        return None
    try:
        dialect = csv.Sniffer().sniff("\n".join(lines[:20]), delimiters=",\t;|")
    except csv.Error:
        return None
    reader = csv.DictReader(io.StringIO(stripped), dialect=dialect)
    fields = {norm_key(f) for f in (reader.fieldnames or [])}
    if len(fields) < 2 or not fields & RECORD_KEYS:
        return None
    out: list[Item] = []
    try:
        for number, row in enumerate(reader, start=2):
            record = {k: v for k, v in row.items() if k is not None and isinstance(v, str) and v}
            ctx.walk_record(record, Meta(), f"row {number}", out)
    except csv.Error:
        return None
    ctx.flavor = "TSV" if dialect.delimiter == "\t" else "CSV"
    return out


def _parse_toml(text: str, ctx: _Context) -> list[Item] | None:
    try:
        data = tomllib.loads(text)
    except (tomllib.TOMLDecodeError, RecursionError):
        return None
    if not data:
        return None
    out: list[Item] = []
    ctx.walk(data, Meta(), "", None, out)
    ctx.flavor = "TOML"
    return out


def _parse_text(text: str, ctx: _Context, fences: bool = True) -> list[Item]:
    out: list[Item] = []
    position = 0
    line_offset = 0
    segments: list[tuple[str, int, str | None]] = []  # (text, first line number, fence lang)
    if fences:
        for match in FENCE_RE.finditer(text):
            before = text[position : match.start()]
            segments.append((before, line_offset + 1, None))
            line_offset += before.count("\n")
            body_line = line_offset + 2
            segments.append((match.group("body"), body_line, match.group("lang").lower()))
            line_offset += match.group(0).count("\n")
            position = match.end()
    segments.append((text[position:], line_offset + 1, None))

    block = 0
    for segment, first_line, lang in segments:
        if lang is not None:
            block += 1
            items = _parse_block(segment, lang, ctx, f"block {block}")
            if items:
                out.extend(items)
                continue
        for number, line in enumerate(segment.splitlines(), start=first_line):
            for cand in ctx.scan_line(line):
                _Context._append(out, ctx.to_item(cand, Meta(), f"line {number}"))
    # Named last: a fenced block's own parser names its format while it runs.
    if len(segments) > 1:
        ctx.flavor = "Markdown"
    elif text.lstrip().startswith("<"):
        ctx.flavor = "HTML"
    else:
        ctx.flavor = "text"
    return out


def _parse_block(body: str, lang: str, ctx: _Context, label: str) -> list[Item]:
    preferred = FENCE_LANGS.get(lang)
    order = [preferred] if preferred else []
    order += [f for f in STRUCTURED if f != preferred]
    for fmt in order:
        point = ctx.checkpoint()
        items = PARSERS[fmt](body, ctx)
        if items:
            for item in items:
                item.origin = f"{label} {item.origin}".strip()
            return items
        ctx.rollback(point)
    return []


PARSERS: dict[str, Parser] = {
    "json": _parse_json,
    "jsonl": _parse_jsonl,
    "xml": _parse_xml,
    "csv": _parse_csv,
    "toml": _parse_toml,
}
STRUCTURED = ("json", "jsonl", "xml", "csv", "toml")


FORMAT_NAMES = {"json": "JSON", "jsonl": "JSON Lines", "csv": "CSV", "xml": "XML", "toml": "TOML"}


class FormatError(ValueError):
    """Raised when a forced ``--format`` does not match the input."""


def diagnose(fmt: str, text: str) -> str:
    """Say why ``text`` is not ``fmt``, for the error message."""
    stripped = text.strip()
    if not stripped:
        return "it is empty"
    if fmt == "json":
        try:
            json.loads(stripped)
        except json.JSONDecodeError as exc:
            return f"line {exc.lineno}, column {exc.colno}: {exc.msg}"
        except RecursionError:
            return "it is nested too deeply"
        return "it is a single value, not an object or a list"
    if fmt == "jsonl":
        for number, line in enumerate(text.splitlines(), 1):
            if line.strip():
                try:
                    if line.lstrip()[:1] in "[{":
                        json.loads(line)
                        continue
                except (json.JSONDecodeError, RecursionError):
                    pass
                return f"line {number} is not a JSON object"
        return "it has no JSON lines"
    if fmt == "xml":
        if not stripped.startswith("<"):
            return "it does not start with <"
        if "<!DOCTYPE" in stripped[:4096].upper() or "<!ENTITY" in stripped.upper():
            return "it declares a DTD, which qbfeed does not read"
        try:
            ET.fromstring(stripped)
        except ET.ParseError as exc:
            line, column = exc.position
            return f"line {line}, column {column + 1}: {str(exc).split(':')[0]}"
        return "it has no <item> or <entry> elements"
    if fmt == "csv":
        lines = stripped.splitlines()
        if len(lines) < 2:
            return "it needs a header row and at least one data row"
        try:
            dialect = csv.Sniffer().sniff("\n".join(lines[:20]), delimiters=",\t;|")
        except csv.Error:
            return "no column separator found (comma, tab, ; or |)"
        header = next(csv.reader([lines[0]], dialect=dialect), [])
        shown = ", ".join(header[:6]) + (", …" if len(header) > 6 else "")
        return f"its header ({shown}) has no magnet, hash, torrent_url or url column"
    if fmt == "toml":
        try:
            tomllib.loads(text)
        except tomllib.TOMLDecodeError as exc:
            return str(exc)
        return "it has no tables or values"
    return "it could not be read"


def extract(text: str, fmt: str = "auto", options: Options | None = None) -> Extraction:
    """Find every torrent in ``text``. Duplicates are removed, first one wins."""
    if fmt not in FORMATS:
        raise ValueError(f"unknown format {fmt!r}")
    ctx = _Context(options or Options())
    items: list[Item] | None
    used = fmt
    if fmt == "text":
        items = _parse_text(text, ctx)
    elif fmt != "auto":
        items = PARSERS[fmt](text, ctx)
        if items is None:
            raise FormatError(f"is not valid {FORMAT_NAMES[fmt]} ({diagnose(fmt, text)})")
    else:
        items = None
        for name in STRUCTURED:
            point = ctx.checkpoint()
            found = PARSERS[name](text, ctx)
            if found:
                items, used = found, name
                break
            ctx.rollback(point)
        if not items:
            items, used = _parse_text(text, ctx), "text"
    unique = dedupe(items)
    return Extraction(
        unique,
        used,
        ctx.warnings,
        ctx.flavor,
        ctx.skipped,
        ctx.bad_magnets,
        len(items) - len(unique),
        list(dict.fromkeys(ctx.skipped_urls)),
    )


def dedupe(items: Iterable[Item]) -> list[Item]:
    seen: set[str] = set()
    unique = []
    for item in items:
        key = item.dedupe_key()
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return unique


def file_item(path: str, origin: str = "") -> tuple[Item | None, list[str]]:
    """Build an item for a .torrent file given on the command line."""
    ctx = _Context(Options())
    item = ctx.file_item(path, Meta(), origin or path)
    return item, ctx.warnings
