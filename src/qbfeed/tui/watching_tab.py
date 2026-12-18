"""The Watching tab: what this session added or is downloading, until it finishes."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

from rich.style import Style
from rich.text import Text
from textual import work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.widgets import Static

from ..client import QBittorrentError
from ..downloads import Job, short_home
from ..models import format_size
from .marks import (
    category_chip,
    done_of,
    done_stamp,
    eta,
    fit,
    label,
    plural,
    progress_bar,
    ramp_glyph,
    speed,
    stamp_date,
    state_word,
    when_text,
)
from .widgets import DeskTable

if TYPE_CHECKING:
    from .app import DeskApp

POLL_SECONDS = 2.0
BAR_WIDTH = 10
FIXED = {"progress": BAR_WIDTH + 5, "size": 15, "down": 10, "eta": 7, "state": 20, "category": 10}
NARROW_DROPS = ("down", "category")

EMPTY = (
    "Nothing added in this session yet.\n\n"
    "Torrents you add on the Add tab appear here with their progress, speed and state, "
    "read from qBittorrent every 2 seconds while this tab is open. Files qbfeed downloads "
    "itself appear here too."
)


@dataclass
class Watched:
    """One line on the Watching list: a torrent in qBittorrent or a file being saved."""

    key: str
    name: str
    kind: str  # "torrent" or "download"
    fraction: float
    done: int | None
    total: int | None
    rate: float
    seconds_left: float | None
    state: Text
    category: str = ""
    finished: bool = False
    running: bool = False
    detail: str = ""
    added: float | None = None


class WatchingPane(Vertical):
    BINDINGS = [Binding("x", "stop_download", "Stop download")]

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.torrents: list[dict] = []
        self.rows: list[Watched] = []
        self.updated: float | None = None
        self.error: QBittorrentError | None = None
        self._name_width = 30
        self._narrow = False
        self._done_at: dict[str, float] = {}  # when this desk first saw a torrent complete

    @property
    def desk(self) -> DeskApp:
        return self.app  # type: ignore[return-value]

    def compose(self) -> ComposeResult:
        with Vertical(id="watch-card", classes="card"):
            yield Static(id="watch-head")
            yield Static(EMPTY, id="watch-empty")
            yield DeskTable(id="watch-table")
            yield Static(id="watch-detail")

    def on_mount(self) -> None:
        self.timer = self.set_interval(POLL_SECONDS, self.poll, pause=True)
        self.render_rows()

    def shown(self) -> None:
        self.poll()
        self.timer.resume()

    def hidden(self) -> None:
        self.timer.pause()

    def on_resize(self) -> None:
        self.call_after_refresh(self._fit_columns)

    def columns(self) -> list[str]:
        return [c for c in FIXED if not (self._narrow and c in NARROW_DROPS)]

    def _fit_columns(self) -> None:
        table = self.query_one("#watch-table", DeskTable)
        room = self.query_one("#watch-card").content_size.width - 1
        narrow = room < 100
        columns = [c for c in FIXED if not (narrow and c in NARROW_DROPS)]
        fixed = sum(FIXED[c] for c in columns)
        width = max(12, room - fixed - 2 * table.cell_padding * (len(columns) + 1))
        if width != self._name_width or narrow != self._narrow or not table.columns:
            self._name_width, self._narrow = width, narrow
            self.render_rows()

    # -- reading ---------------------------------------------------------------------

    def poll(self) -> None:
        if self.desk.watch_hashes or self.desk.watch_since is not None:
            self._poll(sorted(self.desk.watch_hashes), self.desk.watch_since)
        else:
            self.render_rows()

    @work(thread=True, exclusive=True, group="watch")
    def _poll(self, hashes: list[str], since: float | None) -> None:
        session = self.desk.session
        try:
            found = session.torrents(hashes) if hashes else []
            if since is not None:
                found += session.added_since(since)
        except QBittorrentError as exc:
            self.app.call_from_thread(self._failed, exc)
            return
        merged: dict[str, dict] = {}
        for torrent in found:
            merged[str(torrent.get("hash") or torrent.get("name"))] = torrent
        ordered = sorted(merged.values(), key=lambda t: -float(t.get("added_on") or 0))
        self.app.call_from_thread(self._show, ordered)

    def _show(self, torrents: list[dict]) -> None:
        self.torrents, self.error, self.updated = torrents, None, time.time()
        self.render_rows()

    def _failed(self, exc: QBittorrentError) -> None:
        self.error = exc
        self.render_rows()

    def _jobs(self) -> list[Job]:
        if not self.desk.watch_jobs:
            return []
        jobs = self.desk.downloads.jobs
        return [jobs[j] for j in reversed(self.desk.watch_jobs) if j in jobs]

    def _from_torrent(self, torrent: dict) -> Watched:
        p = self.desk.palette
        key = str(torrent.get("hash") or torrent.get("name") or "")
        fraction = float(torrent.get("progress") or 0)
        total = torrent.get("size") or torrent.get("total_size")
        total = int(total) if isinstance(total, (int, float)) and total > 0 else None
        done = torrent.get("completed")
        if not isinstance(done, (int, float)):
            done = int(fraction * total) if total else None
        finished = fraction >= 1
        if finished:
            when = float(torrent.get("completion_on") or 0)
            when = when if when > 0 else self._done_at.setdefault(key, time.time())
            state = Text(done_stamp(when), Style(color=p["stamp"], bold=True))
        else:
            state = Text(state_word(str(torrent.get("state") or "")))
        rate = float(torrent.get("dlspeed") or 0)
        left = torrent.get("eta")
        seconds = float(left) if isinstance(left, (int, float)) and 0 <= left < 8640000 else None
        ratio = torrent.get("ratio")
        parts = [f"save path {torrent.get('save_path') or 'unknown'}"]
        parts.append(done_of(int(done) if done is not None else None, total))
        if isinstance(ratio, (int, float)):
            parts.append(f"ratio {ratio:.2f}")
        added = float(torrent.get("added_on") or 0) or None
        if added:
            parts.append(f"added {when_text(added)}")
        return Watched(
            key,
            str(torrent.get("name") or key),
            "torrent",
            fraction,
            int(done) if done is not None else None,
            total,
            rate,
            seconds,
            state,
            str(torrent.get("category") or ""),
            finished,
            not finished,
            " · ".join(parts),
            added,
        )

    def _from_job(self, job: Job) -> Watched:
        p = self.desk.palette
        total = job.total or job.item.size
        fraction = (job.received / total) if total else (1.0 if job.state == "saved" else 0.0)
        running = job.state in ("queued", "downloading")
        if job.state == "saved":
            state = Text(f"SAVED · {stamp_date(job.finished or time.time())}", Style(bold=True))
            state.stylize(Style(color=p["budget"]))
        elif job.state in ("failed", "not_sent"):
            tone = p["fail"] if job.state == "failed" else p["muted"]
            state = Text(label(job.state), Style(color=tone, bold=True))
        elif job.state == "queued":
            state = Text("waiting for a slot", p["muted"])
        else:
            state = Text(label(job.state))
        seconds = None
        if job.state == "downloading" and job.speed > 0 and total:
            seconds = max(0.0, (total - job.received) / job.speed)
        folder = short_home(job.folder)
        detail = job.detail or f"saving into {folder}"
        parts = [detail, done_of(job.received or None, total), f"started {when_text(job.started)}"]
        return Watched(
            f"dl:{job.id}",
            job.item.display_name(),
            "download",
            fraction,
            job.received,
            total,
            job.speed if running else 0.0,
            seconds,
            state,
            "",
            job.state not in ("queued", "downloading"),
            running,
            " · ".join(parts),
            job.started,
        )

    # -- drawing -------------------------------------------------------------------------

    def render_rows(self) -> None:
        if not self.is_mounted:
            return
        p = self.desk.palette
        self.rows = [self._from_job(j) for j in self._jobs()]
        self.rows += [self._from_torrent(t) for t in self.torrents]
        table = self.query_one("#watch-table", DeskTable)
        cursor = table.cursor_key
        table.clear(columns=True)
        columns = self.columns()
        table.add_column("Name", key="name", width=self._name_width)
        titles = {
            "progress": "Progress",
            "size": Text("Size", justify="right"),
            "down": Text("Down", justify="right"),
            "eta": Text("ETA", justify="right"),
            "state": "State",
            "category": "Category",
        }
        for column in columns:
            table.add_column(titles[column], key=column, width=FIXED[column])
        for row in self.rows:
            size = Text(justify="right", no_wrap=True)
            size.append(done_of(row.done, row.total))
            size.append(" " + ramp_glyph(row.total), p["ramp"])
            cells = {
                "progress": progress_bar(row.fraction, BAR_WIDTH, p),
                "size": size,
                "down": Text(speed(row.rate) if row.running else "—", justify="right"),
                "eta": Text("done" if row.finished else eta(row.seconds_left), justify="right"),
                "state": row.state,
                "category": (
                    Text("file", p["muted"])
                    if row.kind == "download"
                    else category_chip(row.category, p, FIXED["category"])
                ),
            }
            table.add_row(
                Text(fit(row.name, self._name_width), Style(bold=not row.finished)),
                *(cells[c] for c in columns),
                key=row.key,
            )
        table.move_to_key(cursor)
        self.query_one("#watch-card").set_class(not self.rows, "-empty")
        self._head()
        self.show_detail()
        self.desk.set_watch_count(len(self.rows))

    def _head(self) -> None:
        p = self.desk.palette
        head = Text(no_wrap=True, overflow="ellipsis")
        torrents = sum(1 for r in self.rows if r.kind == "torrent")
        files = len(self.rows) - torrents
        if self.rows:
            what = [plural(torrents, "torrent")] if torrents else []
            what += [plural(files, "file")] if files else []
            head.append("Watching " + " · ".join(what), Style(bold=True))
            unfinished = [r for r in self.rows if not r.finished and r.total]
            left = sum(max(0, (r.total or 0) - (r.done or 0)) for r in unfinished)
            rate = sum(r.rate for r in unfinished)
            if left:
                head.append(f" · {format_size(left)} left")
                if rate > 0:
                    head.append(f" · ~{eta(left / rate)}")
            elif all(r.finished for r in self.rows):
                head.append(" · all finished", p["muted"])
        else:
            head.append("Watching", Style(bold=True))
        head.append("\n")
        if self.error is not None:
            head.append(f"Could not read progress: {self.error.short}", p["fail"])
        elif self.updated:
            clock = time.strftime("%H:%M:%S", time.localtime(self.updated))
            head.append(f"Read from qBittorrent at {clock} · every 2 s on this tab", p["muted"])
        else:
            head.append(
                "qbfeed watches only what it added; qBittorrent manages the rest.", p["muted"]
            )
        self.query_one("#watch-head", Static).update(head)

    def current(self) -> Watched | None:
        key = self.query_one("#watch-table", DeskTable).cursor_key
        return next((r for r in self.rows if r.key == key), None)

    def on_data_table_row_highlighted(self, event: DeskTable.RowHighlighted) -> None:
        if event.data_table.id == "watch-table":
            self.show_detail()
            self.refresh_bindings()

    def show_detail(self) -> None:
        row = self.current()
        detail = Text(no_wrap=True, overflow="ellipsis")
        if row is not None:
            p = self.desk.palette
            detail.append(row.name, Style(bold=True))
            if not self.screen.has_class("-short"):
                detail.append("\n")
            else:
                detail.append("  ")
            detail.append(row.detail, p["muted"])
        self.query_one("#watch-detail", Static).update(detail)

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if action == "stop_download":
            row = self.current()
            return bool(row and row.kind == "download" and row.running)
        return True

    def action_stop_download(self) -> None:
        row = self.current()
        if row and row.kind == "download" and row.running:
            self.desk.downloads.stop(row.key.removeprefix("dl:"))
            self.app.notify(f"Stopping {row.name}; its partial file is kept, to resume later.")

    def rerender(self) -> None:
        self.render_rows()
