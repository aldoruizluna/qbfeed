"""Modal cards: edit one torrent, confirm clearing the history."""

from __future__ import annotations

from dataclasses import dataclass

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Label, Select, Static
from textual.widgets._select import SelectCurrent

from ..models import Item, Meta
from .marks import fit, kind_label
from .theme import tint_for
from .widgets import TagSuggester

PAUSED_CHOICES = [
    ("as qBittorrent decides", "default"),
    ("add paused", "yes"),
    ("add started", "no"),
]


@dataclass
class Edit:
    meta: Meta
    rename: str | None


def tags_from(text: str) -> tuple[str, ...]:
    seen: dict[str, None] = {}
    for tag in text.split(","):
        if tag.strip():
            seen.setdefault(tag.strip(), None)
    return tuple(seen)


class EditScreen(ModalScreen[Edit | None]):
    """Category, tags, save path, paused and rename for one torrent."""

    BINDINGS = [
        Binding("escape", "cancel", "Cancel"),
        Binding("ctrl+s", "save", "Save"),
    ]

    def __init__(
        self, item: Item, categories: dict[str, str], tags: list[str], default_save_path: str
    ) -> None:
        super().__init__()
        self.item = item
        self.categories = categories
        self.tags = tags
        self.default_save_path = default_save_path

    def compose(self) -> ComposeResult:
        item, meta = self.item, self.item.meta
        names = list(self.categories)
        if meta.category and meta.category not in names:
            names.append(meta.category)
        options = [("no category", "")] + [(n, n) for n in names]
        paused = {None: "default", True: "yes", False: "no"}[meta.paused]
        with Vertical(id="edit-card", classes="card"):
            yield Static("Edit this torrent", classes="h2")
            yield Static(
                fit(f"{item.name or item.display_name()} · {kind_label(item)}", 64),
                classes="hint",
            )
            with Horizontal(classes="pair"):
                with Vertical():
                    yield Label("Category")
                    yield Select(
                        options, value=meta.category or "", allow_blank=False, id="e-category"
                    )
                with Vertical():
                    yield Label("Paused")
                    yield Select(PAUSED_CHOICES, value=paused, allow_blank=False, id="e-paused")
            yield Label("Tags")
            yield Input(
                ", ".join(meta.tags),
                placeholder="comma-separated, e.g. inbox, linux",
                suggester=TagSuggester(self.tags),
                id="e-tags",
            )
            yield Label("Save path")
            yield Input(meta.save_path or "", placeholder=self._save_hint(), id="e-save")
            yield Label("Rename")
            yield Input(
                item.rename or "",
                placeholder=f"keep: {item.name}" if item.name else "keep qBittorrent's name",
                id="e-rename",
            )
            with Horizontal(classes="actions"):
                yield Static("ctrl+s saves · escape cancels", classes="hint grow")
                yield Button("Cancel", id="e-cancel", classes="quiet", flat=True)
                yield Button("Save", id="e-save-button", classes="primary", flat=True)

    def _save_hint(self) -> str:
        category = self.item.meta.category
        if category and self.categories.get(category):
            return f"category's: {self.categories[category]}"
        if self.default_save_path:
            return f"qBittorrent's: {self.default_save_path}"
        return "qBittorrent's default"

    def on_mount(self) -> None:
        self.query_one("#e-category", Select).focus()
        self._tint()

    def _tint(self) -> None:
        """The category picker wears the chosen category's catalog-card tint."""
        select = self.query_one("#e-category", Select)
        current = select.query_one(SelectCurrent)
        value = select.value
        p = self.app.palette  # type: ignore[attr-defined]
        if isinstance(value, str) and value:
            current.styles.background = p[tint_for(value)]
            current.styles.color = p["tint-ink"]
        else:
            current.styles.background = p["paper"]
            current.styles.color = p["ink"]

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id == "e-category":
            self._tint()
            save = self.query_one("#e-save", Input)
            value = event.value if isinstance(event.value, str) else ""
            path = self.categories.get(value or "", "")
            if path:
                save.placeholder = f"category's: {path}"
            elif self.default_save_path:
                save.placeholder = f"qBittorrent's: {self.default_save_path}"

    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()
        self.action_save()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        if event.button.id == "e-save-button":
            self.action_save()
        else:
            self.action_cancel()

    def action_cancel(self) -> None:
        self.dismiss(None)

    def action_save(self) -> None:
        category = self.query_one("#e-category", Select).value
        paused = self.query_one("#e-paused", Select).value
        save = self.query_one("#e-save", Input).value.strip()
        rename = self.query_one("#e-rename", Input).value.strip()
        meta = Meta(
            category=category if isinstance(category, str) and category else None,
            tags=tags_from(self.query_one("#e-tags", Input).value),
            save_path=save or None,
            paused={"yes": True, "no": False}.get(str(paused)),
        )
        self.dismiss(Edit(meta, rename or None))


class ConfirmScreen(ModalScreen[bool]):
    """A yes/no card whose safe answer has the focus."""

    BINDINGS = [Binding("escape", "answer(False)", "Cancel")]

    def __init__(self, title: str, body: str, yes: str) -> None:
        super().__init__()
        self.title_text = title
        self.body = body
        self.yes = yes

    def compose(self) -> ComposeResult:
        with Vertical(id="confirm-card", classes="card"):
            yield Static(self.title_text, classes="h2")
            yield Static(self.body, classes="body")
            with Horizontal(classes="actions"):
                yield Static("", classes="grow")
                yield Button("Cancel", id="c-no", classes="quiet", flat=True)
                yield Button(self.yes, id="c-yes", classes="danger", flat=True)

    def on_mount(self) -> None:
        self.query_one("#c-no", Button).focus()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        self.dismiss(event.button.id == "c-yes")

    def action_answer(self, value: bool) -> None:
        self.dismiss(value)
