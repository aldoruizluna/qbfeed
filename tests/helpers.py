import hashlib
import os
import sys
import unittest


def assert_owner_only(case: unittest.TestCase, path) -> None:
    """The file can be read by its owner only (mode 600).

    Windows has no POSIX modes: `os.chmod` there sets only the read-only bit, so
    every file reports 0o666. qbfeed relies on the per-user profile folders for
    the same protection on Windows and does not warn there (config._readable_by_others).
    """
    if sys.platform.startswith("win"):
        return
    case.assertEqual(oct(os.stat(path).st_mode & 0o777), "0o600")


def bencode(value) -> bytes:
    if isinstance(value, int):
        return b"i%de" % value
    if isinstance(value, str):
        value = value.encode()
    if isinstance(value, bytes):
        return b"%d:%s" % (len(value), value)
    if isinstance(value, list):
        return b"l" + b"".join(bencode(v) for v in value) + b"e"
    if isinstance(value, dict):
        items = sorted((k.encode() if isinstance(k, str) else k, v) for k, v in value.items())
        return b"d" + b"".join(bencode(k) + bencode(v) for k, v in items) + b"e"
    raise TypeError(type(value))


def make_torrent(name: str = "example.iso", v1: bool = True) -> tuple[bytes, str | None]:
    """Return (torrent bytes, expected v1 info hash)."""
    info: dict = {"name": name, "piece length": 16384}
    if v1:
        info["length"] = 1024
        info["pieces"] = b"\x01" * 20
    else:
        info["meta version"] = 2
        info["file tree"] = {name: {"": {"length": 1024}}}
    data = bencode({"announce": "udp://tracker.example.org:1337", "info": info})
    return data, hashlib.sha1(bencode(info)).hexdigest() if v1 else None


# Windows retries a refused connection to a local port for about 2 s before it
# reports the refusal; with a 2 s timeout the timeout won. Elsewhere the refusal is immediate.
REFUSED_TIMEOUT = "10"

HASH_A = "3b1a1469c180f447b77021074dbbccaef62611e7"
HASH_B = "8f18036b7a205c9347cb84a253975e12f7adddf2"
HASH_C = "c9e15763f722f23e98a29decdfae341b98d53056"


def magnet(info_hash: str, name: str | None = None) -> str:
    uri = f"magnet:?xt=urn:btih:{info_hash}"
    return uri + (f"&dn={name}" if name else "")
