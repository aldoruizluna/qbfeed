"""The Settings tab: which qBittorrent this desk talks to, and how to change that."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

from rich.console import Group
from rich.style import Style
from rich.table import Table
from rich.text import Text
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Button, Static

from .. import history
from ..config import default_config_path, short_path
from ..models import format_size

if TYPE_CHECKING:
    from .app import DeskApp


def how_to_change(config_name: str, label_style: Style) -> Group:
    intro = Text(
        "qbfeed reads these when it starts. A flag wins over an environment variable, "
        "which wins over the config file. Quit and start qbfeed tui again after a change."
    )
    example = Text(
        'url = "http://localhost:8080"\n'
        'username = "admin"     # or leave it out\n'
        'password_command = "pass show qbittorrent"\n'
        "\n"
        "[defaults]\n"
        'category = "linux"\n'
        'tags = ["inbox"]\n'
        'save_path = "/data/downloads"\n'
        "paused = false\n"
        "\n"
        "[downloads]\n"
        'dir = "~/Downloads"     # where file links are saved',
        style=Style(dim=True),
    )
    ways = Table.grid(padding=(0, 2))
    ways.add_column(style=label_style, no_wrap=True)
    ways.add_column()
    ways.add_row("Config file", Text.assemble(config_name, "\n", example))
    ways.add_row(
        "Environment",
        "QBT_URL, QBT_USERNAME, QBT_PASSWORD, QBFEED_CONFIG, QBFEED_DOWNLOAD_DIR",
    )
    ways.add_row(
        "Flags",
        "--url, --username, --config, --timeout, --download-dir, --no-downloads "
        "(qbfeed tui --help)",
    )
    ways.add_row("Theme", "QBFEED_THEME=light or dark; ctrl+t switches for this session")
    note = Text(
        "The password comes from QBT_PASSWORD or password_command. "
        "It is never shown here, and the desk never asks for it."
    )
    return Group(intro, Text(""), ways, Text(""), note)


class SettingsPane(VerticalScroll):
    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.test_note: Text | None = None

    @property
    def desk(self) -> DeskApp:
        return self.app  # type: ignore[return-value]

    def compose(self) -> ComposeResult:
        with Horizontal(id="settings-desk"):
            with Vertical(id="conn-card", classes="card"):
                yield Static("Connection", classes="h2")
                yield Static(id="conn-facts")
                with Horizontal(classes="actions"):
                    yield Button("Test connection", id="test", classes="outline", flat=True)
                    yield Static(id="test-note", classes="grow")
            with Vertical(id="help-card", classes="card"):
                yield Static("Changing these", classes="h2")
                yield Static(id="help")

    def on_mount(self) -> None:
        self.refresh_facts()

    def shown(self) -> None:
        self.refresh_facts()
        self.query_one("#test", Button).focus()

    def hidden(self) -> None:
        pass

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "test":
            event.stop()
            self.test_note = Text("Testing…", style=self.desk.palette["muted"])
            self.refresh_facts()
            self.desk.action_reconnect()

    def on_link(self) -> None:
        link, p = self.desk.link, self.desk.palette
        clock = time.strftime("%H:%M:%S")
        if link.connecting:
            return
        if link.connection:
            self.test_note = Text(f"Connected at {clock}", style=p["go"])
        elif link.error is not None:
            self.test_note = Text(f"Not connected at {clock}: {link.error.short}", style=p["fail"])
        self.refresh_facts()

    def refresh_facts(self) -> None:
        if not self.is_mounted:
            return
        settings, link, p = self.desk.settings, self.desk.link, self.desk.palette
        facts = Table.grid(padding=(0, 2))
        facts.add_column(style=Style(color=p["muted"]), no_wrap=True)
        facts.add_column()
        if link.connection:
            version = f"{link.version} · WebAPI {link.connection.webapi}"
        elif link.connecting:
            version = Text("connecting…", style=p["muted"])
        else:
            short = link.error.short if link.error else "not connected"
            version = Text(f"not connected: {short}", style=p["fail"])
        facts.add_row("qBittorrent", version)
        facts.add_row("URL", settings.url)
        facts.add_row(
            "User", settings.username or Text("no login (localhost bypass)", style=p["muted"])
        )
        config_name = settings.config_name()
        if settings.config_path is None:
            path, _chosen_by = default_config_path()
            config_name = short_path(path) + " (not created yet)"
        facts.add_row("Config file", config_name)
        facts.add_row("Timeout", f"{settings.timeout:g} s")
        defaults = settings.defaults
        parts = []
        if defaults.category:
            parts.append(f"category {defaults.category}")
        if defaults.tags:
            parts.append("tags " + ", ".join(defaults.tags))
        if defaults.save_path:
            parts.append(f"save path {defaults.save_path}")
        if defaults.paused is not None:
            parts.append("paused" if defaults.paused else "started")
        facts.add_row("Defaults", " · ".join(parts) or Text("none", style=p["muted"]))
        if link.connection:
            free = format_size(link.free) if link.free is not None else "unknown"
            facts.add_row("Save path", link.save_path or "unknown")
            facts.add_row("Free space", f"{free} on qBittorrent's save path")
            facts.add_row("Categories", ", ".join(link.categories) or "none")
            facts.add_row("Tags", ", ".join(link.tags) or "none")
        if self.desk.downloads_enabled:
            free_here = self.desk.download_free()
            room = f" · {format_size(free_here)} free" if free_here is not None else ""
            facts.add_row("Files go to", f"{self.desk.download_folder}{room}")
        else:
            facts.add_row("Files go to", Text("file links are off (--no-downloads)", p["muted"]))
        facts.add_row("History", short_path(history.history_path()))
        theme = "dark" if self.app.current_theme.dark else "light"
        facts.add_row("Theme", f"{theme} · ctrl+t switches")
        for warning in settings.warnings:
            facts.add_row("Warning", Text(warning, style=p["warn"]))
        self.query_one("#conn-facts", Static).update(facts)
        label_style = Style(color=p["muted"])
        self.query_one("#help", Static).update(how_to_change(settings.config_name(), label_style))
        self.query_one("#test-note", Static).update(self.test_note or "")

    def rerender(self) -> None:
        self.refresh_facts()
