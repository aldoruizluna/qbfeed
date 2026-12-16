"""Direct downloads: files a link points at, saved by qbfeed itself.

qBittorrent only downloads torrents, so a plain link to an .iso, .zip, .mkv or .pdf is
fetched here, with the standard library:

- into a ``.part`` file first, renamed when complete; a stopped download resumes later
  with an HTTP Range request when the server allows it;
- never over an existing file: a same-named file of the same size means ``exists``, a
  different one gets a ``name (1).ext`` sibling;
- only when the disk has room for what the server says the file weighs;
- refusing a web page served where a file was expected (a login or error page).
"""

from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import re
import shutil
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from email.message import Message
from pathlib import Path

from . import __version__
from .client import AddResult
from .models import Item, format_size

CHUNK = 256 * 1024
RESERVE = 64 * 1024 * 1024  # stop writing when the disk has less than this left
SPACE_CHECK_EVERY = 32  # chunks between free-space checks while writing (8 MiB)
Progress = Callable[[int, int | None], None]  # (bytes so far, total bytes or None)
_UNSAFE = re.compile(r'[\x00-\x1f<>:"/\\|?*]')


class Stopped(Exception):
    """The download was stopped; its .part file is kept so it can resume."""


def default_dir() -> Path:
    return Path.home() / "Downloads"


def safe_name(name: str) -> str:
    """A file name that cannot leave the download folder or upset a file system."""
    name = os.path.basename(name.replace("\\", "/"))
    name = _UNSAFE.sub("_", name).strip().strip(".")
    if not name or name in (".", ".."):
        return "download"
    stem, dot, ext = name.rpartition(".")
    if len(name) > 200:
        name = (stem[: 190 - len(ext)] + dot + ext) if dot else name[:200]
    return name


def name_from_url(url: str) -> str:
    path = urllib.parse.urlsplit(url).path
    return safe_name(urllib.parse.unquote(path.rsplit("/", 1)[-1]))


def with_extension(name: str, content_type: str) -> str:
    """``export`` served as text/csv becomes ``export.csv``; names with an extension stay."""
    if "." in name.strip("."):
        return name
    kind = content_type.split(";")[0].strip()
    if not kind or kind == "application/octet-stream":
        return name
    extension = mimetypes.guess_extension(kind)
    return name + extension if extension else name


def name_from_headers(headers: Message) -> str | None:
    disposition = headers.get("Content-Disposition")
    if not disposition:
        return None
    message = Message()
    message["Content-Disposition"] = disposition
    filename = message.get_filename()
    return safe_name(filename) if filename else None


def free_path(folder: Path, name: str) -> Path:
    """``name`` in ``folder``, or ``name (1).ext``, ``name (2).ext``… if taken."""
    candidate = folder / name
    stem, dot, ext = name.rpartition(".")
    if not dot:
        stem, ext = name, ""
    number = 1
    while candidate.exists():
        candidate = folder / (f"{stem} ({number}).{ext}" if dot else f"{stem} ({number})")
        number += 1
    return candidate


def short_home(path: Path | str) -> str:
    text, home = str(path), str(Path.home())
    return "~" + text[len(home) :] if text.startswith(home + os.sep) else text


def part_path(folder: Path, url: str) -> Path:
    """The partial file for one link: its name plus a code from the whole link, so two links
    that end the same way (two mirrors, two ``export?id=`` addresses) never share one."""
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:8]
    return folder / f"{name_from_url(url)[:180]}.{digest}.part"


def _notes_path(part: Path) -> Path:
    return part.with_name(part.name + ".json")


def _read_notes(path: Path) -> dict:
    try:
        notes = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return notes if isinstance(notes, dict) else {}


def _discard(*paths: Path) -> None:
    for path in paths:
        try:
            path.unlink()
        except FileNotFoundError:
            pass


def _validator(headers: Message) -> str | None:
    """What ``If-Range`` can send back: a strong ETag, else Last-Modified."""
    etag = headers.get("ETag")
    if etag and not etag.startswith("W/"):
        return etag
    return headers.get("Last-Modified")


def _range_total(headers: Message) -> int | None:
    """The full size from ``Content-Range: bytes 100-199/2000``."""
    _, _, size = (headers.get("Content-Range") or "").rpartition("/")
    return int(size) if size.isdigit() else None


def download(
    item: Item,
    folder: Path,
    *,
    progress: Progress | None = None,
    stop: threading.Event | None = None,
    timeout: float = 30.0,
    _again: bool = False,
) -> AddResult:
    """Save the file ``item`` links to into ``folder``. Never raises for network trouble.

    A partial download resumes only while the server's file is unchanged: the validator it
    gave (ETag or Last-Modified) goes back in ``If-Range``, and the full size is compared.
    Anything that no longer matches is thrown away and downloaded again, once.
    """
    url = item.source
    host = urllib.parse.urlsplit(url).hostname or url
    if urllib.parse.urlsplit(url).scheme.lower() not in ("http", "https"):
        return AddResult("failed", "only http:// and https:// links can be downloaded")
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return AddResult("failed", f"cannot use the folder {short_home(folder)}: {exc.strerror}")
    part = part_path(folder, url)
    notes_file = _notes_path(part)
    have = part.stat().st_size if part.exists() else 0
    notes = _read_notes(notes_file) if have else {}

    def start_over() -> AddResult:
        _discard(part, notes_file)
        if _again:
            return AddResult("failed", f"{host}: the file kept changing on the server; try later")
        return download(item, folder, progress=progress, stop=stop, timeout=timeout, _again=True)

    request = urllib.request.Request(url, headers={"User-Agent": f"qbfeed/{__version__}"})
    if have:
        request.add_header("Range", f"bytes={have}-")
        if notes.get("validator"):
            request.add_header("If-Range", notes["validator"])
    try:
        response = urllib.request.urlopen(request, timeout=timeout)  # noqa: S310 - http(s) only
    except urllib.error.HTTPError as exc:
        if exc.code == 416 and have:
            if notes.get("total") == have:  # the partial file is already the whole file
                name = notes.get("name") or name_from_url(url)
                return _finish(item, part, folder, name, have, have)
            return start_over()  # nothing says what the partial file was: begin again
        return AddResult("failed", f"{host}: the server answered {exc.code} {exc.reason}")
    except (urllib.error.URLError, OSError, ValueError) as exc:
        reason = getattr(exc, "reason", exc)
        return AddResult("failed", f"{host}: {reason}")

    with response:
        resumed = response.status == 206 and have > 0
        full_size = _range_total(response.headers)
        if resumed and notes.get("total") and full_size is not None and full_size != notes["total"]:
            response.close()
            return start_over()  # same link, a file of another size: not ours to continue
        if not resumed:
            have = 0
        length = response.headers.get("Content-Length")
        total = (int(length) + have) if length and length.isdigit() else None
        content_type = (response.headers.get("Content-Type") or "").lower()
        name = name_from_headers(response.headers) or name_from_url(response.geturl() or url)
        if content_type.startswith("text/html") and not name.lower().endswith((".html", ".htm")):
            return AddResult("failed", f"{host}: the link gave a web page, not a file")
        name = with_extension(name, content_type)
        final = folder / name
        # Same name and size counts as already there, unless this link's own partial file is
        # being finished: then the file of that name came from somewhere else.
        if not resumed and total is not None and final.exists() and final.stat().st_size == total:
            return AddResult("exists", _saved_detail(item, final, "already saved as"))
        if total is not None:
            free = shutil.disk_usage(folder).free
            if total - have > free:
                return AddResult(
                    "failed",
                    f"needs {format_size(total - have)}, only {format_size(free)} free "
                    f"in {short_home(folder)}",
                )
        if not resumed:
            notes = {"url": url, "validator": _validator(response.headers), "total": total}
            notes["name"] = name
            try:
                notes_file.write_text(json.dumps(notes), encoding="utf-8")
            except OSError:
                pass  # resuming will start over, nothing worse
        received = have
        try:
            with open(part, "ab" if resumed else "wb") as handle:
                chunks = 0
                while True:
                    if stop is not None and stop.is_set():
                        raise Stopped
                    chunk = response.read(CHUNK)
                    if not chunk:
                        break
                    handle.write(chunk)
                    received += len(chunk)
                    chunks += 1
                    if chunks % SPACE_CHECK_EVERY == 0:
                        free = shutil.disk_usage(folder).free
                        if free < RESERVE:
                            return AddResult(
                                "failed",
                                f"the disk is nearly full, only {format_size(free)} left in "
                                f"{short_home(folder)}; free some space, then add it again "
                                "to resume",
                            )
                    if progress:
                        progress(received, total)
                handle.flush()
                os.fsync(handle.fileno())
        except Stopped:
            done = f" at {received * 100 // total}%" if total else ""
            return AddResult("not_sent", f"stopped{done}; adding it again resumes it")
        except OSError as exc:
            return AddResult("failed", f"{host}: {getattr(exc, 'strerror', None) or exc}")
    return _finish(item, part, folder, name, received, total)


def _saved_detail(item: Item, final: Path, verb: str) -> str:
    """Say the file's name only when it differs from the name already shown for the link."""
    if final.name == item.display_name():
        return "already in the download folder" if verb.startswith("already") else ""
    return f"{verb} {final.name}"


def _finish(
    item: Item, part: Path, folder: Path, name: str, received: int, total: int | None
) -> AddResult:
    if total is not None and received != total:
        return AddResult(
            "failed",
            f"the server stopped after {format_size(received)} of {format_size(total)}; "
            "adding it again resumes it",
        )
    final = free_path(folder, name)
    os.replace(part, final)
    _discard(_notes_path(part))
    return AddResult("saved", _saved_detail(item, final, "saved as"))


# -- background downloads for the browser and terminal interfaces ----------------


def _progress_for(job: Job) -> Progress:
    """A progress callback that keeps ``job`` current, speed included."""
    mark = [time.time(), 0]

    def progress(received: int, total: int | None) -> None:
        job.received, job.total = received, total
        now = time.time()
        if now - mark[0] >= 0.5:
            job.speed = (received - mark[1]) / (now - mark[0])
            mark[0], mark[1] = now, received

    return progress


@dataclass
class Job:
    id: str
    item: Item
    folder: Path
    state: str = "queued"  # queued, downloading, saved, exists, failed, not_sent
    received: int = 0
    total: int | None = None
    speed: float = 0.0
    detail: str = ""
    started: float = field(default_factory=time.time)
    finished: float | None = None
    stop: threading.Event = field(default_factory=threading.Event)

    def as_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.item.display_name(),
            "kind": "download",
            "state": self.state,
            "received": self.received,
            "size": self.total or self.item.size,
            "progress": (self.received / self.total) if self.total else None,
            "speed": self.speed,
            "detail": self.detail,
            "started": self.started,
        }


class DownloadManager:
    """Runs downloads on a few worker threads and reports their progress."""

    def __init__(self, workers: int = 2, on_done: Callable[[Job], None] | None = None) -> None:
        self.jobs: dict[str, Job] = {}
        self.on_done = on_done
        self._queue: list[Job] = []
        self._lock = threading.Lock()
        self._wake = threading.Condition(self._lock)
        self._threads = [
            threading.Thread(target=self._work, daemon=True, name=f"qbfeed-download-{n}")
            for n in range(workers)
        ]
        for thread in self._threads:
            thread.start()

    def submit(self, job_id: str, item: Item, folder: Path) -> Job:
        job = Job(job_id, item, folder)
        with self._wake:
            self.jobs[job_id] = job
            self._queue.append(job)
            self._wake.notify()
        return job

    def stop(self, job_id: str) -> None:
        job = self.jobs.get(job_id)
        if job:
            job.stop.set()

    def snapshot(self) -> list[dict]:
        with self._lock:
            return [job.as_dict() for job in self.jobs.values()]

    def _work(self) -> None:
        while True:
            with self._wake:
                while not self._queue:
                    self._wake.wait()
                job = self._queue.pop(0)
            if job.stop.is_set():
                job.state, job.detail = "not_sent", "stopped before it started"
            else:
                job.state = "downloading"
                progress = _progress_for(job)
                result = download(job.item, job.folder, progress=progress, stop=job.stop)
                job.state, job.detail, job.speed = result.status, result.detail, 0.0
            job.finished = time.time()
            if self.on_done:
                try:
                    self.on_done(job)
                except Exception:  # noqa: BLE001 - a callback must not kill the worker
                    pass
