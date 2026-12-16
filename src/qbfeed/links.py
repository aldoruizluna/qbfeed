"""Recognising magnets, torrent URLs and info hashes in strings."""

from __future__ import annotations

import base64
import binascii
import html
import re
from urllib.parse import parse_qs, quote, urlsplit

MAGNET_RE = re.compile(r"magnet:\?[^\s\"'<>`]+", re.IGNORECASE)
HTTP_URL_RE = re.compile(r"https?://[^\s\"'<>`]+", re.IGNORECASE)
HEX40_RE = re.compile(r"[0-9a-fA-F]{40}")
BASE32_RE = re.compile(r"[A-Za-z2-7]{32}")

# A hash written after a label, e.g. "infohash: 0123…" or "btih=0123…".
LABELED_HASH_RE = re.compile(
    r"(?i)\b(?:info[ _-]?hash|btih|hash)\b[^0-9a-z]{0,3}([0-9a-f]{40})(?![0-9a-z])"
)
# A hash alone on a line, optionally quoted and followed by a comma (JSON/CSV lists).
LONE_HASH_RE = re.compile(r"^\s*[\"']?([0-9a-fA-F]{40})[\"']?,?\s*$")

_TRAILING = ".,;:!?*"
_PAIRS = (("(", ")"), ("[", "]"), ("{", "}"))


def trim_match(text: str) -> str:
    """Strip punctuation and unbalanced closing brackets picked up from prose."""
    previous = None
    while text != previous:
        previous = text
        text = text.rstrip(_TRAILING)
        for opening, closing in _PAIRS:
            if text.endswith(closing) and text.count(closing) > text.count(opening):
                text = text[:-1]
    return text


def clean_link(text: str) -> str:
    return trim_match(html.unescape(text.strip()))


def normalize_hash(value: str) -> str | None:
    """Return a lowercase 40-hex v1 info hash, or None."""
    value = value.strip()
    if HEX40_RE.fullmatch(value):
        return value.lower()
    if BASE32_RE.fullmatch(value):
        try:
            return base64.b32decode(value.upper()).hex()
        except (binascii.Error, ValueError):
            return None
    return None


def magnet_size(uri: str) -> int | None:
    """The exact length a magnet announces in its xl parameter, if any."""
    _, _, query = uri.partition("?")
    for value in parse_qs(query).get("xl", []):
        if value.isdigit() and int(value) > 0:
            return int(value)
    return None


def parse_magnet(uri: str) -> tuple[bool, str | None, str | None]:
    """Return (valid, v1 info hash, display name) for a magnet URI."""
    _, _, query = uri.partition("?")
    params = parse_qs(query, keep_blank_values=False)
    info_hash = None
    valid = False
    for xt in params.get("xt", []):
        lowered = xt.lower()
        if lowered.startswith("urn:btih:"):
            info_hash = normalize_hash(xt[9:])
            valid = valid or info_hash is not None
        elif lowered.startswith("urn:btmh:"):
            valid = True
    names = params.get("dn")
    return valid, info_hash, (names[0] if names else None)


def is_magnet(text: str) -> bool:
    return MAGNET_RE.fullmatch(text) is not None


def is_http_url(text: str) -> bool:
    return HTTP_URL_RE.fullmatch(text) is not None


def is_torrent_url(url: str) -> bool:
    try:
        path = urlsplit(url).path
    except ValueError:
        return False
    return path.lower().endswith(".torrent")


def hash_to_magnet(info_hash: str, name: str | None = None) -> str:
    uri = f"magnet:?xt=urn:btih:{info_hash}"
    if name:
        uri += "&dn=" + quote(name, safe="")
    return uri
