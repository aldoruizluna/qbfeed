"""``qbfeed tui``: the terminal desk. Needs Textual (``pip install 'qbfeed[tui]'``)."""

from __future__ import annotations

import argparse
import os
import sys

from .. import config
from ..engine import InputError, Source, source_from_bytes
from .app import DeskApp
from .theme import prefers_dark

EXIT_OK, EXIT_USAGE = 0, 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="qbfeed tui",
        description="Paste anything, see every torrent in it, and add the ones you choose "
        "to qBittorrent, in a terminal.",
        epilog="Settings come from flags, then QBT_URL / QBT_USERNAME / QBT_PASSWORD, then "
        "the config file. QBFEED_THEME=light or dark picks the theme.",
    )
    parser.add_argument("inputs", nargs="*", metavar="FILE", help="files to read on start")
    parser.add_argument("--url", help="qBittorrent Web UI address (default http://localhost:8080)")
    parser.add_argument("--username", help="Web UI user; leave out for the localhost bypass")
    parser.add_argument("--config", metavar="PATH", help="config file to read")
    parser.add_argument("--timeout", type=float, metavar="SECONDS", help="network timeout")
    parser.add_argument(
        "--download-dir",
        metavar="DIR",
        help="where file links (.iso, .zip…) are saved; default ~/Downloads",
    )
    parser.add_argument(
        "--no-downloads",
        action="store_true",
        help="list only torrents; plain file links are ignored",
    )
    return parser


def read_inputs(paths: list[str]) -> tuple[str, list[Source]]:
    """Text files become pasted text, so they can be read and edited; .torrent files stay files."""
    texts: list[str] = []
    files: list[Source] = []
    for path in paths:
        if path == "-":
            raise InputError("qbfeed tui reads files, not standard input; paste into it instead")
        full = os.path.abspath(os.path.expanduser(path))
        try:
            with open(full, "rb") as handle:
                data = handle.read(16 * 1024 * 1024 + 1)
        except OSError as exc:
            raise InputError(f"cannot read {path}: {exc.strerror}") from exc
        source = source_from_bytes(path, data, full, os.path.dirname(full))
        if source.data is not None:
            files.append(source)
        else:
            texts.append(source.text or "")
    return "\n\n".join(t.strip("\n") for t in texts), files


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        settings = config.load(
            args.config,
            url=args.url,
            username=args.username,
            timeout=args.timeout,
            download_dir=args.download_dir,
        )
        text, files = read_inputs(args.inputs)
    except (config.ConfigError, InputError) as exc:
        print(f"qbfeed tui: error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    app = DeskApp(settings, files, text, dark=prefers_dark(), downloads=not args.no_downloads)
    app.run()
    return app.return_code or EXIT_OK


__all__ = ["DeskApp", "main"]
