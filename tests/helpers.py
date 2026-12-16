import hashlib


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


HASH_A = "3b1a1469c180f447b77021074dbbccaef62611e7"
HASH_B = "8f18036b7a205c9347cb84a253975e12f7adddf2"
HASH_C = "c9e15763f722f23e98a29decdfae341b98d53056"


def magnet(info_hash: str, name: str | None = None) -> str:
    uri = f"magnet:?xt=urn:btih:{info_hash}"
    return uri + (f"&dn={name}" if name else "")
