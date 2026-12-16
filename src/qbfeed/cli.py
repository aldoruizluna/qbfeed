"""Command-line interface: read text, find torrents, add them to qBittorrent."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from typing import TextIO

from . import __version__, config
from .bencode import is_torrent
from .client import AuthFailed, ConnectionFailed, QBittorrentClient, QBittorrentError
from .extract import FORMATS, FormatError, Options, dedupe, extract, file_item
from .models import Item, Meta

MAX_INPUT = 16 * 1024 * 1024

EXIT_OK, EXIT_FAILED, EXIT_USAGE, EXIT_CONNECTION = 0, 1, 2, 3


class UsageError(Exception):
    pass


@dataclass
class Result:
    item: Item
    status: str
    detail: str = ""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="qbfeed",
        description=(
            "Find magnet links, .torrent URLs, info hashes and .torrent files in any "
            "block of text (JSON, CSV, RSS, Markdown, HTML, plain text…) and add them "
            "to qBittorrent through its Web UI."
        ),
        epilog=(
            "Password: set QBT_PASSWORD or put password / password_command in "
            "~/.config/qbfeed/config.toml. Exit codes: 0 ok, 1 some torrents failed, "
            "2 usage error or nothing found, 3 cannot reach or log in to qBittorrent."
        ),
    )
    source = parser.add_argument_group("input")
    source.add_argument(
        "inputs",
        nargs="*",
        metavar="INPUT",
        help="files to read ('-' for stdin); .torrent files are uploaded as-is",
    )
    source.add_argument("-c", "--clipboard", action="store_true", help="read the system clipboard")
    source.add_argument(
        "-f",
        "--format",
        choices=FORMATS,
        default="auto",
        help="input format (default: auto-detect)",
    )
    source.add_argument(
        "--any-url", action="store_true", help="treat every http(s) URL as a torrent URL"
    )

    options = parser.add_argument_group("torrent options (defaults; values in the input win)")
    options.add_argument("--category", help="qBittorrent category")
    options.add_argument("--tags", help="comma-separated tags")
    options.add_argument("--save-path", help="download folder (turns off automatic management)")
    options.add_argument("--paused", action="store_true", help="add torrents stopped/paused")

    remote = parser.add_argument_group("qBittorrent")
    remote.add_argument("--url", help="Web UI URL (env QBT_URL, default http://localhost:8080)")
    remote.add_argument("--username", help="Web UI user (env QBT_USERNAME)")
    remote.add_argument("--config", help="config file (env QBFEED_CONFIG)")
    remote.add_argument("--timeout", type=float, help="seconds per request (default 15)")
    remote.add_argument(
        "--no-dedupe",
        action="store_true",
        help="don't ask qBittorrent which torrents it already has",
    )
    remote.add_argument(
        "--check", action="store_true", help="test the connection, print versions and exit"
    )

    output = parser.add_argument_group("output")
    output.add_argument(
        "-n",
        "--dry-run",
        action="store_true",
        help="show what would be added without contacting qBittorrent",
    )
    output.add_argument("--json", action="store_true", help="machine-readable output")
    output.add_argument(
        "-q", "--quiet", action="store_true", help="only print failures and the summary"
    )
    output.add_argument("-V", "--version", action="version", version=f"qbfeed {__version__}")
    return parser


# -- input ------------------------------------------------------------------


def read_clipboard() -> str:
    if sys.platform == "darwin":
        commands = [["pbpaste"]]
    elif sys.platform.startswith("win"):
        commands = [["powershell", "-NoProfile", "-Command", "Get-Clipboard -Raw"]]
    else:
        commands = [
            ["wl-paste", "--no-newline"],
            ["xclip", "-selection", "clipboard", "-o"],
            ["xsel", "--clipboard", "--output"],
        ]
    for command in commands:
        if shutil.which(command[0]):
            done = subprocess.run(command, capture_output=True, check=False, timeout=10)
            if done.returncode == 0:
                return _decode(done.stdout, "clipboard")
    raise UsageError("cannot read the clipboard: no pbpaste, wl-paste, xclip or xsel found")


def _decode(data: bytes, label: str) -> str:
    if len(data) > MAX_INPUT:
        raise UsageError(f"{label} is larger than 16 MiB")
    return data.decode("utf-8-sig", errors="replace")


def _read_stdin(stdin: TextIO) -> str:
    buffer = getattr(stdin, "buffer", None)
    if buffer is not None:
        return _decode(buffer.read(MAX_INPUT + 1), "stdin")
    text = stdin.read(MAX_INPUT + 1)
    if len(text) > MAX_INPUT:
        raise UsageError("stdin is larger than 16 MiB")
    return text


def gather_inputs(
    args: argparse.Namespace, stdin: TextIO
) -> tuple[list[tuple[str, str, str]], list[Item], list[str]]:
    """Return (texts as (label, text, base_dir), torrent-file items, warnings)."""
    texts: list[tuple[str, str, str]] = []
    files: list[Item] = []
    warnings: list[str] = []
    cwd = os.getcwd()
    paths = list(args.inputs)
    if not paths and not args.clipboard:
        if stdin.isatty():
            raise UsageError("no input: pass files, pipe text on stdin, or use --clipboard")
        paths = ["-"]
    for path in paths:
        if path == "-":
            texts.append(("stdin", _read_stdin(stdin), cwd))
            continue
        try:
            with open(os.path.expanduser(path), "rb") as handle:
                data = handle.read(MAX_INPUT + 1)
        except OSError as exc:
            raise UsageError(f"cannot read {path}: {exc.strerror}") from exc
        if is_torrent(data[:MAX_INPUT]):
            item, problems = file_item(os.path.abspath(os.path.expanduser(path)), path)
            warnings += problems
            if item:
                files.append(item)
            continue
        base_dir = os.path.dirname(os.path.abspath(os.path.expanduser(path)))
        texts.append((path, _decode(data, path), base_dir))
    if args.clipboard:
        texts.append(("clipboard", read_clipboard(), cwd))
    return texts, files, warnings


def cli_defaults(args: argparse.Namespace, settings: config.Settings) -> Meta:
    tags = tuple(t.strip() for t in (args.tags or "").split(",") if t.strip())
    flags = Meta(args.category or None, tags, args.save_path or None, True if args.paused else None)
    return settings.defaults.merged(flags)


# -- output -----------------------------------------------------------------

LABELS = {
    "added": "added",
    "queued": "queued",
    "exists": "exists",
    "failed": "failed",
    "would_add": "would add",
}


def _options_text(item: Item) -> str:
    meta = item.meta
    parts = []
    if meta.category:
        parts.append(f"category={meta.category}")
    if meta.tags:
        parts.append("tags=" + ",".join(meta.tags))
    if meta.save_path:
        parts.append(f"save={meta.save_path}")
    if meta.paused:
        parts.append("paused")
    return f"  [{' '.join(parts)}]" if parts else ""


def summarize(results: list[Result]) -> dict[str, int]:
    counts = {key: 0 for key in LABELS}
    for result in results:
        counts[result.status] += 1
    return {key: value for key, value in counts.items() if value}


def print_human(results: list[Result], formats: list[str], quiet: bool, out: TextIO) -> None:
    if not quiet:
        noun = "torrent" if len(results) == 1 else "torrents"
        print(f"Found {len(results)} {noun} ({', '.join(formats)})", file=out)
    for result in results:
        if quiet and result.status != "failed":
            continue
        detail = f"  — {result.detail}" if result.detail else ""
        label = LABELS[result.status]
        print(
            f"  {label:<9} {result.item.display_name()}{_options_text(result.item)}{detail}",
            file=out,
        )
    words = {
        "added": "added",
        "queued": "queued",
        "exists": "already present",
        "failed": "failed",
        "would_add": "would be added",
    }
    summary = ", ".join(f"{n} {words[k]}" for k, n in summarize(results).items())
    print(f"Summary: {summary}", file=out)


def print_json(
    results: list[Result], formats: list[str], warnings: list[str], dry_run: bool, out: TextIO
) -> None:
    payload = {
        "formats": formats,
        "dry_run": dry_run,
        "results": [
            {
                "status": r.status,
                "name": r.item.display_name(),
                "kind": r.item.kind,
                "source": r.item.source,
                "info_hash": r.item.info_hash,
                "category": r.item.meta.category,
                "tags": list(r.item.meta.tags),
                "save_path": r.item.meta.save_path,
                "paused": r.item.meta.paused,
                "origin": r.item.origin,
                "detail": r.detail,
            }
            for r in results
        ],
        "summary": summarize(results),
        "warnings": warnings,
    }
    json.dump(payload, out, indent=2, ensure_ascii=False)
    out.write("\n")


# -- commands ---------------------------------------------------------------


def make_client(settings: config.Settings) -> QBittorrentClient:
    return QBittorrentClient(settings.url, settings.username, settings.password, settings.timeout)


def run_check(settings: config.Settings, as_json: bool, out: TextIO, err: TextIO) -> int:
    client = make_client(settings)
    try:
        client.login()
        version, api = client.app_version(), client.webapi_version()
    except QBittorrentError as exc:
        print(f"qbfeed: {exc}", file=err)
        return EXIT_CONNECTION
    if as_json:
        json.dump({"url": client.base_url, "version": version, "webapi_version": api}, out)
        out.write("\n")
    else:
        print(f"Connected to qBittorrent {version} (WebAPI {api}) at {client.base_url}", file=out)
    return EXIT_OK


def send(
    items: list[Item], settings: config.Settings, dedupe_remote: bool, err: TextIO
) -> tuple[list[Result], bool]:
    """Add ``items``; return the results and whether the connection broke."""
    client = make_client(settings)
    client.login()
    existing: set[str] = set()
    if dedupe_remote:
        try:
            existing = client.existing_hashes([i.info_hash for i in items if i.info_hash])
        except (ConnectionFailed, AuthFailed):
            raise
        except QBittorrentError as exc:
            print(f"qbfeed: warning: could not check for duplicates ({exc})", file=err)
    results: list[Result] = []
    for index, item in enumerate(items):
        if item.info_hash and item.info_hash in existing:
            results.append(Result(item, "exists"))
            continue
        try:
            outcome = client.add(item)
        except (ConnectionFailed, AuthFailed) as exc:
            results += [Result(i, "failed", str(exc)) for i in items[index:]]
            return results, True
        results.append(Result(item, outcome.status, outcome.detail))
    return results, False


def main(
    argv: list[str] | None = None,
    *,
    stdin: TextIO | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    stdin = stdin or sys.stdin
    out = stdout or sys.stdout
    err = stderr or sys.stderr
    args = build_parser().parse_args(argv)
    try:
        settings = config.load(
            args.config, url=args.url, username=args.username, timeout=args.timeout
        )
    except config.ConfigError as exc:
        print(f"qbfeed: {exc}", file=err)
        return EXIT_USAGE
    for warning in settings.warnings:
        print(f"qbfeed: warning: {warning}", file=err)

    if args.check:
        return run_check(settings, args.json, out, err)

    try:
        texts, items, warnings = gather_inputs(args, stdin)
        formats: list[str] = ["torrent file"] if items else []
        for label, text, base_dir in texts:
            found = extract(text, args.format, Options(any_url=args.any_url, base_dir=base_dir))
            items += found.items
            warnings += [f"{label}: {w}" for w in found.warnings]
            if found.items and found.format not in formats:
                formats.append(found.format)
    except (UsageError, FormatError) as exc:
        print(f"qbfeed: {exc}", file=err)
        return EXIT_USAGE

    if not args.json:
        for warning in warnings:
            print(f"qbfeed: warning: {warning}", file=err)
    defaults = cli_defaults(args, settings)
    items = [item.with_defaults(defaults) for item in dedupe(items)]
    if not items:
        if args.json:
            print_json([], formats, warnings, args.dry_run, out)
        else:
            print("qbfeed: no torrents found in the input", file=err)
        return EXIT_USAGE

    broken = False
    if args.dry_run:
        results = [Result(item, "would_add") for item in items]
    else:
        try:
            results, broken = send(items, settings, not args.no_dedupe, err)
        except QBittorrentError as exc:
            print(f"qbfeed: {exc}", file=err)
            return EXIT_CONNECTION

    if args.json:
        print_json(results, formats, warnings, args.dry_run, out)
    else:
        print_human(results, formats, args.quiet, out)
    if broken:
        return EXIT_CONNECTION
    return EXIT_FAILED if any(r.status == "failed" for r in results) else EXIT_OK


def run() -> None:
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
