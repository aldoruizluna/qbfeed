"""What the desk knows about qBittorrent and about this session."""

from __future__ import annotations

from dataclasses import dataclass, field, replace

from ..client import QBittorrentError
from ..downloads import Job
from ..engine import Connection
from ..models import Item


@dataclass
class Link:
    """The connection to qBittorrent, and what it said when asked."""

    connection: Connection | None = None
    error: QBittorrentError | None = None
    connecting: bool = False
    categories: dict[str, str] = field(default_factory=dict)
    tags: list[str] = field(default_factory=list)
    free: int | None = None
    save_path: str = ""
    checked_at: float | None = None

    @property
    def version(self) -> str:
        return self.connection.version.lstrip("vV") if self.connection else ""


@dataclass
class Row:
    """One torrent on the found list."""

    key: str
    found: Item  # as the input gave it, before the "for all" options
    item: Item  # what will be sent
    status: str = "would_add"
    detail: str = ""
    include: bool = True
    edited: bool = False
    sending: bool = False
    stamped: float | None = None
    inked: bool = False
    job: Job | None = None  # a file link's download, while and after it runs

    def edit(self, item: Item) -> None:
        self.item = item
        self.edited = True

    def copy(self) -> Row:
        return replace(self)
