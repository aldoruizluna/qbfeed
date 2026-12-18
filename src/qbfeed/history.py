"""A local history of batches: what was given, what was added, what failed.

One JSON object per line in ``$XDG_STATE_HOME/qbfeed/history.jsonl`` (by default
``~/.local/state/qbfeed/history.jsonl``), readable only by its owner. Sources are kept in
full so a batch can be sent again; they may hold tracker passkeys, which is why the file
is private and why every surface can forget it.
"""

from __future__ import annotations

import json
import os
import secrets
import time
from pathlib import Path
from typing import Any

from .config import state_dir

MAX_TEXT = 64 * 1024  # of each batch's input text
MAX_BATCHES = 500


def history_path() -> Path:
    return state_dir() / "history.jsonl"


def new_batch(surface: str, labels: list[str], text: str | None) -> dict[str, Any]:
    return {
        "id": secrets.token_hex(6),
        "started": time.time(),
        "finished": None,
        "surface": surface,
        "inputs": labels,
        "text": (text or "")[:MAX_TEXT] or None,
        "results": [],
    }


def result_record(item: Any, status: str, detail: str = "") -> dict[str, Any]:
    """The history form of one torrent's result (``item`` is a models.Item)."""
    return {
        "status": status,
        "name": item.rename or item.name,
        "display_name": item.display_name(),
        "kind": item.kind,
        "source": item.source if item.kind != "file" else os.path.basename(item.source),
        "info_hash": item.info_hash,
        "size": item.size,
        "category": item.meta.category,
        "tags": list(item.meta.tags),
        "save_path": item.meta.save_path,
        "paused": item.meta.paused,
        "detail": detail,
    }


def record(batch: dict[str, Any]) -> None:
    """Append a finished batch."""
    path = history_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    batch = dict(batch, finished=batch.get("finished") or time.time())
    line = json.dumps(batch, ensure_ascii=False) + "\n"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as handle:
        handle.write(line)
    if len(_read_lines()) > MAX_BATCHES:
        _write(load(limit=MAX_BATCHES)[::-1])


def _read_lines() -> list[str]:
    try:
        return history_path().read_text(encoding="utf-8").splitlines()
    except OSError:
        return []


def load(limit: int = 200) -> list[dict[str, Any]]:
    """Batches, newest first. Lines that cannot be read are skipped."""
    batches = []
    for line in _read_lines():
        try:
            batch = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(batch, dict) and "id" in batch:
            batches.append(batch)
    batches.sort(key=lambda b: b.get("started") or 0, reverse=True)
    return batches[:limit]


def get(batch_id: str) -> dict[str, Any] | None:
    return next((b for b in load(limit=MAX_BATCHES) if b.get("id") == batch_id), None)


def _write(batches_oldest_first: list[dict[str, Any]]) -> None:
    path = history_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        for batch in batches_oldest_first:
            handle.write(json.dumps(batch, ensure_ascii=False) + "\n")
    os.replace(tmp, path)


def delete(batch_id: str) -> bool:
    batches = load(limit=MAX_BATCHES)
    kept = [b for b in batches if b.get("id") != batch_id]
    if len(kept) == len(batches):
        return False
    _write(kept[::-1])
    return True


def clear() -> None:
    try:
        history_path().unlink()
    except FileNotFoundError:
        pass
