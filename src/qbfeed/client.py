"""A small qBittorrent WebUI API v2 client built on the standard library."""

from __future__ import annotations

import http.cookiejar
import json
import secrets
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

from . import __version__
from .models import Item


class QBittorrentError(Exception):
    """Base class for errors talking to qBittorrent."""


class ConnectionFailed(QBittorrentError):
    """qBittorrent could not be reached."""


class AuthFailed(QBittorrentError):
    """qBittorrent refused the credentials, or needs some."""


@dataclass
class AddResult:
    status: str  # "added", "queued" or "failed"
    detail: str = ""


class QBittorrentClient:
    def __init__(
        self,
        url: str = "http://localhost:8080",
        username: str | None = None,
        password: str | None = None,
        timeout: float = 15.0,
    ) -> None:
        self.base_url = url.rstrip("/")
        self.username = username
        self.password = password or ""
        self.timeout = timeout
        self._opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
        )

    # -- transport ----------------------------------------------------------

    def _request(
        self,
        method: str,
        endpoint: str,
        *,
        query: dict[str, str] | None = None,
        body: bytes | None = None,
        content_type: str | None = None,
    ) -> tuple[int, str]:
        url = f"{self.base_url}/api/v2/{endpoint}"
        if query:
            url += "?" + urllib.parse.urlencode(query)
        headers = {
            # qBittorrent's CSRF check compares the Referer's host with the Host header.
            "Referer": self.base_url,
            "User-Agent": f"qbfeed/{__version__}",
        }
        if content_type:
            headers["Content-Type"] = content_type
        request = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with self._opener.open(request, timeout=self.timeout) as response:
                return response.status, response.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            text = exc.read().decode("utf-8", "replace") if exc.fp else ""
            return exc.code, text
        except (urllib.error.URLError, OSError) as exc:
            reason = getattr(exc, "reason", exc)
            raise ConnectionFailed(
                f"cannot reach qBittorrent at {self.base_url} ({reason}). "
                "Is the Web UI enabled (Preferences → Web UI) and is the URL right?"
            ) from exc

    def _get(self, endpoint: str, query: dict[str, str] | None = None) -> str:
        status, text = self._request("GET", endpoint, query=query)
        self._raise_for_auth(status)
        if status != 200:
            raise QBittorrentError(f"{endpoint}: HTTP {status} {text.strip()}".strip())
        return text

    def _raise_for_auth(self, status: int) -> None:
        if status in (401, 403):
            if self.username:
                raise AuthFailed(f"qBittorrent refused the session (HTTP {status})")
            raise AuthFailed(
                "qBittorrent requires a login. Set QBT_USERNAME and QBT_PASSWORD, "
                "or add them to the config file."
            )

    # -- API ----------------------------------------------------------------

    def login(self) -> None:
        """Log in when a username is configured; otherwise rely on auth bypass."""
        if not self.username:
            return
        body = urllib.parse.urlencode(
            {"username": self.username, "password": self.password}
        ).encode()
        status, text = self._request(
            "POST",
            "auth/login",
            body=body,
            content_type="application/x-www-form-urlencoded",
        )
        if status == 403:
            raise AuthFailed("qBittorrent banned this IP after too many failed logins")
        if status == 401 or text.strip() == "Fails.":
            raise AuthFailed("qBittorrent rejected the username or password")
        if status != 200:
            raise QBittorrentError(f"auth/login: HTTP {status} {text.strip()}".strip())

    def app_version(self) -> str:
        return self._get("app/version").strip()

    def webapi_version(self) -> str:
        return self._get("app/webapiVersion").strip()

    def existing_hashes(self, hashes: list[str]) -> set[str]:
        """Return which of ``hashes`` qBittorrent already has."""
        wanted = {h.lower() for h in hashes if h}
        if not wanted:
            return set()
        text = self._get("torrents/info", {"hashes": "|".join(sorted(wanted))})
        try:
            torrents = json.loads(text)
        except json.JSONDecodeError as exc:
            raise QBittorrentError("torrents/info returned invalid JSON") from exc
        present = set()
        for torrent in torrents if isinstance(torrents, list) else []:
            for field in ("hash", "infohash_v1"):
                value = str(torrent.get(field) or "").lower()
                if value in wanted:
                    present.add(value)
        return present

    def add(self, item: Item) -> AddResult:
        fields: list[tuple[str, str]] = []
        files: list[tuple[str, str, bytes]] = []
        if item.kind == "file":
            filename = (item.info_hash or "upload") + ".torrent"
            files.append(("torrents", filename, item.data or b""))
        else:
            fields.append(("urls", item.source))
        meta = item.meta
        if meta.save_path:
            fields += [("savepath", meta.save_path), ("autoTMM", "false")]
        if meta.category:
            fields.append(("category", meta.category))
        if meta.tags:
            fields.append(("tags", ",".join(meta.tags)))
        if meta.paused is not None:
            flag = "true" if meta.paused else "false"
            # WebAPI 2.11 (qBittorrent 5.0) renamed "paused" to "stopped".
            fields += [("stopped", flag), ("paused", flag)]
        if item.rename:
            fields.append(("rename", item.rename))

        body, content_type = encode_multipart(fields, files)
        status, text = self._request("POST", "torrents/add", body=body, content_type=content_type)
        self._raise_for_auth(status)
        return parse_add_response(status, text)


def parse_add_response(status: int, text: str) -> AddResult:
    """Understand both the legacy text reply and the WebAPI 2.14+ JSON reply."""
    body = text.strip()
    if status == 415:
        return AddResult("failed", "not a valid torrent file")
    if status == 409:
        return AddResult("failed", "qBittorrent rejected it (invalid or already present)")
    if status not in (200, 202):
        return AddResult("failed", f"HTTP {status} {body}".strip())
    if body == "Ok.":
        return AddResult("added")
    if body == "Fails.":
        return AddResult("failed", "qBittorrent rejected it (invalid or already present)")
    try:
        data = json.loads(body) if body else {}
    except json.JSONDecodeError:
        return AddResult("added", body[:80])
    if not isinstance(data, dict):
        return AddResult("added")
    if data.get("success_count", 0):
        return AddResult("added")
    if data.get("pending_count", 0) or status == 202:
        return AddResult("queued", "qBittorrent is still fetching it")
    if data.get("failure_count", 0):
        return AddResult("failed", "qBittorrent rejected it (invalid or already present)")
    return AddResult("added")


def encode_multipart(
    fields: list[tuple[str, str]], files: list[tuple[str, str, bytes]]
) -> tuple[bytes, str]:
    boundary = "qbfeed-" + secrets.token_hex(16)
    parts: list[bytes] = []
    for name, value in fields:
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n'.encode()
            + value.encode("utf-8")
            + b"\r\n"
        )
    for name, filename, data in files:
        safe = filename.replace('"', "_")
        parts.append(
            (
                f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; '
                f'filename="{safe}"\r\nContent-Type: application/x-bittorrent\r\n\r\n'
            ).encode()
            + data
            + b"\r\n"
        )
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"
