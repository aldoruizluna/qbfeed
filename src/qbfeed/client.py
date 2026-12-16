"""A small qBittorrent WebUI API v2 client built on the standard library."""

from __future__ import annotations

import http.cookiejar
import json
import secrets
import socket
import ssl
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass

from . import __version__
from .models import Item


class QBittorrentError(Exception):
    """Base class for errors talking to qBittorrent.

    ``short`` is a few words for a status line; ``hint`` is the next step to take.
    """

    def __init__(self, message: str, *, short: str = "", hint: str = "") -> None:
        super().__init__(message)
        self.short = short or message
        self.hint = hint

    def lines(self) -> list[str]:
        return [str(self)] + ([self.hint] if self.hint else [])


class ConnectionFailed(QBittorrentError):
    """qBittorrent could not be reached."""


class AuthFailed(QBittorrentError):
    """qBittorrent refused the credentials, or needs some."""


@dataclass
class AddResult:
    status: str  # "added", "queued" or "failed"
    detail: str = ""


PasswordSource = str | Callable[[], "str | None"] | None


class QBittorrentClient:
    def __init__(
        self,
        url: str = "http://localhost:8080",
        username: str | None = None,
        password: PasswordSource = None,
        timeout: float = 15.0,
        password_hint: str = "set QBT_PASSWORD, or password_command in the config file",
        login_hint: str = "set QBT_USERNAME and QBT_PASSWORD, or username and password_command "
        "in the config file",
        password_from: str = "",
    ) -> None:
        self.base_url = url.rstrip("/")
        self.username = username
        self._password = password
        self.password_hint = password_hint
        self.login_hint = login_hint
        self.password_from = password_from
        self.timeout = timeout
        self._opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
        )
        self._webapi: tuple[int, ...] | None = None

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
        try:
            request = urllib.request.Request(url, data=body, headers=headers, method=method)
            with self._opener.open(request, timeout=self.timeout) as response:
                return response.status, response.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            text = exc.read().decode("utf-8", "replace") if exc.fp else ""
            return exc.code, text
        except (urllib.error.URLError, OSError, ValueError, OverflowError) as exc:
            raise self._describe(exc) from exc

    def _describe(self, exc: BaseException) -> ConnectionFailed:
        """Say in plain words why qBittorrent could not be reached, and what to check."""
        reason = getattr(exc, "reason", exc)
        parts = urllib.parse.urlsplit(self.base_url)
        where = parts.netloc or self.base_url
        check = f"qbfeed --check --url {self.base_url}"
        check_ui = f"Check that its Web UI is on (Preferences > Web UI), then run: {check}"
        if isinstance(reason, ConnectionRefusedError):
            short, hint = f"nothing is listening at {where}", check_ui
        elif isinstance(reason, TimeoutError):
            short, hint = f"no answer from {where} after {self.timeout:g} s", check_ui
        elif isinstance(reason, ssl.SSLCertVerificationError):
            short = f"its HTTPS certificate is not trusted ({reason.verify_message})"
            hint = "Install the certificate on this computer, or use http:// on a trusted network."
        elif isinstance(reason, ssl.SSLError):
            short, hint = f"the HTTPS connection failed ({reason.reason or reason})", ""
        elif isinstance(reason, socket.gaierror):
            short, hint = f"the host name {parts.hostname} was not found", f"Check the URL: {check}"
        elif isinstance(reason, OSError) and reason.strerror:
            short, hint = reason.strerror[:1].lower() + reason.strerror[1:], check_ui
        else:
            short, hint = str(reason), check_ui
        return ConnectionFailed(
            f"cannot reach qBittorrent at {self.base_url}: {short}.", short=short, hint=hint
        )

    def _get(self, endpoint: str, query: dict[str, str] | None = None) -> str:
        status, text = self._request("GET", endpoint, query=query)
        self._raise_for_auth(status)
        if status != 200:
            raise QBittorrentError(f"{endpoint}: HTTP {status} {text.strip()}".strip())
        return text

    def _raise_for_auth(self, status: int) -> None:
        if status in (401, 403):
            if self.username:
                raise AuthFailed(
                    f"qBittorrent refused the request after logging in (HTTP {status}).",
                    short="request refused after login",
                    hint=f'Check what user "{self.username}" may do in the Web UI settings.',
                )
            raise AuthFailed(
                "qBittorrent asks for a login.",
                short="login needed",
                hint=self.login_hint[:1].upper() + self.login_hint[1:] + ".",
            )

    # -- API ----------------------------------------------------------------

    def login(self) -> None:
        """Log in when a username is configured; otherwise rely on auth bypass."""
        if not self.username:
            return
        password = self._password() if callable(self._password) else self._password
        if password is None:
            raise AuthFailed(
                f'no password set for user "{self.username}".',
                short="no password set",
                hint=self.password_hint[:1].upper() + self.password_hint[1:] + ".",
            )
        body = urllib.parse.urlencode({"username": self.username, "password": password}).encode()
        status, text = self._request(
            "POST",
            "auth/login",
            body=body,
            content_type="application/x-www-form-urlencoded",
        )
        if status == 403:
            raise AuthFailed(
                "qBittorrent banned this IP after too many failed logins.",
                short="this IP is banned after failed logins",
                hint="Wait for the ban to end (its Web UI settings set the length), "
                "or restart qBittorrent.",
            )
        if status == 401 or text.strip() == "Fails.":
            source = f" (from {self.password_from})" if self.password_from else ""
            raise AuthFailed(
                f'qBittorrent rejected the password for user "{self.username}"{source}.',
                short="password rejected",
                hint=f"Check it by logging in at {self.base_url} in a browser.",
            )
        if status != 200:
            raise QBittorrentError(f"auth/login: HTTP {status} {text.strip()}".strip())

    def check(self) -> str:
        """Log in and ask for the version: proves qBittorrent answers before any add."""
        self.login()
        return self.app_version()

    def app_version(self) -> str:
        return self._get("app/version").strip()

    def webapi_version(self) -> str:
        return self._get("app/webapiVersion").strip()

    def _get_json(self, endpoint: str, query: dict[str, str] | None = None) -> object:
        text = self._get(endpoint, query)
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise QBittorrentError(f"{endpoint} returned something that is not JSON") from exc

    def categories(self) -> dict[str, str]:
        """Category name → its save path ("" when it has none)."""
        data = self._get_json("torrents/categories")
        if not isinstance(data, dict):
            return {}
        return {
            str(name): str((info or {}).get("savePath") or "") if isinstance(info, dict) else ""
            for name, info in data.items()
        }

    def tags(self) -> list[str]:
        data = self._get_json("torrents/tags")
        return sorted(str(t) for t in data) if isinstance(data, list) else []

    def default_save_path(self) -> str:
        return self._get("app/defaultSavePath").strip()

    def free_space(self) -> int | None:
        """Free bytes on qBittorrent's default save path, from its sync state."""
        data = self._get_json("sync/maindata", {"rid": "0"})
        state = data.get("server_state") if isinstance(data, dict) else None
        value = state.get("free_space_on_disk") if isinstance(state, dict) else None
        return int(value) if isinstance(value, (int, float)) else None

    def torrents(
        self,
        hashes: list[str] | None = None,
        *,
        sort: str = "",
        reverse: bool = False,
        limit: int = 0,
    ) -> list[dict]:
        query: dict[str, str] = {}
        if hashes:
            query["hashes"] = "|".join(sorted({h.lower() for h in hashes}))
        if sort:
            query["sort"] = sort
            query["reverse"] = "true" if reverse else "false"
        if limit:
            query["limit"] = str(limit)
        data = self._get_json("torrents/info", query or None)
        return [t for t in data if isinstance(t, dict)] if isinstance(data, list) else []

    def existing_hashes(self, hashes: list[str]) -> set[str]:
        """Return which of ``hashes`` qBittorrent already has."""
        wanted = {h.lower() for h in hashes if h}
        if not wanted:
            return set()
        present = set()
        for torrent in self.torrents(sorted(wanted)):
            for field in ("hash", "infohash_v1"):
                value = str(torrent.get(field) or "").lower()
                if value in wanted:
                    present.add(value)
        return present

    def add(
        self, item: Item, *, stopped: bool | None = None, stop_condition: str | None = None
    ) -> AddResult:
        """Send one torrent. ``stopped`` overrides the item's own paused option;
        ``stop_condition`` is qBittorrent 5's ``MetadataReceived`` or ``FilesChecked``."""
        fields: list[tuple[str, str]] = []
        files: list[tuple[str, str, bytes]] = []
        if item.data is not None:  # a .torrent file, or a .torrent link read in memory
            filename = (item.info_hash or "upload") + ".torrent"
            files.append(("torrents", filename, item.data))
        else:
            fields.append(("urls", item.source))
        meta = item.meta
        if meta.save_path:
            fields += [("savepath", meta.save_path), ("autoTMM", "false")]
        if meta.category:
            fields.append(("category", meta.category))
        if meta.tags:
            fields.append(("tags", ",".join(meta.tags)))
        paused = meta.paused if stopped is None else stopped
        if paused is not None:
            flag = "true" if paused else "false"
            # WebAPI 2.11 (qBittorrent 5.0) renamed "paused" to "stopped".
            fields += [("stopped", flag), ("paused", flag)]
        if stop_condition:
            fields.append(("stopCondition", stop_condition))
        if item.rename:
            fields.append(("rename", item.rename))

        body, content_type = encode_multipart(fields, files)
        status, text = self._request("POST", "torrents/add", body=body, content_type=content_type)
        self._raise_for_auth(status)
        return parse_add_response(status, text, item.kind)

    # -- after adding: files, start, stop, remove ---------------------------------

    def webapi(self) -> tuple[int, ...]:
        if self._webapi is None:
            self._webapi = version_tuple(self.webapi_version())
        return self._webapi

    def modern(self) -> bool:
        """qBittorrent 5 (WebAPI 2.11+): start/stop instead of resume/pause, and stopCondition."""
        return self.webapi() >= (2, 11)

    def _post_form(self, endpoint: str, form: dict[str, str]) -> tuple[int, str]:
        body = urllib.parse.urlencode(form).encode()
        status, text = self._request(
            "POST", endpoint, body=body, content_type="application/x-www-form-urlencoded"
        )
        self._raise_for_auth(status)
        return status, text

    def files(self, info_hash: str) -> list[dict]:
        """The torrent's files as qBittorrent numbers them ([] until it has the metadata)."""
        status, text = self._request("GET", "torrents/files", query={"hash": info_hash})
        self._raise_for_auth(status)
        if status != 200:
            return []
        try:
            data = json.loads(text) if text.strip() else []
        except json.JSONDecodeError:
            return []
        return [f for f in data if isinstance(f, dict)] if isinstance(data, list) else []

    def set_file_priority(self, info_hash: str, indexes: list[int], priority: int) -> None:
        """0 = do not download, 1 = normal."""
        if not indexes:
            return
        ids = "|".join(str(i) for i in indexes)
        status, text = self._post_form(
            "torrents/filePrio", {"hash": info_hash, "id": ids, "priority": str(priority)}
        )
        if status == 409:
            raise QBittorrentError("qBittorrent has not got this torrent's file list yet")
        if status != 200:
            raise QBittorrentError(f"qBittorrent refused the file choice (HTTP {status})")

    def _each(self, endpoint: str, hashes: list[str], extra: dict[str, str] | None = None) -> None:
        if not hashes:
            return
        form = {"hashes": "|".join(h.lower() for h in hashes), **(extra or {})}
        status, _ = self._post_form(endpoint, form)
        if status != 200:
            raise QBittorrentError(f"qBittorrent answered HTTP {status} to {endpoint}")

    def create_category(self, name: str, save_path: str = "") -> None:
        """Create a category (qBittorrent answers 409 when it already exists)."""
        status, _ = self._post_form(
            "torrents/createCategory", {"category": name, "savePath": save_path}
        )
        if status not in (200, 409):
            raise QBittorrentError(f'qBittorrent could not create the category "{name}"')

    def set_category(self, hashes: list[str], category: str) -> None:
        """Move torrents to a category ("" takes them out of any)."""
        self._each("torrents/setCategory", hashes, {"category": category})

    def add_tags(self, hashes: list[str], tags: list[str]) -> None:
        if tags:
            self._each("torrents/addTags", hashes, {"tags": ",".join(tags)})

    def remove_tags(self, hashes: list[str], tags: list[str]) -> None:
        if tags:
            self._each("torrents/removeTags", hashes, {"tags": ",".join(tags)})

    def set_location(self, hashes: list[str], location: str) -> None:
        """Save torrents to ``location``; automatic management is turned off so it sticks."""
        self._each("torrents/setAutoManagement", hashes, {"enable": "false"})
        self._each("torrents/setLocation", hashes, {"location": location})

    def rename(self, info_hash: str, name: str) -> None:
        status, _ = self._post_form("torrents/rename", {"hash": info_hash, "name": name})
        if status != 200:
            raise QBittorrentError(f"qBittorrent refused the new name (HTTP {status})")

    def start(self, hashes: list[str]) -> None:
        self._each("torrents/start" if self.modern() else "torrents/resume", hashes)

    def stop(self, hashes: list[str]) -> None:
        self._each("torrents/stop" if self.modern() else "torrents/pause", hashes)

    def remove(self, hashes: list[str]) -> None:
        """Remove torrents from qBittorrent. Their downloaded files always stay on disk."""
        self._each("torrents/delete", hashes, {"deleteFiles": "false"})


def version_tuple(text: str) -> tuple[int, ...]:
    """'2.15.1' -> (2, 15, 1); anything unreadable counts as (0,)."""
    parts = []
    for piece in text.strip().lstrip("v").split("."):
        digits = "".join(ch for ch in piece if ch.isdigit())
        if not digits:
            break
        parts.append(int(digits))
    return tuple(parts) or (0,)


REFUSED = {
    "url": "the link did not give qBittorrent a valid torrent, or it already has that torrent",
    "file": "qBittorrent refused the file: not a valid torrent, or it already has it",
    "magnet": "qBittorrent refused it: not a valid magnet, or it already has that torrent",
}


def parse_add_response(status: int, text: str, kind: str = "magnet") -> AddResult:
    """Understand both the legacy text reply and the WebAPI 2.14+ JSON reply."""
    body = text.strip()
    refused = REFUSED.get(kind, REFUSED["magnet"])
    if status == 415:
        return AddResult("failed", "not a valid torrent file")
    if status == 409:
        return AddResult("failed", refused)
    if status not in (200, 202):
        return AddResult("failed", f"qBittorrent answered HTTP {status} {body[:80]}".strip())
    if body == "Ok.":
        return AddResult("added")
    if body == "Fails.":
        return AddResult("failed", refused)
    try:
        data = json.loads(body) if body else {}
    except json.JSONDecodeError:
        return AddResult("added")
    if not isinstance(data, dict):
        return AddResult("added")
    if data.get("success_count", 0):
        return AddResult("added")
    if data.get("pending_count", 0) or status == 202:
        return AddResult("queued", "qBittorrent is still downloading the .torrent file")
    if data.get("failure_count", 0):
        return AddResult("failed", refused)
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
