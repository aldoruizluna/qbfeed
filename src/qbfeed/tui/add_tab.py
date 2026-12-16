"""The Add tab: paste, find, review, add, and see each torrent stamped."""

from __future__ import annotations

import os
import threading
import time
from dataclasses import replace
from functools import partial
from typing import TYPE_CHECKING

from rich.style import Style
from rich.text import Text
from textual import work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import Button, Input, Label, Select, Static, TextArea

from .. import history
from ..client import AddResult, AuthFailed, ConnectionFailed, QBittorrentError
from ..engine import Found, InputError, Source, check_existing, find, source_from_bytes
from ..models import Item, Meta
from .marks import (
    DONE,
    INCLUDE_WIDTH,
    SENDABLE,
    SIZE_WIDTH,
    STAMP_WIDTH,
    TORRENT_KINDS,
    budget,
    counts_text,
    filed_cell,
    include_cell,
    job_line,
    label,
    plural,
    shown_source,
    size_cell,
    source_line,
    stamp,
    stamp_line,
    torrent_cell,
    when_text,
)
from .screens import Edit, EditScreen, tags_from
from .state import Row
from .widgets import DeskCheck, FoundTable, PasteArea, TagSuggester

if TYPE_CHECKING:
    from .app import DeskApp


def neither(count: int, ignored: bool = False) -> str:
    """The engine's words for web links that are neither torrents nor files."""
    if ignored:
        return f"{count} web link{' that is' if count == 1 else 's that are'} " + (
            "neither a torrent nor a file" if count == 1 else "neither torrents nor files"
        )
    if count == 1:
        return "1 web link was neither a torrent nor a file"
    return f"{count} web links were neither torrents nor files"


FILED_WIDTH = 15
COLUMNS = ("include", "torrent", "size", "filed", "status")
STAMP_STEP = 0.09  # the stamp lands in two frames, 90 ms apart, with no easing

EMPTY = (
    "Nothing on the desk yet.\n\n"
    "Paste text on the left and press Find torrents (ctrl+enter). qbfeed lists every "
    "torrent it finds and says which ones qBittorrent already has.\n\n"
    "Nothing is sent until you press Add."
)
NOTHING = (
    "Nothing here can be added.\n\n"
    "qbfeed adds magnet links, info hashes, .torrent links and .torrent files. "
    "Paste something else, or read the note above."
)


class AddPane(Vertical):
    BINDINGS = [
        Binding("ctrl+enter,ctrl+j", "find", "Find torrents", key_display="ctrl+⏎"),
        Binding("ctrl+s", "add", "Add selected"),
        Binding("escape", "stop", "Stop", priority=True),
        Binding("ctrl+l", "forget_files", "Forget files", show=False),
        Binding("ctrl+o", "take_files", "Download web links as files"),
    ]

    def __init__(self, files: list[Source], **kwargs) -> None:
        super().__init__(**kwargs)
        self.files = files
        self.rows: dict[str, Row] = {}
        self.found: Found | None = None
        self.checked = False
        self.check_error: QBittorrentError | None = None
        self.batch_text = ""
        self.batch_labels: list[str] = []
        self.sending = False
        self.stopping = False
        self.progress = (0, 0)
        self.last_run = ""
        self._stop = threading.Event()
        self._torrent_width = 24
        self._filed = True
        self._cursor_key: str | None = None
        self._batch_id = ""
        self._jobs: dict[str, str] = {}
        self._any_file = False  # row key -> download job id, this run

    @property
    def desk(self) -> DeskApp:
        return self.app  # type: ignore[return-value]

    # -- layout ---------------------------------------------------------------

    def compose(self) -> ComposeResult:
        defaults = self.desk.settings.defaults
        with Horizontal(id="add-desk"):
            with Vertical(id="paste-card", classes="card"):
                yield Static("Paste anything with torrents in it", classes="h2")
                yield Static("JSON, CSV, RSS, notes, chat… or drop .torrent files.", classes="hint")
                yield PasteArea(
                    id="paste",
                    soft_wrap=True,
                    tab_behavior="focus",
                    placeholder="magnet:?xt=urn:btih:…\nhttps://…/file.torrent\nor a whole page",
                )
                yield Static(id="files", classes="hint")
                with Vertical(classes="for-all"):
                    yield Label("Category for all")
                    yield Select(
                        [(defaults.category, defaults.category)] if defaults.category else [],
                        prompt="From the input",
                        value=defaults.category or Select.NULL,
                        id="all-category",
                    )
                    yield Label("Tags for all")
                    yield Input(
                        ", ".join(defaults.tags),
                        placeholder="e.g. inbox, linux",
                        suggester=TagSuggester(self.desk.link.tags),
                        id="all-tags",
                    )
                    yield Label("Save path for all")
                    yield Input(
                        defaults.save_path or "", placeholder="qBittorrent decides", id="all-save"
                    )
                yield Static(
                    "A larger window shows category, tags and save path for all. "
                    "e edits one torrent.",
                    classes="hint for-all-note",
                )
                yield Button("Find torrents", id="find", classes="outline", flat=True)
                yield Static(id="slip")
            with Vertical(id="found-card", classes="card"):
                yield Static(id="found-head")
                yield Static(EMPTY, id="found-empty")
                yield FoundTable(id="found")
                yield Static(id="found-detail")
                with Vertical(id="add-bar"):
                    yield Static(id="budget-words")
                    with Horizontal(id="add-row"):
                        yield Static(id="budget-bar")
                        yield DeskCheck("Add paused", bool(defaults.paused), id="add-paused")
                        yield Button(
                            "Add torrents",
                            id="add-button",
                            classes="primary",
                            flat=True,
                            disabled=True,
                        )

    def on_mount(self) -> None:
        self._ticker = self.set_interval(0.25, self._tick, pause=True)
        self.query_one("#found-card").add_class("-empty")
        self._show_files()
        self.show_slip()
        self.refresh_bar()
        self._head(Text("Found torrents", style=Style(bold=True)), Text(""))
        self.query_one("#paste", TextArea).focus()

    def on_resize(self) -> None:
        self.call_after_refresh(self._fit_columns)

    def _fit_columns(self) -> None:
        table = self.query_one(FoundTable)
        card = self.query_one("#found-card")
        room = card.content_size.width - 1
        fixed = INCLUDE_WIDTH + SIZE_WIDTH + FILED_WIDTH + STAMP_WIDTH
        width = room - fixed - 2 * table.cell_padding * len(COLUMNS)
        filed = width >= 18  # a narrow window drops the category column, never the status
        if not filed:
            fixed -= FILED_WIDTH
            width = room - fixed - 2 * table.cell_padding * (len(COLUMNS) - 1)
        width = max(12, width)
        if width != self._torrent_width or filed != self._filed or not table.columns:
            self._torrent_width, self._filed = width, filed
            self.render_rows(keep_cursor=True)
        self.refresh_bar()

    # -- reading the "for all" fields ------------------------------------------

    def defaults(self) -> Meta:
        category = self.query_one("#all-category", Select).value
        paused = self.query_one("#add-paused", DeskCheck).value
        return Meta(
            category=category if isinstance(category, str) and category else None,
            tags=tags_from(self.query_one("#all-tags", Input).value),
            save_path=self.query_one("#all-save", Input).value.strip() or None,
            paused=True if paused else (False if self.desk.settings.defaults.paused else None),
        )

    def apply_defaults(self) -> None:
        meta = self.defaults()
        for row in self.rows.values():
            if not row.edited and row.status in SENDABLE and row.found.kind in TORRENT_KINDS:
                row.item = row.found.with_defaults(meta)
        self.render_rows(keep_cursor=True)

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id == "all-category":
            self.apply_defaults()

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id in ("all-tags", "all-save"):
            self.apply_defaults()

    def on_checkbox_changed(self, event: DeskCheck.Changed) -> None:
        if event.checkbox.id == "add-paused":
            self.apply_defaults()

    def on_link(self) -> None:
        """qBittorrent answered (or stopped answering): refresh pickers, checks and free space."""
        link = self.desk.link
        select = self.query_one("#all-category", Select)
        value = select.value
        names = list(link.categories)
        if isinstance(value, str) and value and value not in names:
            names.append(value)
        select.set_options([(name, name) for name in names])
        if isinstance(value, str) and value in names:
            select.value = value
        self.query_one("#all-tags", Input).suggester = TagSuggester(link.tags)
        save = self.query_one("#all-save", Input)
        save.placeholder = (
            f"qBittorrent's: {link.save_path}" if link.save_path else "qBittorrent decides"
        )
        if link.connection and any(r.status == "would_add" for r in self.rows.values()):
            self.recheck()
        self.refresh_bar()

    # -- finding --------------------------------------------------------------

    def action_find(self) -> None:
        if self.sending:
            self.app.notify("Wait for this batch to finish, or press escape to stop it.")
            return
        text = self.query_one("#paste", TextArea).text
        if not text.strip() and not self.files:
            self._head(
                Text("Nothing to read yet", style=Style(bold=True)),
                Text("Paste magnet links, .torrent links, info hashes or a whole page first."),
            )
            self.query_one("#paste", TextArea).focus()
            return
        self.batch_text = text
        self.batch_labels = (["pasted text"] if text.strip() else []) + [
            os.path.basename(s.label) for s in self.files
        ]
        self._head(Text("Reading…", style=Style(bold=True)), Text(""))
        self._find(text, list(self.files), self._any_file)
        self._any_file = False

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "find":
            event.stop()
            self.action_find()
        elif event.button.id == "add-button":
            event.stop()
            if self.sending:
                self.action_stop()
            else:
                self.action_add()

    @work(thread=True, exclusive=True, group="find")
    def _find(self, text: str, files: list[Source], any_file: bool = False) -> None:
        sources = [Source("pasted text", text=text, base_dir=os.getcwd())] if text.strip() else []
        try:
            found = find(sources + files, downloads=self.desk.downloads_enabled, any_file=any_file)
        except InputError as exc:
            self.app.call_from_thread(
                self._head, Text("Could not read the input", style=Style(bold=True)), Text(str(exc))
            )
            return
        existing: set[str] = set()
        error = None
        checked = False
        if self.desk.link.connection and found.items:
            existing, error = check_existing(self.desk.session, found.items)
            checked = error is None
        self.app.call_from_thread(self._show_found, found, existing, checked, error)

    def _show_found(
        self, found: Found, existing: set[str], checked: bool, error: QBittorrentError | None
    ) -> None:
        self.found, self.checked, self.check_error = found, checked, error
        self.rows = {}
        self.last_run = ""
        meta = self.defaults()
        for index, item in enumerate(found.items):
            exists = bool(item.info_hash and item.info_hash in existing)
            key = f"r{index}"
            self.rows[key] = Row(
                key,
                item,
                item.with_defaults(meta) if item.kind in TORRENT_KINDS else item,
                status="exists" if exists else "would_add",
                detail="qBittorrent already has it" if exists else "",
                include=not exists,
            )
        for index, invalid in enumerate(found.invalid):
            key = f"x{index}"
            self.rows[key] = Row(
                key, invalid.item, invalid.item, "invalid", invalid.reason, include=False
            )
        self.render_rows()
        self._found_head()
        self.refresh_bindings()
        table = self.query_one(FoundTable)
        if self.rows:
            table.move_cursor(row=0, animate=False)
            table.focus()

    def _can_take_files(self) -> bool:
        found = self.found
        return bool(found and found.web_links and self.desk.downloads_enabled and not self.sending)

    def action_take_files(self) -> None:
        """Find again, taking the web links that are neither torrents nor files as files."""
        if self._can_take_files():
            self._any_file = True
            self.action_find()

    def _found_head(self) -> None:
        found = self.found
        if found is None:
            return
        count = len(found.items) + len(found.invalid)
        read_as = ", ".join(found.flavors) or "plain text"
        p = self.desk.palette
        if not count:
            where = ", ".join(found.labels) or "the input"
            if found.blank:
                second = f"nothing to add in {where}"
            elif found.bad_magnets:
                second = f"{plural(found.bad_magnets, 'magnet link')} had no BitTorrent hash."
            elif found.web_links:
                second = neither(found.web_links) + (
                    "; ctrl+o downloads them as files" if self._can_take_files() else ""
                )
            else:
                second = "Try a magnet link, an info hash or a .torrent link."
            self._head(
                Text(f"No torrents found in {where}, read as {read_as}", style=Style(bold=True)),
                Text(second, style=p["muted"]),
            )
            return
        files = sum(1 for i in found.items if i.kind == "download")
        found_what = plural(count - files, "torrent") if count - files else ""
        if files:
            file_words = plural(files, "file") + " to download"
            found_what = f"{found_what} and {file_words}" if found_what else file_words
        first = Text(no_wrap=True, overflow="ellipsis")
        first.append(f"Found {found_what}", Style(bold=True))
        first.append(f" · read as {read_as}")
        second = Text(no_wrap=True, overflow="ellipsis")
        if count - files == 0:
            pass
        elif self.checked:
            second.append("checked against qBittorrent", p["muted"])
        elif self.check_error is not None:
            second.append(f"not checked: {self.check_error.short}", p["warn"])
        elif not self.desk.link.connection:
            second.append("not checked: not connected", p["warn"])
        notes = []
        if self.last_run:
            notes.append(self.last_run)
        if found.duplicates:
            notes.append(f"{plural(found.duplicates, 'duplicate')} left out")
        if found.web_links:
            take = " (ctrl+o downloads them)" if self._can_take_files() else ""
            notes.append(neither(found.web_links, ignored=True) + take)
        if found.empty_inputs and len(found.empty_inputs) < len(found.labels):
            names = ", ".join(os.path.basename(n) for n in found.empty_inputs)
            notes.append(f"nothing to add in {names}")
        notes += found.warnings
        hint = " · ".join(notes) or "space ticks · e edits · ctrl+s adds"
        second.append((" · " if second.plain else "") + hint, p["muted"])
        self._head(first, second)

    def _head(self, first: Text, second: Text) -> None:
        head = Text(no_wrap=True, overflow="ellipsis")
        head.append_text(first)
        head.append("\n")
        head.append_text(second)
        self.query_one("#found-head", Static).update(head)

    @work(thread=True, exclusive=True, group="recheck")
    def recheck(self) -> None:
        items = [r.item for r in self.rows.values() if r.status == "would_add"]
        existing, error = check_existing(self.desk.session, items)
        self.app.call_from_thread(self._rechecked, existing, error)

    def _rechecked(self, existing: set[str], error: QBittorrentError | None) -> None:
        if error is None:
            self.checked, self.check_error = True, None
        for row in self.rows.values():
            if row.status == "would_add" and row.item.info_hash in existing:
                row.status, row.include = "exists", False
                row.detail = "qBittorrent already has it"
        self.render_rows(keep_cursor=True)
        self._found_head()

    # -- the list ---------------------------------------------------------------

    def columns(self) -> tuple[str, ...]:
        return COLUMNS if self._filed else tuple(c for c in COLUMNS if c != "filed")

    def cells(self, row: Row) -> dict[str, Text]:
        p = self.desk.palette
        item = row.item
        dim = not row.include and row.status in SENDABLE or row.status == "invalid"
        problem = row.status in ("failed", "invalid", "not_sent") and bool(row.detail)
        second, tone = (row.detail if problem else source_line(item)), ""
        if row.sending and row.job is not None:
            second, tone = job_line(row.job), "stamp"
        name = item.rename or item.name or item.display_name()
        swatch = None
        if not self._filed and item.kind in TORRENT_KINDS:
            swatch = item.meta.category or ""
        size = item.size or (row.job.total if row.job else None)
        cursor = row.key == self._cursor_key
        cells = {
            "include": include_cell(row.status, row.include, row.sending, p, cursor),
            "torrent": torrent_cell(
                name,
                second,
                self._torrent_width,
                p,
                dim=dim,
                problem=problem,
                swatch=swatch,
                tone=tone,
            ),
            "size": size_cell(size, p, dim=dim),
            "filed": filed_cell(item, p, FILED_WIDTH, self.desk.download_folder),
            "status": stamp(row.status, p, row.stamped, row.inked),
        }
        return {key: cells[key] for key in self.columns()}

    def render_rows(self, keep_cursor: bool = False) -> None:
        table = self.query_one(FoundTable)
        cursor = table.cursor_key if keep_cursor else None
        table.clear(columns=True)
        table.add_column("", key="include", width=INCLUDE_WIDTH)
        table.add_column("Torrent", key="torrent", width=self._torrent_width)
        table.add_column(Text("Size", justify="right"), key="size", width=SIZE_WIDTH)
        if self._filed:
            table.add_column("Category · tags", key="filed", width=FILED_WIDTH)
        table.add_column("Status", key="status", width=STAMP_WIDTH)
        for row in self.rows.values():
            table.add_row(*self.cells(row).values(), key=row.key, height=2)
        self.query_one("#found-card").set_class(not self.rows, "-empty")
        self.query_one("#found-empty", Static).update(EMPTY if self.found is None else NOTHING)
        table.move_to_key(cursor)
        self._move_cursor_mark()
        self.refresh_bar()
        self.show_detail()

    def update_row(self, row: Row, detail: bool = True) -> None:
        table = self.query_one(FoundTable)
        try:
            for column, value in self.cells(row).items():
                table.update_cell(row.key, column, value)
        except Exception:  # the table is being rebuilt
            return
        if detail and table.cursor_key == row.key:
            self.show_detail()

    def on_data_table_row_highlighted(self, event: FoundTable.RowHighlighted) -> None:
        if event.data_table.id == "found":
            self._move_cursor_mark()
            self.show_detail()

    def _move_cursor_mark(self) -> None:
        """Invert the tick box of the row under the cursor (and only that row)."""
        key = self.query_one(FoundTable).cursor_key
        previous, self._cursor_key = self._cursor_key, key
        for old in {previous, key} - {None}:
            row = self.rows.get(old or "")
            if row is not None:
                self.update_row(row, detail=False)

    def show_detail(self) -> None:
        detail = self.query_one("#found-detail", Static)
        table = self.query_one(FoundTable)
        row = self.rows.get(table.cursor_key or "")
        if row is None:
            detail.update("")
            return
        p, item = self.desk.palette, row.item
        meta = item.meta
        first = Text(no_wrap=True, overflow="ellipsis")
        first.append(item.rename or item.name or item.display_name(), Style(bold=True))
        first.append(f"  {shown_source(item)}", p["muted"])
        second = Text(no_wrap=True, overflow="ellipsis")
        ink = {"exists": "keep", "failed": "fail", "invalid": "fail", "not_sent": "muted"}
        tone = Style(color=p[ink.get(row.status, "stamp")], bold=True)
        second.append(stamp_line(row.status, row.stamped), tone)
        if row.detail:
            second.append(f": {row.detail}", p[ink.get(row.status, "muted")])
        elif row.sending and row.job is not None:
            second.append(f": {job_line(row.job)}", p["stamp"])
        parts = []
        if item.kind == "download":
            parts.append(f"saved by qbfeed into {self.desk.download_folder}")
        else:
            if item.info_hash:
                parts.append(f"hash {item.info_hash[:8]}…{item.info_hash[-4:]}")
            parts.append(f"save path {meta.save_path or self._where(meta.category)}")
            paused = {None: "paused: qBittorrent decides", True: "paused", False: "started"}
            parts.append(paused[meta.paused])
        if item.rename:
            parts.append(f"renamed from {item.name or item.display_name()}")
        second.append("  ·  " + " · ".join(parts), p["muted"])
        both = Text(no_wrap=True, overflow="ellipsis")
        if self.screen.has_class("-short"):
            # one line: the state and its reason come first, so a failure stays readable
            both.append_text(second)
        else:
            both.append_text(first)
            both.append("\n")
            both.append_text(second)
        detail.update(both)

    def _where(self, category: str | None) -> str:
        link = self.desk.link
        if category and link.categories.get(category):
            return f"{link.categories[category]} (category's)"
        return f"{link.save_path} (qBittorrent's)" if link.save_path else "qBittorrent's default"

    def selected(self) -> list[Row]:
        return [r for r in self.rows.values() if r.include and r.status in SENDABLE]

    def on_found_table_toggle(self, event: FoundTable.Toggle) -> None:
        row = self.rows.get(event.key)
        if row is None or self.sending:
            return
        if row.status not in SENDABLE:
            self.app.notify(self._why_fixed(row), title=label(row.status))
            return
        row.include = not row.include
        self.update_row(row)
        self.refresh_bar()

    def on_found_table_select_new(self, _event: FoundTable.SelectNew) -> None:
        if self.sending:
            return
        new = [r for r in self.rows.values() if r.status in ("would_add", "not_sent")]
        tick = not all(r.include for r in new)
        for row in new:
            row.include = tick
            self.update_row(row)
        self.refresh_bar()

    def on_found_table_edit(self, event: FoundTable.Edit) -> None:
        row = self.rows.get(event.key)
        if row is None or self.sending:
            return
        if row.status not in SENDABLE:
            self.app.notify(self._why_fixed(row), title=label(row.status))
            return
        if row.item.kind == "download":
            self.app.notify(
                f"Files are saved as they are into {self.desk.download_folder}; there is "
                "nothing to edit. Start with --download-dir to save them elsewhere.",
                title="A file link",
            )
            return
        link = self.desk.link
        screen = EditScreen(row.item, link.categories, link.tags, link.save_path)
        self.app.push_screen(screen, partial(self._edited, row.key))

    def _edited(self, key: str, edit: Edit | None) -> None:
        row = self.rows.get(key)
        if row is None or edit is None:
            return
        row.edit(replace(row.item, meta=edit.meta, rename=edit.rename))
        self.update_row(row)
        self.refresh_bar()

    @staticmethod
    def _why_fixed(row: Row) -> str:
        if row.status == "invalid":
            return f"This .torrent file can't be added: {row.detail}."
        if row.status == "exists":
            return "qBittorrent already has this torrent, so qbfeed won't send it again."
        return "Already sent. qbfeed doesn't change torrents in qBittorrent; qBittorrent does."

    # -- the add bar ------------------------------------------------------------

    def refresh_bar(self) -> None:
        if not self.is_mounted:
            return
        p = self.desk.palette
        chosen = self.selected()
        torrents = [r.item for r in chosen if r.item.kind in TORRENT_KINDS]
        files = [r.item for r in chosen if r.item.kind not in TORRENT_KINDS]
        bar_widget = self.query_one("#budget-bar", Static)
        words_widget = self.query_one("#budget-words", Static)
        width = max(4, bar_widget.size.width or 40)
        words_width = max(20, words_widget.size.width or 80)
        link = self.desk.link
        lines: list[tuple[Text, Text]] = []
        both = bool(torrents and files)
        if torrents or not files:
            lines.append(
                budget(
                    torrents,
                    link.free,
                    link.save_path,
                    p,
                    width,
                    words_width,
                    "torrents" if both else "",
                )
            )
        if files:
            folder = self.desk.download_folder
            lines.append(
                budget(
                    files,
                    self.desk.download_free(),
                    folder,
                    p,
                    width,
                    words_width,
                    "files" if both else "",
                )
            )
        if self.sending:
            done, total = self.progress
            words = Text(no_wrap=True, overflow="ellipsis")
            if total:
                words.append(f"Sending {done} of {plural(total, 'torrent')}", Style(bold=True))
            running = sum(1 for r in self.rows.values() if r.sending and r.job is not None)
            if running:
                words.append(" · " if total else "", Style(bold=True))
                words.append(f"downloading {plural(running, 'file')}", Style(bold=True))
            words.append(" · stopping" if self.stopping else " · escape stops", p["muted"])
            lines = [(words, lines[0][1])] + ([(Text(""), lines[1][1])] if len(lines) > 1 else [])
        words_widget.update(Text("\n").join(w for w, _ in lines))
        bar_widget.update(Text("\n").join(b for _, b in lines))
        self.query_one("#add-bar").set_class(len(lines) > 1, "-two")
        button = self.query_one("#add-button", Button)
        if self.sending:
            button.label = "Stopping…" if self.stopping else "Stop"
            button.set_class(True, "danger")
            button.set_class(False, "primary")
            button.disabled = self.stopping
        else:
            count = len(chosen)
            if not count:
                button.label = "Add torrents"
            elif not files:
                button.label = f"Add {plural(count, 'torrent')}"
            elif not torrents:
                button.label = f"Download {plural(len(files), 'file')}"
            else:
                button.label = f"Add {len(torrents)} + {plural(len(files), 'file')}"
            button.set_class(False, "danger")
            button.set_class(True, "primary")
            button.disabled = not count

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if action == "stop":
            return self.sending
        if action == "take_files":
            return self._can_take_files()
        return True

    # -- adding -----------------------------------------------------------------

    def action_add(self) -> None:
        if self.sending:
            return
        rows = self.selected()
        if not rows:
            self.app.notify(
                "Tick at least one torrent: space ticks a row, a ticks every new one.",
                title="Nothing selected",
                severity="warning",
            )
            return
        self.sending, self.stopping = True, False
        self.progress = (0, sum(1 for r in rows if r.item.kind in TORRENT_KINDS))
        self._batch_id = history.new_batch("tui", [], None)["id"]
        self._jobs = {}
        self._stop.clear()
        self.refresh_bindings()
        self.refresh_bar()
        self._send(rows, self.batch_text, list(self.batch_labels))

    def action_stop(self) -> None:
        if self.sending and not self.stopping:
            self.stopping = True
            self._stop.set()
            for job_id in self._jobs.values():  # their .part files stay, to resume later
                self.desk.downloads.stop(job_id)
            self.refresh_bar()

    @work(thread=True, exclusive=True, group="send")
    def _send(self, rows: list[Row], text: str, labels: list[str]) -> None:
        """Files start downloading at once; torrents go to qBittorrent one by one.

        qBittorrent is asked only when the batch has torrents. If it can't be reached the
        torrents are not sent, and the files still download.
        """
        app = self.desk
        call = app.call_from_thread
        started = time.time()
        torrents = [r for r in rows if r.item.kind in TORRENT_KINDS]
        files = [r for r in rows if r.item.kind not in TORRENT_KINDS]
        for row in files:
            call(self._start_download, row)
        if torrents:
            self._send_torrents(torrents)
        self._wait_for_downloads(files)
        self._finish(rows, text, labels, started)

    def _send_torrents(self, rows: list[Row]) -> None:
        app, session = self.desk, self.desk.session
        call = app.call_from_thread
        existing: set[str] = set()
        try:
            if app.link.connection is None:
                session.connect()
            existing = session.existing([r.item for r in rows])
        except (AuthFailed, ConnectionFailed) as exc:
            for row in rows:
                call(self._stamp, row, "not_sent", "nothing was sent: qBittorrent didn't answer")
            call(app.show_error, exc)
            return
        except QBittorrentError as exc:
            call(
                app.notify,
                f"Could not ask qBittorrent which torrents it has ({exc.short}); sending anyway.",
                severity="warning",
            )
        for index, row in enumerate(rows):
            if self._stop.is_set():
                for rest in rows[index:]:
                    call(self._stamp, rest, "not_sent", "stopped before it was sent")
                return
            call(self._sending, row, index)
            if row.item.info_hash and row.item.info_hash in existing:
                status, detail = "exists", "qBittorrent already has it"
            else:
                try:
                    result = self.send_one(row.item)
                except QBittorrentError as exc:
                    call(
                        self._stamp,
                        row,
                        "not_sent",
                        f"the connection failed while sending ({exc.short}): check qBittorrent",
                    )
                    for rest in rows[index + 1 :]:
                        call(self._stamp, rest, "not_sent", "")
                    call(app.show_error, exc)
                    return
                status, detail = result.status, result.detail
            call(self._stamp, row, status, detail)

    def _wait_for_downloads(self, rows: list[Row]) -> None:
        """Stamp each file as its download ends; stopping stops the ones still running."""
        call = self.desk.call_from_thread
        waiting = [r for r in rows if r.job is not None]
        while waiting:
            if self._stop.is_set():
                for row in waiting:
                    self.desk.downloads.stop(row.job.id)  # type: ignore[union-attr]
            for row in list(waiting):
                job = row.job
                if job is not None and job.finished is not None:
                    call(self._stamp, row, job.state, job.detail)
                    waiting.remove(row)
            if waiting:
                time.sleep(0.05)

    def _start_download(self, row: Row) -> None:
        job_id = f"{self._batch_id}:{row.key}"
        row.job = self.desk.downloads.submit(job_id, row.item, self.desk.settings.download_dir)
        self._jobs[row.key] = job_id
        row.sending = True
        self.desk.track_download(job_id)
        self.update_row(row)
        self._ticker.resume()

    def _tick(self) -> None:
        """Keep running downloads' progress lines current."""
        running = [r for r in self.rows.values() if r.sending and r.job is not None]
        for row in running:
            self.update_row(row)
        if running:
            self.refresh_bar()
        elif not self.sending:
            self._ticker.pause()

    def send_one(self, item: Item) -> AddResult:
        """Send one torrent to qBittorrent. Runs in the sending thread.

        File links don't come here: they go to the app's DownloadManager
        (``_start_download``), which answers with the same words.
        """
        return self.desk.session.add(item)

    def _finish(self, rows: list[Row], text: str, labels: list[str], started: float) -> None:
        """Write the batch to the history, then hand the desk back."""
        sent = {r.key for r in rows}
        kept = [r for r in self.rows.values() if r.key in sent or r.status in ("invalid", "exists")]
        batch = history.new_batch("tui", labels, text)
        batch["started"] = started
        batch["results"] = [history.result_record(r.item, r.status, r.detail) for r in kept]
        error = ""
        try:
            history.record(batch)
        except OSError as exc:
            error = f"The batch was not saved to the history: {exc.strerror or exc}."
        self.app.call_from_thread(self._sent, rows, error)

    def _sending(self, row: Row, index: int) -> None:
        row.sending = True
        self.progress = (index + 1, self.progress[1])
        self.update_row(row)
        self.refresh_bar()

    def _stamp(self, row: Row, status: str, detail: str) -> None:
        row.status, row.detail, row.sending = status, detail, False
        row.stamped = time.time()
        if status in DONE:
            row.include = False
        if status in ("added", "queued") and row.item.kind in TORRENT_KINDS:
            self.desk.track(row.item, row.stamped)
        row.inked = self.app.animation_level != "none"
        self.update_row(row)
        if row.inked:
            self.set_timer(STAMP_STEP, partial(self._settle, row))

    def _settle(self, row: Row) -> None:
        row.inked = False
        self.update_row(row)

    def _sent(self, rows: list[Row], error: str) -> None:
        self.sending = self.stopping = False
        self._jobs = {}
        self.refresh_bindings()
        summary = counts_text(
            [{"status": r.status} for r in rows]  # what this run did
        )
        self.last_run = f"This batch: {summary}"
        self._found_head()
        self.refresh_bar()
        self.show_slip()
        if any(r.item.kind in TORRENT_KINDS for r in rows):
            self.desk.refresh_free()  # qBittorrent is asked only about batches with torrents
        if error:
            self.app.notify(error, severity="warning")
        problems = any(r.status in ("failed", "not_sent") for r in rows)
        self.app.notify(
            summary[:1].upper() + summary[1:],
            title="Batch done",
            severity="warning" if problems else "information",
        )

    # -- files and history ----------------------------------------------------------

    def _show_files(self) -> None:
        files = self.query_one("#files", Static)
        if not self.files:
            files.set_class(True, "-hidden")
            return
        files.set_class(False, "-hidden")
        names = ", ".join(os.path.basename(s.label) for s in self.files)
        line = Text(no_wrap=True, overflow="ellipsis")
        line.append(f"{plural(len(self.files), 'file')}: ", Style(bold=True))
        line.append(names)
        line.append(" · ctrl+l or click removes", self.desk.palette["muted"])
        files.update(line)

    def on_paste_area_files_dropped(self, event: PasteArea.FilesDropped) -> None:
        """Files dropped on the terminal: read them, list them, and find what's in them."""
        known = {s.path for s in self.files}
        added = []
        for path in event.paths:
            if path in known:
                continue
            try:
                with open(path, "rb") as handle:
                    data = handle.read(16 * 1024 * 1024 + 1)
                source = source_from_bytes(path, data, path, os.path.dirname(path))
            except OSError as exc:
                self._head(
                    Text("Could not read a dropped file", style=Style(bold=True)),
                    Text(f"{os.path.basename(path)}: {exc.strerror or exc}"),
                )
                return
            except InputError as exc:
                self._head(
                    Text("Could not read a dropped file", style=Style(bold=True)), Text(str(exc))
                )
                return
            source.path = source.path or path
            added.append(source)
            known.add(path)
        self.files += added
        self._show_files()
        self.action_find()

    def on_click(self, event) -> None:
        if getattr(event.widget, "id", None) == "files":
            self.action_forget_files()

    def action_forget_files(self) -> None:
        if self.files:
            self.files = []
            self._show_files()
            self.app.notify("The files were removed; they won't be read again.")

    def load_text(self, text: str) -> None:
        """Put text on the desk (from the history) and find what's in it."""
        if self.sending:
            self.app.notify("Wait for this batch to finish, or press escape to stop it.")
            return
        self.files = []
        self._show_files()
        self.query_one("#paste", TextArea).load_text(text)
        self.action_find()

    def show_slip(self) -> None:
        slip = self.query_one("#slip", Static)
        try:
            batches = history.load(limit=1)
        except OSError:
            batches = []
        if not batches:
            slip.set_class(True, "-hidden")
            return
        p = self.desk.palette
        batch = batches[0]
        text = Text(no_wrap=True, overflow="ellipsis")
        text.append(f"Last batch · {when_text(batch.get('finished') or batch.get('started'))}")
        text.append("\n" + counts_text(batch.get("results") or []), Style(color=p["stamp"]))
        slip.update(text)
        slip.set_class(False, "-hidden")

    def rerender(self) -> None:
        self.render_rows(keep_cursor=True)
        self._found_head()
        self.show_slip()
