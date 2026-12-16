"""The desk: a bookcloth-green bar, four tabs, and the connection to qBittorrent."""

from __future__ import annotations

import shutil
import time
from collections.abc import Mapping
from pathlib import Path
from urllib.parse import urlsplit

from rich.style import Style
from rich.text import Text
from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal
from textual.widgets import ContentSwitcher, Footer, Static, Tab, Tabs

from .. import config
from ..client import QBittorrentError
from ..downloads import DownloadManager, short_home
from ..engine import Session, Source
from ..models import Item, format_size
from .add_tab import AddPane
from .history_tab import HistoryPane
from .settings_tab import SettingsPane
from .state import Link
from .theme import DARK_NAME, DARK_THEME, LIGHT, LIGHT_NAME, LIGHT_THEME, palette
from .watching_tab import WatchingPane

PAGES = ("add", "watching", "history", "settings")

CSS = """
Screen { background: $ground; color: $ink; }

/* the desk bar */
#desk { height: 3; background: $desk; color: $desk-ink; padding: 0 2; }
#mark { width: auto; height: 3; content-align: left middle; text-style: bold; color: #ffffff;
        padding-right: 3; }
#tabs { width: 50; height: 2; margin-top: 1; background: $desk; }
#tabs Tab { color: $desk-ink; padding: 0 2; }
#tabs Tab:hover { color: #ffffff; }
#tabs Tab.-active { color: #ffffff; text-style: bold; }
#tabs:focus Tab.-active { text-style: bold underline; }
#tabs Underline > .underline--bar { color: $desk-hi; background: $desk; }
#conn { width: 1fr; height: 3; content-align: right middle; color: $desk-ink; }

#banner { display: none; height: auto; margin: 1 1 0 1; padding: 0 2; background: $paper;
          border-left: thick $fail; color: $ink; }
#banner.-shown { display: block; }
#pages { height: 1fr; }
#pages > *, #add-desk, #settings-desk { background: $ground; }

/* paper, rules and type */
.card { background: $paper; border: round $line; padding: 0 1; }
.h2 { text-style: bold; height: 1; }
.hint { color: $muted; }
.grow { width: 1fr; }
.card Label { text-style: bold; margin-top: 1; }
#paste-card Label { margin-top: 0; }
Input { border: round $field; background: $paper; color: $ink; height: 3; padding: 0 1; }
Input:focus { border: round $go; background-tint: transparent; }
Input > .input--placeholder, Input > .input--suggestion { color: $off; }
Select > SelectCurrent { border: round $field; background: $paper; padding: 0 1; }
Select:focus > SelectCurrent { border: round $go; background-tint: transparent; }
Select > SelectOverlay { border: round $go; background: $paper; }
TextArea { border: round $field; background: $paper; scrollbar-size-vertical: 1; }
TextArea:focus { border: round $go; background-tint: transparent; }
TextArea > .text-area--placeholder { color: $off; }

Button.-style-flat { height: 3; min-width: 12; text-style: bold; }
Button.-style-flat.primary { background: $desk; border: block $desk; color: #ffffff; }
Button.-style-flat.primary:hover { background: $budget; border: block $budget; }
Button.-style-flat.danger { background: $fail; border: block $fail; color: #ffffff; }
Button.-style-flat.outline { background: $paper; border: round $go; color: $go; }
Button.-style-flat.outline:hover { background: $head; }
Button.-style-flat.quiet { background: $paper; border: round $field; color: $ink; }
Button.-style-flat.quiet:hover { background: $head; }
Button.-style-flat:disabled { background: $head; border: round $line; color: $off; }

DeskCheck { border: none; background: transparent; padding: 0 1; height: 1; }
DeskCheck > .toggle--button { background: transparent; color: $muted; }
DeskCheck.-on > .toggle--button { color: $go; text-style: bold; }
DeskCheck:focus > .toggle--label { text-style: underline; background: transparent; }

DataTable { background: $paper; height: 1fr; scrollbar-size-vertical: 1;
            scrollbar-size-horizontal: 0; }
DataTable:focus { background-tint: transparent; }
DataTable > .datatable--header { background: $head; color: $muted; text-style: bold; }
DataTable:focus > .datatable--header { background-tint: transparent; }
DataTable > .datatable--cursor { background: $head; color: $ink; text-style: none; }
DataTable:focus > .datatable--cursor { background: $focus; color: $ink; text-style: none; }
DataTable > .datatable--hover { background: $head; }

#found-head, #found-detail, #budget-words, #watch-head, #batch-head, #batches-head, #conn,
#watch-detail, #batch-detail,
#files, #slip { text-wrap: nowrap; text-overflow: ellipsis; }

/* the Add tab */
#add-desk { padding: 1 1 0 1; }
#paste-card { width: 38; height: 1fr; margin-right: 1; padding: 0 1; }
#paste-card .h2 { margin-top: 1; }
#paste { height: 1fr; min-height: 4; margin: 1 0; }
#files { margin-top: 1; height: auto; }
#find { width: 1fr; margin-top: 1; }
#slip { height: auto; margin-top: 1; border-top: dashed $field; color: $muted; }
#found-card { width: 1fr; height: 1fr; padding: 0; }
#found-head { height: 2; padding: 0 2; margin-top: 1; }
#found-empty { height: 1fr; padding: 1 2; color: $muted; }
#found { height: 1fr; margin-top: 1; }
#found-detail { height: 3; padding: 0 2; border-top: solid $line; color: $ink; }
#add-bar { height: 6; dock: bottom; background: $head; border-top: solid $line; padding: 0 2; }
#budget-words { height: auto; margin-top: 1; }
#add-bar.-two { height: 7; }
#add-row { height: 3; }
#budget-bar { width: 1fr; height: 3; content-align: left middle; text-wrap: nowrap;
              text-overflow: clip; }
#add-paused { margin: 1 2 0 2; }
#add-button { min-width: 20; }

#found-card.-empty #found, #found-card.-empty #found-detail { display: none; }
#found-card #found-empty { display: none; }
#found-card.-empty #found-empty { display: block; }
.-hidden { display: none; }
AddPane { overflow: hidden hidden; }
#paste-card { overflow-y: auto; scrollbar-size-vertical: 1; }
.for-all { height: auto; }
.for-all-note { display: none; margin-top: 1; height: auto; }

/* small terminals: Add stays in reach, the found list keeps its rows */
Screen.-narrow #paste-card { width: 30; }
Screen.-narrow #tabs { width: 42; }
Screen.-narrow #tabs Tab { padding: 0 1; }
Screen.-narrow #desk { padding: 0 1; }
Screen.-short .for-all, Screen.-narrow .for-all { display: none; }
Screen.-short .for-all-note, Screen.-narrow .for-all-note { display: block; }
Screen.-short #slip { display: none; }
Screen.-short #found-detail { height: 2; }
Screen.-short #add-bar.-two { height: 6; }
Screen.-short #found-head { margin-top: 0; }
Screen.-short #found { margin-top: 0; }
Screen.-short #add-bar { height: 5; }
Screen.-short #budget-words { margin-top: 0; }
Screen.-short #banner { margin-top: 0; }
Screen.-short #add-desk, Screen.-short #history { padding-top: 0; }

/* Watching */
#watch-card { margin: 1 1 0 1; height: 1fr; padding: 0; }
#watch-head { height: 2; padding: 0 2; margin: 1 0; }
#watch-empty { padding: 1 2; color: $muted; display: none; }
#watch-card.-empty #watch-empty { display: block; }
#watch-card.-empty #watch-table, #watch-card.-empty #watch-detail { display: none; }

/* History */
#history { padding: 1 1 0 1; }
#batches-card { width: 46; height: 1fr; margin-right: 1; padding: 0; }
#batches-head, #batch-head { height: 2; padding: 0 2; margin: 1 0; }
#batches-empty { padding: 0 2; color: $muted; }
#batch-card { width: 1fr; height: 1fr; padding: 0; }
#batch-actions { height: 4; dock: bottom; background: $head; border-top: solid $line;
                 padding: 0 2; }
#batch-actions Button { margin-right: 1; }
#batch-actions Button.-style-flat.quiet, #batch-actions Button.-style-flat.outline {
    background: $head; }
#batch-actions Button.-style-flat.quiet:hover, #batch-actions Button.-style-flat.outline:hover {
    background: $paper; }
#watch-detail, #batch-detail { height: 3; padding: 0 2; border-top: solid $line; color: $ink;
    dock: bottom; }
#batch-detail { dock: none; }
Screen.-short #watch-detail, Screen.-short #batch-detail { height: 2; }

/* Settings */
#settings-desk { height: auto; padding: 1 1 0 1; }
#conn-card { width: 2fr; height: auto; padding: 1 2; margin-right: 1; }
#help-card { width: 3fr; height: auto; padding: 1 2; }
#conn-facts { margin-top: 1; height: auto; }
#help { margin-top: 1; color: $ink; }
.actions { height: 3; margin-top: 1; }
#test-note { content-align: left middle; height: 3; padding-left: 2; }

/* modal cards */
EditScreen, ConfirmScreen { align: center middle; background: $ground 70%; }
#edit-card { width: 72; height: auto; padding: 1 2; border: round $go; }
#edit-card .pair { height: auto; }
#edit-card .pair Vertical { width: 1fr; height: auto; }
#edit-card .pair Vertical:first-child { margin-right: 2; }
#confirm-card { width: 64; height: auto; padding: 1 2; border: round $fail; }
#confirm-card .body { margin-top: 1; }
.actions Button { margin-left: 1; }

Footer { background: $paper; }
"""


class DeskApp(App[int]):
    """qbfeed's terminal desk."""

    TITLE = "qbfeed"
    CSS = CSS
    ENABLE_COMMAND_PALETTE = False
    HORIZONTAL_BREAKPOINTS = [(0, "-narrow"), (100, "-wide")]
    VERTICAL_BREAKPOINTS = [(0, "-short"), (34, "-tall")]
    BINDINGS = [
        Binding("1", "show_tab('add')", "Tabs", key_display="1–4"),
        Binding("2", "show_tab('watching')", "Watching", show=False),
        Binding("3", "show_tab('history')", "History", show=False),
        Binding("4", "show_tab('settings')", "Settings", show=False),
        Binding("ctrl+r", "reconnect", "Reconnect"),
        Binding("ctrl+t", "toggle_theme", "Light/dark"),
        Binding("ctrl+q", "quit", "Quit", priority=True),
    ]

    def __init__(
        self,
        settings: config.Settings,
        files: list[Source] | None = None,
        text: str = "",
        *,
        dark: bool = False,
        downloads: bool = True,
    ) -> None:
        super().__init__()
        self.downloads_enabled = downloads
        self._downloads: DownloadManager | None = None
        self.watch_jobs: list[str] = []
        self.settings = settings
        self.session = Session(settings)
        self.link = Link(connecting=True)
        self.files = list(files or [])
        self.text = text
        self.start_dark = dark
        self.watch_hashes: set[str] = set()
        self.watch_since: float | None = None
        self.watch_count = 0
        self._desk_ready = False
        self.register_theme(LIGHT_THEME)
        self.register_theme(DARK_THEME)
        self.theme = DARK_NAME if dark else LIGHT_NAME

    # -- files qbfeed downloads itself ------------------------------------------------

    @property
    def downloads(self) -> DownloadManager:
        """One download manager per desk, started the first time a file is sent."""
        if self._downloads is None:
            self._downloads = DownloadManager(workers=2)
        return self._downloads

    @property
    def download_folder(self) -> str:
        return short_home(self.settings.download_dir)

    def download_free(self) -> int | None:
        """Free bytes where files are saved (the nearest folder that exists)."""
        folder = Path(self.settings.download_dir)
        while not folder.exists() and folder.parent != folder:
            folder = folder.parent
        try:
            return shutil.disk_usage(folder).free
        except OSError:
            return None

    def on_unmount(self) -> None:
        """Quitting stops running downloads; their .part files stay, to resume later."""
        if self._downloads is not None:
            for job in self._downloads.jobs.values():
                job.stop.set()

    def track_download(self, job_id: str) -> None:
        self.watch_jobs.append(job_id)
        self.set_watch_count(max(self.watch_count, len(self.watch_hashes) + len(self.watch_jobs)))

    # -- theme ---------------------------------------------------------------------

    def get_theme_variable_defaults(self) -> dict[str, str]:
        return dict(LIGHT)

    @property
    def palette(self) -> Mapping[str, str]:
        return palette(self.current_theme.dark)

    def action_toggle_theme(self) -> None:
        self.theme = LIGHT_NAME if self.current_theme.dark else DARK_NAME

    def watch_theme(self, _name: str) -> None:
        if not self._desk_ready:
            return
        self.show_link()
        for pane in self.panes():
            pane.rerender()

    # -- layout ----------------------------------------------------------------------

    def compose(self) -> ComposeResult:
        with Horizontal(id="desk"):
            yield Static("qbfeed", id="mark")
            yield Tabs(
                Tab("Add", id="tab-add"),
                Tab("Watching", id="tab-watching"),
                Tab("History", id="tab-history"),
                Tab("Settings", id="tab-settings"),
                id="tabs",
            )
            yield Static(id="conn")
        yield Static(id="banner")
        with ContentSwitcher(initial="add", id="pages"):
            yield AddPane(self.files, id="add")
            yield WatchingPane(id="watching")
            yield HistoryPane(id="history")
            yield SettingsPane(id="settings")
        yield Footer()

    @property
    def add_pane(self) -> AddPane:
        return self.query_one(AddPane)

    def panes(self) -> list:
        return [
            self.query_one(AddPane),
            self.query_one(WatchingPane),
            self.query_one(HistoryPane),
            self.query_one(SettingsPane),
        ]

    def on_mount(self) -> None:
        self._desk_ready = True
        self.show_link()
        for warning in self.settings.warnings:
            self.notify(warning, title="Config", severity="warning", timeout=10)
        if self.text:
            self.add_pane.query_one("#paste").load_text(self.text)
        self.connect()
        if self.text or self.files:
            self.add_pane.action_find()

    def action_show_tab(self, page: str) -> None:
        self.query_one("#tabs", Tabs).active = f"tab-{page}"

    def on_tabs_tab_activated(self, event: Tabs.TabActivated) -> None:
        if event.tabs.id != "tabs" or event.tab.id is None:
            return
        page = event.tab.id.removeprefix("tab-")
        switcher = self.query_one("#pages", ContentSwitcher)
        previous = switcher.current
        if previous == page:
            return
        switcher.current = page
        for pane in self.panes():
            if pane.id == previous and hasattr(pane, "hidden"):
                pane.hidden()
        pane = self.query_one(f"#{page}")
        if hasattr(pane, "shown"):
            pane.shown()
        if page == "add":
            table = self.add_pane.query_one("#found")
            empty = self.add_pane.query_one("#found-card").has_class("-empty")
            (self.add_pane.query_one("#paste") if empty else table).focus()
        elif page == "watching":
            self.query_one("#watch-table").focus()

    # -- qBittorrent -------------------------------------------------------------------

    def action_reconnect(self) -> None:
        self.link.connecting = True
        self.show_link()
        self.connect()

    @work(thread=True, exclusive=True, group="connect")
    def connect(self) -> None:
        session = Session(self.settings)
        link = Link()
        try:
            link.connection = session.connect()
            link.categories = session.categories()
            link.tags = session.tags()
            link.save_path = session.default_save_path()
            link.free = session.free_space()
        except QBittorrentError as exc:
            link = Link(error=exc)
        link.checked_at = time.time()
        self.call_from_thread(self._linked, session, link)

    def _linked(self, session: Session, link: Link) -> None:
        if link.connection:
            self.session = session
        self.link = link
        self.show_link()
        if link.error is not None:
            self.show_error(link.error)
        else:
            self.clear_error()
        for pane in self.panes():
            if hasattr(pane, "on_link"):
                pane.on_link()

    def refresh_free(self) -> None:
        if self.link.connection:
            self._refresh_free()

    @work(thread=True, exclusive=True, group="free")
    def _refresh_free(self) -> None:
        try:
            free = self.session.free_space()
        except QBittorrentError:
            return
        self.call_from_thread(self._free, free)

    def _free(self, free: int | None) -> None:
        self.link.free = free
        self.show_link()
        self.add_pane.refresh_bar()

    def show_link(self) -> None:
        p, link = self.palette, self.link
        host = urlsplit(self.settings.url).netloc or self.settings.url
        narrow = self.size.width < 100
        text = Text(no_wrap=True, overflow="ellipsis", justify="right")
        if link.connecting:
            text.append(f"connecting to {host}…")
        elif link.connection:
            text.append("● ", Style(color=p["ok"]))
            text.append(f"qBittorrent {link.version}")
            if not narrow:
                text.append(f" · {host}")
            if link.free is not None:
                text.append(f" · {format_size(link.free)} free")
        else:
            text.append("✕ ", Style(color=p["desk-hi"], bold=True))
            text.append("not connected" if narrow else f"not connected · {host}")
        self.query_one("#conn", Static).update(text)

    def on_resize(self) -> None:
        self.show_link()

    def show_error(self, exc: QBittorrentError) -> None:
        p = self.palette
        lines = exc.lines()
        text = Text()
        text.append(lines[0] if lines else str(exc), Style(color=p["fail"], bold=True))
        for line in lines[1:]:
            text.append("\n" + line)
        text.append("\nctrl+r tries again · Settings (4) shows the connection", p["muted"])
        banner = self.query_one("#banner", Static)
        banner.update(text)
        banner.add_class("-shown")

    def clear_error(self) -> None:
        self.query_one("#banner", Static).remove_class("-shown")

    # -- watching ----------------------------------------------------------------------

    def track(self, item: Item, when: float) -> None:
        """Watch a torrent this session added: by hash, or by time for links without one."""
        if item.info_hash:
            self.watch_hashes.add(item.info_hash)
        else:
            since = when - 2
            self.watch_since = since if self.watch_since is None else min(self.watch_since, since)
        self.set_watch_count(max(self.watch_count, len(self.watch_hashes) + len(self.watch_jobs)))

    def set_watch_count(self, count: int) -> None:
        self.watch_count = count
        tab = self.query_one("#tab-watching", Tab)
        tab.label = f"Watching {count}" if count else "Watching"
