"""The desk theme: a library circulation desk, in a light and a dark edition.

The palette comes from the web desk's direction contract: a bookcloth-green desk bar over
a cool grey-green ground, white work surfaces with hairline rules, stamp-violet ink for
what qbfeed did, slate for what qBittorrent already had and red for what failed.
Categories wear catalog-card tints.
"""

from __future__ import annotations

import os
import subprocess
import sys
import zlib
from collections.abc import Mapping

from textual.theme import Theme

LIGHT_NAME = "qbfeed-desk"
DARK_NAME = "qbfeed-desk-dark"

LIGHT: dict[str, str] = {
    "desk": "#1f4d3f",  # the desk bar, primary buttons
    "desk-ink": "#d4e6dd",  # text on the desk bar
    "desk-hi": "#e8d98a",  # the active tab's rule
    "go": "#1f4d3f",  # green ink on paper: ticks, keys, outlines
    "ground": "#eef2ef",
    "paper": "#ffffff",
    "head": "#f6f8f7",  # table headings, the add bar
    "ink": "#1c2321",
    "muted": "#56645e",
    "off": "#8a9691",  # unticked rows
    "line": "#d3dcd7",  # hairline rules
    "field": "#b9c6bf",  # field borders
    "focus": "#e4dcf3",  # the row under the cursor
    "stamp": "#5b3fa0",
    "keep": "#3f4d47",  # exists
    "fail": "#b3261e",
    "warn": "#8a5a00",
    "budget": "#2f7a5d",
    "track": "#dfe6e2",
    "ramp": "#9fb5aa",
    "ok": "#86d6a2",  # the connection dot on the desk bar
    "tag": "#e9eeeb",
    "tint-ink": "#1c2321",
    "tint-salmon": "#f2c9b8",
    "tint-blue": "#cfe0ea",
    "tint-green": "#d4e6dd",
    "tint-yellow": "#efe2a2",
    "tint-grey": "#e4e8e5",
}

DARK: dict[str, str] = {
    "desk": "#1f4d3f",
    "desk-ink": "#b7d3c5",
    "desk-hi": "#e8d98a",
    "go": "#86d6a2",
    "ground": "#101614",
    "paper": "#18201d",
    "head": "#1d2622",
    "ink": "#e2eae6",
    "muted": "#9aaba3",
    "off": "#6f7e77",
    "line": "#2c3733",
    "field": "#3e4c46",
    "focus": "#272138",
    "stamp": "#b9a5ee",
    "keep": "#a9b8b1",
    "fail": "#ff8f84",
    "warn": "#e2b65e",
    "budget": "#5cc493",
    "track": "#2a3430",
    "ramp": "#5e7a6d",
    "ok": "#86d6a2",
    "tag": "#25302c",
    "tint-ink": "#e2eae6",
    "tint-salmon": "#5c3a2f",
    "tint-blue": "#2b4352",
    "tint-green": "#284638",
    "tint-yellow": "#4f4724",
    "tint-grey": "#333d39",
}

TINTS = ("tint-salmon", "tint-blue", "tint-green", "tint-yellow", "tint-grey")


def palette(dark: bool) -> Mapping[str, str]:
    return DARK if dark else LIGHT


def tint_for(category: str) -> str:
    """The catalog-card tint a category wears; the same name always gets the same tint."""
    return TINTS[zlib.crc32(category.encode("utf-8")) % len(TINTS)]


def _theme(name: str, p: Mapping[str, str], dark: bool) -> Theme:
    return Theme(
        name=name,
        primary=p["desk"],
        secondary=p["budget"],
        accent=p["stamp"],
        foreground=p["ink"],
        background=p["ground"],
        surface=p["paper"],
        panel=p["head"],
        error=p["fail"],
        success=p["budget"],
        warning=p["warn"],
        dark=dark,
        variables={
            **dict(p),
            "border": p["go"],
            "border-blurred": p["field"],
            "block-cursor-background": p["focus"],
            "block-cursor-foreground": p["ink"],
            "block-cursor-text-style": "none",
            "block-cursor-blurred-background": p["focus"],
            "block-cursor-blurred-foreground": p["ink"],
            "block-cursor-blurred-text-style": "none",
            "block-hover-background": p["focus"],
            "input-selection-background": f"{p['stamp']} 30%",
            "input-cursor-background": p["ink"],
            "input-cursor-foreground": p["paper"],
            "footer-background": p["paper"],
            "footer-foreground": p["ink"],
            "footer-key-foreground": p["go"],
            "footer-description-foreground": p["muted"],
            "scrollbar": p["field"],
            "scrollbar-hover": p["muted"],
            "scrollbar-active": p["go"],
            "scrollbar-background": p["head"],
            "scrollbar-background-hover": p["head"],
            "scrollbar-background-active": p["head"],
            "scrollbar-corner-color": p["head"],
            "button-focus-text-style": "bold underline",
        },
    )


LIGHT_THEME = _theme(LIGHT_NAME, LIGHT, dark=False)
DARK_THEME = _theme(DARK_NAME, DARK, dark=True)


def prefers_dark(env: Mapping[str, str] | None = None) -> bool:
    """Follow the person's choice, then the terminal's colours, then the OS appearance.

    ``QBFEED_THEME=light|dark`` decides outright. Otherwise ``COLORFGBG`` (set by many
    terminals, e.g. ``15;0`` for light text on black) says whether the background is dark;
    on macOS the system appearance is asked. Light is the default.
    """
    env = os.environ if env is None else env
    choice = env.get("QBFEED_THEME", "").strip().lower()
    if choice in ("light", "dark"):
        return choice == "dark"
    fgbg = env.get("COLORFGBG", "")
    if fgbg:
        try:
            background = int(fgbg.split(";")[-1])
        except ValueError:
            background = -1
        if background >= 0:
            return background in (0, 1, 2, 3, 4, 5, 6, 8)
    if sys.platform == "darwin":
        try:
            done = subprocess.run(
                ["defaults", "read", "-g", "AppleInterfaceStyle"],
                capture_output=True,
                text=True,
                timeout=1,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            return False
        return done.stdout.strip().lower() == "dark"
    return False
