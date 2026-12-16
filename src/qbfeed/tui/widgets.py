"""Small widgets the desk is built from."""

from __future__ import annotations

import os
import shlex
from urllib.parse import unquote, urlsplit

from textual import events
from textual.binding import Binding
from textual.content import Content
from textual.message import Message
from textual.suggester import Suggester
from textual.widgets import Checkbox, DataTable, TextArea


class DeskTable(DataTable):
    """A row-cursor table that moves with j/k as well as the arrows."""

    BINDINGS = [
        Binding("j", "cursor_down", "Down", show=False),
        Binding("k", "cursor_up", "Up", show=False),
    ]

    def __init__(self, **kwargs) -> None:
        kwargs.setdefault("cursor_type", "row")
        kwargs.setdefault("zebra_stripes", False)
        # Stamps, tints and dimmed rows keep their own colours under the cursor.
        kwargs.setdefault("cursor_foreground_priority", "renderable")
        kwargs.setdefault("cursor_background_priority", "renderable")
        super().__init__(**kwargs)

    @property
    def cursor_key(self) -> str | None:
        if not self.row_count:
            return None
        try:
            return self.coordinate_to_cell_key(self.cursor_coordinate).row_key.value
        except Exception:  # the cursor sits past the rows while the table is rebuilt
            return None

    def move_to_key(self, key: str | None) -> None:
        if key is None:
            return
        try:
            index = self.get_row_index(key)
        except Exception:
            return
        self.move_cursor(row=index, animate=False)


class FoundTable(DeskTable):
    """The found list: space ticks a row, a selects every new one, e or Enter edits."""

    BINDINGS = [
        Binding("space", "toggle_row", "Tick"),
        Binding("a", "select_new", "All new"),
        Binding("e,enter", "edit_row", "Edit"),
    ]

    class Toggle(Message):
        def __init__(self, key: str) -> None:
            super().__init__()
            self.key = key

    class SelectNew(Message):
        pass

    class Edit(Message):
        def __init__(self, key: str) -> None:
            super().__init__()
            self.key = key

    def action_toggle_row(self) -> None:
        if self.cursor_key:
            self.post_message(self.Toggle(self.cursor_key))

    def action_select_new(self) -> None:
        self.post_message(self.SelectNew())

    def action_edit_row(self) -> None:
        if self.cursor_key:
            self.post_message(self.Edit(self.cursor_key))

    def on_click(self, event: events.Click) -> None:
        """A click on the tick box ticks; a double click edits."""
        hover = self.hover_coordinate
        if hover.row < 0 or hover.row >= self.row_count:
            return
        try:
            key = self.coordinate_to_cell_key(hover).row_key.value
        except Exception:
            return
        if key is None:
            return
        if event.chain >= 2:
            self.post_message(self.Edit(key))
        elif hover.column == 0:
            self.post_message(self.Toggle(key))


class DeskCheck(Checkbox):
    """A checkbox that shows its state as [x] or [ ], not only as a colour."""

    @property
    def _button(self) -> Content:
        style = self.get_visual_style("toggle--button")
        return Content.styled("[x]" if self.value else "[ ]", style)


class TagSuggester(Suggester):
    """Completes the last of comma-separated tags from qBittorrent's tags."""

    def __init__(self, tags: list[str]) -> None:
        super().__init__(use_cache=False, case_sensitive=True)
        self.tags = tags

    async def get_suggestion(self, value: str) -> str | None:
        head, _, last = value.rpartition(",")
        typed = last.lstrip()
        if not typed:
            return None
        used = {t.strip().lower() for t in head.split(",")}
        for tag in self.tags:
            if tag.lower().startswith(typed.lower()) and tag.lower() not in used:
                return value + tag[len(typed) :]
        return None


def dropped_paths(text: str) -> list[str] | None:
    """The files a terminal pasted when they were dropped on it, or None.

    Dropping files on a terminal pastes their paths: with backslash-escaped spaces, in
    quotes, or as file:// URLs, several separated by spaces or newlines. Only text that is
    nothing but paths to existing files counts; anything else is ordinary pasted text.
    """
    text = text.strip()
    if not text:
        return None
    try:
        tokens = shlex.split(text, posix=True)
    except ValueError:
        return None
    paths = []
    for token in tokens:
        if token.lower().startswith("file://"):
            token = unquote(urlsplit(token).path)
        token = os.path.expanduser(token)
        if not os.path.isfile(token):
            return None
        paths.append(os.path.abspath(token))
    return paths or None


class PasteArea(TextArea):
    """The paste area. Files dropped on the terminal are read as files, not as their paths."""

    class FilesDropped(Message):
        def __init__(self, paths: list[str]) -> None:
            super().__init__()
            self.paths = paths

    async def _on_paste(self, event: events.Paste) -> None:
        paths = dropped_paths(event.text)
        if paths is None:
            return  # ordinary text: TextArea's own paste handler runs next and inserts it
        event.prevent_default()
        event.stop()
        self.post_message(self.FilesDropped(paths))
