"""Marks on the desk: date stamps, size ramps, catalog cards, the budget bar.

Each mark is Rich text, so tables can hold it. Every mark says what it means in a word
or a shape as well as in colour, so it still reads with ``NO_COLOR``.
"""

from __future__ import annotations

import math
import os
import time
from collections.abc import Iterable, Mapping

from rich.style import Style
from rich.text import Text

from .. import engine
from ..models import Item, format_size, redact_url
from .theme import tint_for

STAMP_WIDTH = 16
SIZE_WIDTH = 9
INCLUDE_WIDTH = 3

# Each state has its own frame, so a stamp reads without colour:
# (top-left, top rule, top-right, bottom-left, bottom rule, bottom-right, ink)
FRAMES: dict[str, tuple[str, str, str, str, str, str, str]] = {
    "would_add": ("╭", "╌", "╮", "╰", "╌", "╯", "stamp"),  # dashed
    "added": ("╔", "═", "╗", "╚", "═", "╝", "stamp"),  # double
    "exists": ("┌", "─", "┐", "└", "─", "┘", "keep"),  # solid slate
    "failed": ("┏", "━", "┓", "┗", "━", "┛", "fail"),  # struck red
    "invalid": ("┏", "━", "┓", "┗", "━", "┛", "fail"),
    "queued": ("┌", "─", "─", "│", " ", " ", "stamp"),  # half-frame: top and left only
    "not_sent": ("┌", "┈", "┐", "└", "┈", "┘", "muted"),  # dotted
    "saved": ("╭", "─", "╮", "╰", "─", "╯", "budget"),  # a file qbfeed saved itself
}
NEUTRAL = ("┌", "─", "┐", "└", "─", "┘", "muted")  # any state this desk doesn't know yet
STRUCK = ("failed", "invalid")
SENDABLE = ("would_add", "not_sent", "failed")  # rows that can still be ticked and sent
DONE = ("added", "queued", "exists", "saved")  # final good answers: the row unticks
TORRENT_KINDS = ("magnet", "url", "file")  # what goes to qBittorrent and is watched there
KIND_LABELS = {
    "magnet": "magnet",
    "url": ".torrent link",
    "file": ".torrent file",
    "download": "download link",
}


def label(status: str) -> str:
    """The product's word for a state, from the engine; unknown states read as themselves."""
    return engine.LABELS.get(status) or status.replace("_", " ")


def stamp_date(when: float) -> str:
    """15 DEC 14:02, as a date stamp prints it."""
    return time.strftime("%d %b %H:%M", time.localtime(when)).upper()


def stamp(
    status: str, p: Mapping[str, str], when: float | None = None, inked: bool = False
) -> Text:
    """A two-line rubber stamp: the state's word in the top rule, its date below."""
    tl, top, tr, bl, bottom, br, ink = FRAMES.get(status, NEUTRAL)
    word_text = fit(label(status).upper(), STAMP_WIDTH - 6)
    width = STAMP_WIDTH
    color = p[ink]
    frame = Style(color=p["paper"], bgcolor=color, bold=True) if inked else Style(color=color)
    word = frame + Style(bold=True, strike=status in STRUCK)
    head = f"{tl}{top} "
    tail_len = width - len(head) - len(word_text) - 1 - len(tr)
    text = Text(no_wrap=True, overflow="crop")
    text.append(head, frame)
    text.append(word_text, word)
    text.append(" " + top * max(0, tail_len) + tr, frame)
    text.append("\n")
    if status == "added" and when:
        date = stamp_date(when)
        text.append(f"{bl} ", frame)
        text.append(date, word + Style(strike=False))
        text.append(" " + bottom * max(0, width - len(date) - 4) + br, frame)
    else:
        text.append(bl + bottom * (width - 2) + br, frame)
    return text


def stamp_line(status: str, when: float | None = None) -> str:
    """The stamp's words on one line: ADDED · 15 DEC 14:02."""
    word = label(status).upper()
    return f"{word} · {stamp_date(when)}" if status == "added" and when else word


def ramp_length(size: int | None, longest: int = 8) -> int:
    """A logarithmic ramp: 1 cell at 1 MiB or less, ``longest`` at 1 TiB."""
    if not size or size <= 0:
        return 0
    share = (math.log2(size) - 20) / 20
    return 1 + round(min(1.0, max(0.0, share)) * (longest - 1))


def size_cell(size: int | None, p: Mapping[str, str], dim: bool = False) -> Text:
    if not size:
        return Text("—\n", style=p["off"], justify="right", no_wrap=True)
    text = Text(justify="right", no_wrap=True)
    text.append(format_size(size), p["off"] if dim else p["ink"])
    text.append("\n" + "━" * ramp_length(size), p["ramp"])
    return text


def kind_label(item: Item) -> str:
    return KIND_LABELS.get(item.kind, item.kind)


def source_line(item: Item) -> str:
    """How the torrent was given and where in the input: magnet · $.torrents[0]."""
    origin = item.origin
    if item.kind == "file" and origin and os.sep in origin:
        origin = os.path.basename(origin)
    if item.kind == "file" and origin == os.path.basename(item.source):
        return kind_label(item)
    return f"{kind_label(item)} · {origin}" if origin else kind_label(item)


def shown_source(item: Item) -> str:
    """The source with any passkey hidden."""
    if item.kind not in ("magnet", "file"):  # links of any kind may carry passkeys
        return redact_url(item.source)
    if item.kind == "file":
        return os.path.basename(item.source)
    return item.source.split("&tr=", 1)[0]


def fit(text: str, width: int) -> str:
    if width <= 0:
        return ""
    return text if len(text) <= width else text[: max(0, width - 1)] + "…"


def torrent_cell(
    name: str,
    second: str,
    width: int,
    p: Mapping[str, str],
    *,
    dim: bool,
    problem: bool,
    swatch: str | None = None,
    tone: str = "",
) -> Text:
    """The name over its source line (or its reason, or its progress).

    ``swatch`` is a category whose tint is shown as a two-cell mark beside the name, for
    windows too narrow for the category column.
    """
    text = Text(no_wrap=True, overflow="ellipsis")
    if swatch is not None:
        text.append("  ", Style(bgcolor=p[tint_for(swatch)]) if swatch else "")
        text.append(" ")
        width -= 3
    text.append(fit(name, width), Style(color=p["off"] if dim else p["ink"], bold=not dim))
    text.append("\n" + ("   " if swatch is not None else ""))
    color = p["fail"] if problem else p[tone] if tone else p["muted"]
    text.append(fit(second, width), color)
    return text


def category_chip(category: str | None, p: Mapping[str, str], width: int) -> Text:
    text = Text(no_wrap=True)
    if not category:
        text.append(fit("no category", width), p["off"])
        return text
    shown = fit(category, width - 2)
    text.append(f" {shown} ", Style(color=p["tint-ink"], bgcolor=p[tint_for(category)]))
    return text


def filed_cell(item: Item, p: Mapping[str, str], width: int, folder: str = "") -> Text:
    """Category on its card, tags below it; for a file, the folder it goes to."""
    if item.kind == "download":
        return Text(fit(f"to {folder}", width) + "\n", p["muted"], no_wrap=True)
    text = category_chip(item.meta.category, p, width)
    tags = ", ".join(item.meta.tags)
    text.append("\n" + fit(tags, width), p["muted"])
    return text


def include_cell(
    status: str, include: bool, sending: bool, p: Mapping[str, str], cursor: bool = False
) -> Text:
    """The tick box. Under the cursor it is inverted, so the cursor reads without colour."""
    if sending:
        glyph, style = " ▸ ", Style(color=p["stamp"], bold=True)
    elif status not in SENDABLE:
        glyph, style = " – ", Style(color=p["off"])
    elif include:
        glyph, style = "[x]", Style(color=p["go"], bold=True)
    else:
        glyph, style = "[ ]", Style(color=p["muted"])
    if cursor:
        style = Style(color=p["paper"], bgcolor=p["go"], bold=True, reverse=False)
    return Text.assemble((glyph, style), "\n")


def plural(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


def budget(
    selected: Iterable[Item],
    free: int | None,
    where: str,
    p: Mapping[str, str],
    width: int,
    words_width: int = 200,
    noun: str = "",
) -> tuple[Text, Text]:
    """What is selected against the free space it will land on, as words and a bar.

    The bar warns at 90 % of the free space, turns red past it, and always ends with what
    is left after adding. Unknown sizes are counted in words, never guessed. ``where`` (the
    path) is left out of the words before anything else would be cut.
    """
    chosen = list(selected)
    known = sum(i.size or 0 for i in chosen)
    unknown = sum(1 for i in chosen if not i.size)
    words = Text(no_wrap=True, overflow="ellipsis")
    if noun:
        words.append(f"{noun}: ", p["muted"])
    words.append(f"{len(chosen)} selected", Style(bold=True))
    if known:
        words.append(f" · {format_size(known)}")
        if unknown:
            words.append(f" + {unknown} of unknown size")
    elif unknown:
        words.append(" · size unknown" if unknown == 1 else " · sizes unknown", p["muted"])
    bar = Text(no_wrap=True)
    if free is None:
        words.append(" · free space unknown", p["muted"])
        bar.append("┄" * width, p["field"])
        return words, bar
    share = known / free if free else (1.0 if known else 0.0)
    left = free - known
    if share > 1:
        tone = "fail"
        words.append(f" · {format_size(-left)} more than the ", p["fail"])
        words.append(f"{format_size(free)} free", Style(color=p["fail"], bold=True))
        tail = f" {format_size(-left)} over"
    else:
        tone = "warn" if share >= 0.9 else "budget"
        if tone == "warn":
            words.append(f" · leaves only {format_size(left)} free", Style(color=p["warn"]))
        else:
            free_words = f" · {format_size(free)} free"
            on = f" on {where}" if where else ""
            if len(words.plain) + len(free_words) + len(on) > words_width:
                on = ""
            words.append(free_words + on, p["muted"])
        tail = f" leaves {format_size(left)}"
    room = max(1, width - len(tail))
    filled = 0 if not known else max(1, min(room, round(share * room)))
    bar.append("━" * filled, Style(color=p[tone], bold=True))
    bar.append("─" * (room - filled), p["field"] if tone == "budget" else p[tone])
    bar.append(tail[: max(0, width - room)], p["muted"] if tone == "budget" else p[tone])
    return words, bar


# -- watching ----------------------------------------------------------------

STATE_WORDS = {
    "error": "error",
    "missingFiles": "missing files",
    "uploading": "seeding",
    "stalledUP": "seeding",
    "forcedUP": "seeding (forced)",
    "queuedUP": "complete, waiting",
    "pausedUP": "complete, stopped",
    "stoppedUP": "complete, stopped",
    "checkingUP": "checking",
    "checkingDL": "checking",
    "checkingResumeData": "checking",
    "allocating": "allocating space",
    "downloading": "downloading",
    "forcedDL": "downloading (forced)",
    "metaDL": "getting metadata",
    "forcedMetaDL": "getting metadata",
    "pausedDL": "stopped",
    "stoppedDL": "stopped",
    "queuedDL": "waiting in queue",
    "stalledDL": "stalled",
    "moving": "moving",
}


def state_word(state: str) -> str:
    return STATE_WORDS.get(state, state or "unknown")


def progress_bar(fraction: float, width: int, p: Mapping[str, str]) -> Text:
    fraction = min(1.0, max(0.0, fraction))
    filled = round(fraction * width)
    text = Text(no_wrap=True)
    text.append("━" * filled, Style(color=p["budget"], bold=True))
    text.append("─" * (width - filled), p["field"])
    text.append(f" {math.floor(fraction * 100):3d}%", p["ink"])
    return text


RAMP_GLYPHS = "▁▂▃▄▅▆▇█"


def ramp_glyph(size: int | None) -> str:
    """The size ramp as one cell, for one-line rows."""
    length = ramp_length(size)
    return RAMP_GLYPHS[length - 1] if length else " "


def done_of(done: int | None, total: int | None) -> str:
    """41 / 276 MiB while it runs; 276 MiB when it is complete."""
    if not total:
        return format_size(done) if done else "—"
    shown = format_size(total)
    if done is None or done >= total:
        return shown
    unit = shown.split()[-1]
    scale = {"B": 1, "KiB": 1024, "MiB": 1024**2, "GiB": 1024**3, "TiB": 1024**4}[unit]
    value = done / scale
    number = f"{value:.0f}" if value >= 10 or value == 0 else f"{value:.1f}"
    return f"{number} / {shown}"


def job_line(job: object) -> str:
    """downloading 45% · 120 MiB of 266 MiB, for a file qbfeed is saving itself."""
    state = getattr(job, "state", "")
    received = int(getattr(job, "received", 0) or 0)
    total = getattr(job, "total", None)
    if state == "queued":
        return "waiting for a free download slot"
    if state != "downloading":
        return label(state)
    if total:
        share = received * 100 // total
        return f"downloading {share}% · {format_size(received)} of {format_size(total)}"
    return f"downloading · {format_size(received)}" if received else "downloading"


def done_stamp(when: float | None) -> str:
    """DONE · 15 DEC 14:40, in the stamp vocabulary."""
    return f"DONE · {stamp_date(when)}" if when else "DONE"


def speed(value: object) -> str:
    rate = int(value) if isinstance(value, (int, float)) else 0
    return f"{format_size(rate)}/s" if rate > 0 else "—"


def eta(value: object) -> str:
    seconds = int(value) if isinstance(value, (int, float)) else -1
    if seconds < 0 or seconds >= 8640000:  # qBittorrent's "infinite"
        return "—"
    if seconds < 60:
        return f"{seconds}s"
    minutes, seconds = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes}m {seconds:02d}s"
    hours, minutes = divmod(minutes, 60)
    if hours < 48:
        return f"{hours}h {minutes:02d}m"
    return f"{hours // 24}d {hours % 24}h"


def when_text(ts: float | None, now: float | None = None) -> str:
    """today 14:02, yesterday 09:10, 12 Dec 14:02, 12 Dec 2025."""
    if not ts:
        return "unknown time"
    now = time.time() if now is None else now
    day = time.localtime(ts)
    today = time.localtime(now)
    clock = time.strftime("%H:%M", day)
    if day[:3] == today[:3]:
        return f"today {clock}"
    if time.localtime(now - 86400)[:3] == day[:3]:
        return f"yesterday {clock}"
    if day.tm_year == today.tm_year:
        return time.strftime("%d %b ", day).lstrip("0") + clock
    return time.strftime("%d %b %Y", day).lstrip("0")


def counts_text(results: Iterable[Mapping[str, object]]) -> str:
    counts: dict[str, int] = {}
    for result in results:
        status = str(result.get("status") or "")
        if status:
            counts[status] = counts.get(status, 0) + 1
    known = [s for s in engine.STATES if s in counts]
    order = [s for s in ("added", "saved", "queued", "exists") if s in counts]
    order += [s for s in known if s not in order] + [s for s in counts if s not in known]
    return " · ".join(f"{label(s)} {counts[s]}" for s in order) or "nothing"
