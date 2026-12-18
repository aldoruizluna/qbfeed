"""The History tab: past batches, what each one gave and what became of it."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from rich.style import Style
from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import Button, Static

from .. import history
from ..config import short_path
from ..models import format_size, redact_url
from .marks import (
    KIND_LABELS,
    STAMP_WIDTH,
    category_chip,
    counts_text,
    fit,
    label,
    plural,
    stamp,
    when_text,
)
from .screens import ConfirmScreen
from .widgets import DeskTable

if TYPE_CHECKING:
    from .app import DeskApp

EMPTY = (
    "No batches yet.\n\n"
    "Every time you add torrents, qbfeed keeps what was given and what became of each "
    "torrent here, on this computer only."
)


def result_source(result: dict[str, Any], full: bool = False) -> str:
    """How a result was given; ``full`` spells out a magnet (without its trackers)."""
    kind, source = str(result.get("kind") or ""), str(result.get("source") or "")
    if kind == "magnet":
        return source.split("&tr=", 1)[0] if full and source else "magnet"
    if kind == "file":
        return ".torrent file · " + source
    return f"{KIND_LABELS.get(kind, kind or 'link')} · {redact_url(source)}"


def inputs_label(inputs: list[str]) -> str:
    """pasted text, or pasted text +1 when a batch read several inputs."""
    if not inputs:
        return "no input"
    return inputs[0] + (f" +{len(inputs) - 1}" if len(inputs) > 1 else "")


class HistoryPane(Horizontal):
    BINDINGS = [
        Binding("l", "load", "Load into Add"),
        Binding("d,delete", "delete", "Delete"),
        Binding("x", "clear", "Clear all…"),
    ]

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.batches: list[dict[str, Any]] = []
        self._name_width = 30

    @property
    def desk(self) -> DeskApp:
        return self.app  # type: ignore[return-value]

    def compose(self) -> ComposeResult:
        with Vertical(id="batches-card", classes="card"):
            yield Static(id="batches-head")
            yield DeskTable(id="batches")
            yield Static(EMPTY, id="batches-empty")
        with Vertical(id="batch-card", classes="card"):
            yield Static(id="batch-head")
            yield DeskTable(id="batch-results")
            yield Static(id="batch-detail")
            with Horizontal(id="batch-actions"):
                yield Button("Load into Add", id="h-load", classes="outline", flat=True)
                yield Button("Delete", id="h-delete", classes="quiet", flat=True)
                yield Static(classes="grow")
                yield Button("Clear history…", id="h-clear", classes="quiet", flat=True)

    def on_mount(self) -> None:
        self.reload()

    def shown(self) -> None:
        self.reload()
        self.query_one("#batches", DeskTable).focus()

    def hidden(self) -> None:
        pass

    def on_resize(self) -> None:
        self.call_after_refresh(self._fit_columns)

    def _fit_columns(self) -> None:
        table = self.query_one("#batch-results", DeskTable)
        fixed = STAMP_WIDTH + 15 + 9 + 2 * table.cell_padding * 4
        width = max(16, table.size.width - fixed - 1)
        if width != self._name_width:
            self._name_width = width
            self.show_batch()

    # -- data ---------------------------------------------------------------------

    def reload(self) -> None:
        try:
            self.batches = history.load()
        except OSError as exc:
            self.batches = []
            self.app.notify(f"Could not read the history: {exc.strerror or exc}", severity="error")
        table = self.query_one("#batches", DeskTable)
        cursor = table.cursor_key
        table.clear(columns=True)
        table.add_column("When", key="when", width=18)
        table.add_column("Results", key="counts", width=20)
        p = self.desk.palette
        for batch in self.batches:
            when = when_text(batch.get("finished") or batch.get("started"))
            inputs = inputs_label(batch.get("inputs") or [])
            surface = batch.get("surface") or "?"
            table.add_row(
                Text.assemble(
                    (when, Style(bold=True)), "\n", (f"{surface} · {inputs}", p["muted"])
                ),
                Text(counts_text(batch.get("results") or []), p["stamp"]),
                key=str(batch.get("id")),
                height=2,
            )
        has = bool(self.batches)
        table.display = has
        self.query_one("#batches-empty").display = not has
        self.query_one("#batch-card").display = has
        head = Text(no_wrap=True, overflow="ellipsis")
        head.append("History", Style(bold=True))
        head.append(f" · {plural(len(self.batches), 'batch')}".replace("batchs", "batches"))
        head.append("\n" + fit(f"kept in {short_path(history.history_path())}", 42), p["muted"])
        self.query_one("#batches-head", Static).update(head)
        table.move_to_key(cursor)
        self.show_batch()

    def current(self) -> dict[str, Any] | None:
        key = self.query_one("#batches", DeskTable).cursor_key
        return next((b for b in self.batches if str(b.get("id")) == key), None)

    def on_data_table_row_highlighted(self, event: DeskTable.RowHighlighted) -> None:
        if event.data_table.id == "batches":
            self.show_batch()
        elif event.data_table.id == "batch-results":
            self.show_result()

    def show_batch(self) -> None:
        if not self.is_mounted:
            return
        batch = self.current()
        table = self.query_one("#batch-results", DeskTable)
        table.clear(columns=True)
        head = self.query_one("#batch-head", Static)
        if batch is None:
            head.update("")
            self.show_result()
            return
        p = self.desk.palette
        table.add_column("Status", key="status", width=STAMP_WIDTH)
        table.add_column("Torrent", key="torrent", width=self._name_width)
        table.add_column("Category · tags", key="filed", width=15)
        table.add_column(Text("Size", justify="right"), key="size", width=9)
        finished = batch.get("finished") or batch.get("started")
        for index, result in enumerate(batch.get("results") or []):
            status = str(result.get("status") or "unknown")
            problem = status in ("failed", "invalid", "not_sent") and result.get("detail")
            second = str(result.get("detail")) if problem else result_source(result)
            name = str(result.get("display_name") or result.get("name") or "")
            category = str(result.get("category") or "")
            tags = ", ".join(result.get("tags") or [])
            size = result.get("size")
            table.add_row(
                stamp(status, p, finished),
                Text.assemble(
                    (fit(name, self._name_width), Style(bold=True)),
                    "\n",
                    (fit(second, self._name_width), p["fail"] if problem else p["muted"]),
                ),
                (
                    Text("file", p["muted"])
                    if result.get("kind") == "download"
                    else Text.assemble(
                        category_chip(category, p, 14), "\n", (fit(tags, 14), p["muted"])
                    )
                ),
                Text(format_size(size) if isinstance(size, int) else "—", justify="right"),
                key=f"{batch.get('id')}-{index}",
                height=2,
            )
        text = Text(no_wrap=True, overflow="ellipsis")
        inputs = inputs_label(batch.get("inputs") or [])
        text.append(when_text(finished), Style(bold=True))
        text.append(f" · from {batch.get('surface')}: {inputs}")
        text.append("\n" + counts_text(batch.get("results") or []), p["stamp"])
        kept = "its text is kept" if batch.get("text") else "only its links are kept"
        text.append(f" · {kept}", p["muted"])
        head.update(text)
        table.move_cursor(row=0, animate=False)
        self.show_result()

    def show_result(self) -> None:
        """The focused result in full: its source (passkeys hidden) and its reason."""
        detail = self.query_one("#batch-detail", Static)
        batch = self.current()
        key = self.query_one("#batch-results", DeskTable).cursor_key or ""
        results = (batch or {}).get("results") or []
        index = key.rpartition("-")[2]
        result = results[int(index)] if index.isdigit() and int(index) < len(results) else None
        if result is None:
            detail.update("")
            return
        p = self.desk.palette
        status = str(result.get("status") or "unknown")
        text = Text(no_wrap=True, overflow="ellipsis")
        tone = {"failed": "fail", "invalid": "fail", "not_sent": "muted", "exists": "keep"}
        text.append(label(status).upper(), Style(color=p[tone.get(status, "stamp")], bold=True))
        if result.get("detail"):
            text.append(f": {result.get('detail')}", p[tone.get(status, "muted")])
        text.append("\n" if not self.screen.has_class("-short") else "  ")
        text.append(result_source(result, full=True), p["muted"])
        detail.update(text)

    # -- actions -----------------------------------------------------------------

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        action = {"h-load": self.action_load, "h-delete": self.action_delete}.get(
            event.button.id or "", self.action_clear
        )
        action()

    def action_load(self) -> None:
        batch = self.current()
        if batch is None:
            return
        text = batch.get("text")
        results = batch.get("results") or []
        if not text:
            links = [
                str(r.get("source")) for r in results if r.get("kind") != "file" and r.get("source")
            ]
            files = sum(1 for r in results if r.get("kind") == "file")
            if files:
                self.app.notify(
                    f"{plural(files, '.torrent file')} can't be loaded again: "
                    "the history keeps their names, not the files.",
                    severity="warning",
                )
            if not links:
                return
            text = "\n".join(links)
        self.desk.action_show_tab("add")
        self.desk.add_pane.load_text(str(text))

    def action_delete(self) -> None:
        batch = self.current()
        if batch is None:
            return
        when = when_text(batch.get("finished") or batch.get("started"))
        try:
            history.delete(str(batch.get("id")))
        except OSError as exc:
            self.app.notify(f"Could not delete it: {exc.strerror or exc}", severity="error")
            return
        self.app.notify(f"Deleted the batch from {when}.")
        self.reload()
        self.desk.add_pane.show_slip()

    def action_clear(self) -> None:
        if not self.batches:
            return
        body = (
            f"This deletes all {plural(len(self.batches), 'batch')} ".replace("batchs", "batches")
            + f"from {short_path(history.history_path())}, including the text each one was "
            "given. It can't be undone. Nothing changes in qBittorrent."
        )
        self.app.push_screen(
            ConfirmScreen("Clear the whole history?", body, "Clear history"), self._cleared
        )

    def _cleared(self, confirmed: bool | None) -> None:
        if not confirmed:
            return
        try:
            history.clear()
        except OSError as exc:
            self.app.notify(f"Could not clear it: {exc.strerror or exc}", severity="error")
            return
        self.app.notify("The history is empty.")
        self.reload()
        self.desk.add_pane.show_slip()

    def rerender(self) -> None:
        self.reload()
