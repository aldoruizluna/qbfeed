"""Command-line interface: read text, find torrents, add them to qBittorrent."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import traceback
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import NoReturn, TextIO

from . import __version__, config
from .client import AuthFailed, ConnectionFailed, QBittorrentError
from .engine import (
    LABELS,
    STATES,
    Found,
    InputError,
    Session,
    Source,
    check_existing,
    find,
    source_from_bytes,
)
from .extract import FORMATS
from .models import Item, Meta, format_size

EXIT_OK, EXIT_FAILED, EXIT_USAGE, EXIT_CONNECTION, EXIT_NOTHING = 0, 1, 2, 3, 4
EXIT_INTERNAL, EXIT_INTERRUPTED = 70, 130
ISSUES = "https://github.com/aldoruizluna/qbfeed/issues"

PREVIEW_TIMEOUT = 3.0  # a preview should not wait long for a qBittorrent that is off
COLORS = {
    "added": "32",
    "queued": "36",
    "exists": "2",
    "failed": "1;31",
    "invalid": "1;31",
    "not_sent": "33",
}
ASCII_FALLBACK = str.maketrans({"…": "...", "—": "-", "–": "-", "·": "-", "→": "->"})
CHECK_CONFLICTS = (
    ("offline", "--offline"),
    ("dry_run", "-n"),
    ("confirm", "-i"),
    ("any_url", "--any-url"),
    ("no_dedupe", "--no-dedupe"),
    ("quiet", "-q"),
    ("category", "--category"),
    ("tags", "--tags"),
    ("save_path", "--save-path"),
    ("paused", "--paused"),
)


class UsageError(Exception):
    pass


@dataclass
class Result:
    item: Item
    status: str
    detail: str = ""


# -- arguments --------------------------------------------------------------

DESCRIPTION = """\
Find magnet links, .torrent links, info hashes and .torrent files in any text
(JSON, CSV, RSS, Markdown, HTML, chat messages, plain text) and add them to
qBittorrent through its Web UI. Also: 'qbfeed web' (browser) and 'qbfeed tui'."""

EPILOG = f"""\
examples:
  pbpaste | qbfeed -n                  preview what is on the clipboard
  qbfeed -i --clipboard                show the list, ask, then add
  qbfeed -                             paste or type, then press Ctrl-D
  qbfeed results.json --category linux --paused
  qbfeed ~/Downloads/*.torrent
  qbfeed --check                       test the connection
  qbfeed web                           open the browser interface
  qbfeed tui                           open the terminal interface

password:
  set QBT_PASSWORD, or put password_command in ~/.config/qbfeed/config.toml
  (never as a flag)

exit codes:
  0    every torrent was added, queued or already there
  1    at least one torrent failed, or a .torrent file was invalid
  2    usage or settings error
  3    qBittorrent could not be reached, or refused the login
  4    no torrents found in the input
  70   internal error (please report it)
  130  interrupted (Ctrl-C)

guide: https://github.com/aldoruizluna/qbfeed/blob/main/docs/GUIDE.md
issues: {ISSUES}"""


class Parser(argparse.ArgumentParser):
    """argparse that says what is wrong in one line, and in JSON when --json is given."""

    json_out: TextIO | None = None

    def error(self, message: str) -> NoReturn:
        text = message.removeprefix("argument ").replace("/-", " / -")
        if self.json_out is not None:
            write_json(self.json_out, error_object("usage", [text]))
        else:
            sys.stderr.write(f"qbfeed: {text}. Run 'qbfeed --help' for usage.\n")
        self.exit(EXIT_USAGE)


def positive_seconds(value: str) -> float:
    try:
        return config.check_timeout(float(value), "")
    except (ValueError, config.ConfigError):
        raise argparse.ArgumentTypeError(
            f"must be a number of seconds from 0 to {config.MAX_TIMEOUT:g} (got {value!r})"
        ) from None


def build_parser() -> Parser:
    parser = Parser(
        prog="qbfeed",
        description=DESCRIPTION,
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    source = parser.add_argument_group("input")
    source.add_argument(
        "inputs",
        nargs="*",
        metavar="INPUT",
        help="files to read; '-' reads stdin (paste, then Ctrl-D); .torrent files are uploaded",
    )
    source.add_argument("-c", "--clipboard", action="store_true", help="read the system clipboard")
    source.add_argument(
        "-f",
        "--format",
        choices=FORMATS,
        default="auto",
        metavar="FORMAT",
        help="auto (default), json, jsonl, csv, xml (RSS/Atom), toml, "
        "or text (Markdown, HTML, chat, anything)",
    )
    source.add_argument(
        "--any-url",
        action="store_true",
        help="treat every http(s) link as a torrent link (preview first)",
    )

    options = parser.add_argument_group(
        "torrent options (override the config defaults; values in the input win)"
    )
    options.add_argument("--category", metavar="NAME", help="qBittorrent category ('' for none)")
    options.add_argument("--tags", metavar="A,B", help="comma-separated tags ('' for none)")
    options.add_argument(
        "--save-path", metavar="DIR", help="download folder (turns off automatic management)"
    )
    options.add_argument(
        "--paused",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="add torrents stopped (--no-paused overrides the config)",
    )

    flow = parser.add_argument_group("preview and confirm")
    flow.add_argument(
        "-n",
        "--dry-run",
        action="store_true",
        help="show what would be added; asks qBittorrent what it already has when it can",
    )
    flow.add_argument(
        "--offline", action="store_true", help="preview without contacting qBittorrent at all"
    )
    flow.add_argument(
        "-i", "--confirm", action="store_true", help="show the list and ask before adding"
    )

    remote = parser.add_argument_group("qBittorrent")
    remote.add_argument(
        "--url", metavar="URL", help="Web UI address (env QBT_URL; default http://localhost:8080)"
    )
    remote.add_argument("--username", metavar="NAME", help="Web UI user (env QBT_USERNAME)")
    remote.add_argument("--config", metavar="FILE", help="config file (env QBFEED_CONFIG)")
    remote.add_argument(
        "--timeout",
        type=positive_seconds,
        metavar="SECONDS",
        help="seconds to wait for each answer (default 15)",
    )
    remote.add_argument(
        "--no-dedupe",
        action="store_true",
        help="don't ask qBittorrent which torrents it already has",
    )
    remote.add_argument(
        "--check", action="store_true", help="test the connection, print versions and exit"
    )

    output = parser.add_argument_group("output")
    output.add_argument("--json", action="store_true", help="one JSON object, for scripts")
    output.add_argument(
        "-q", "--quiet", action="store_true", help="only print problems and the summary"
    )
    output.add_argument("-V", "--version", action="version", version=f"qbfeed {__version__}")
    return parser


# -- output -----------------------------------------------------------------


def safe_text(text: str, stream: TextIO) -> str:
    """Make ``text`` printable on ``stream``, swapping symbols its encoding lacks."""
    encoding = getattr(stream, "encoding", None) or "utf-8"
    try:
        text.encode(encoding)
        return text
    except UnicodeEncodeError:
        text = text.translate(ASCII_FALLBACK)
        return text.encode(encoding, "replace").decode(encoding)
    except LookupError:
        return text


def write_json(stream: TextIO, payload: dict) -> None:
    stream.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    stream.flush()


def error_object(kind: str, lines: list[str]) -> dict:
    return {
        "formats": [],
        "results": [],
        "summary": dict.fromkeys(STATES, 0),
        "error": {"kind": kind, "message": " ".join(lines)},
    }


def option_parts(item: Item) -> list[str]:
    meta, parts = item.meta, []
    if meta.category:
        parts.append(f"category={meta.category}")
    if meta.tags:
        parts.append("tags=" + ",".join(meta.tags))
    if meta.save_path:
        parts.append(f"save={meta.save_path}")
    if meta.paused:
        parts.append("paused")
    return parts


@dataclass
class Report:
    """What one run found and did; human lines are printed as they happen."""

    out: TextIO
    err: TextIO
    as_json: bool = False
    quiet: bool = False
    color: bool = False
    width: int = 0  # terminal columns when stdout is a terminal, else 0 (no truncation)
    dry_run: bool = False
    found: Found = field(default_factory=Found)
    warnings: list[str] = field(default_factory=list)
    results: list[Result] = field(default_factory=list)
    checked: bool | None = None
    check_error: dict | None = None
    shared: list[str] = field(default_factory=list)
    headed: bool = False
    interrupted: bool = False
    error: dict | None = None

    def say(self, text: str = "", stream: TextIO | None = None) -> None:
        stream = stream or self.out
        stream.write(safe_text(text, stream) + "\n")
        stream.flush()

    def warn(self, message: str) -> None:
        if self.as_json:
            self.warnings.append(message)
        else:
            self.say(f"qbfeed: warning: {message}", self.err)

    def header(self, items: list[Item]) -> None:
        """Print the count, how the input was read and the options every torrent shares."""
        if self.headed:
            return
        self.headed = True
        every = [option_parts(i) for i in items]
        self.shared = [p for p in every[0] if all(p in parts for parts in every)] if every else []
        if self.as_json or self.quiet:
            return
        count = len(items)
        noun = "torrent" if count == 1 else "torrents"
        read_as = ", ".join(self.found.flavors) or "plain text"
        line = (
            f"Found {count} {noun}, read as {read_as}"
            if count
            else (f"Found nothing to add, read as {read_as}")
        )
        if self.checked:
            line += " · checked against qBittorrent"
        if self.shared:
            line += " · " + " ".join(self.shared)
        self.say(line)

    def line(self, result: Result) -> None:
        self.results.append(result)
        problem = result.status in ("failed", "invalid", "not_sent")
        if self.as_json or (self.quiet and not problem):
            return
        label = LABELS[result.status]
        shown = label
        if self.color and result.status in COLORS:
            shown = f"\033[{COLORS[result.status]}m{label}\033[0m"
        own = [p for p in option_parts(result.item) if p not in self.shared]
        options = "  [" + " ".join(own) + "]" if own else ""
        name = result.item.display_name()
        if self.width:
            room = max(20, self.width - 12 - len(options))
            if len(name) > room:
                name = name[: room - 1] + "…"
        self.say(f"  {shown}{' ' * (9 - len(label))} {name}{options}")
        if result.detail:
            self.say(f"            {result.detail}")

    def carry(self, results: list[Result]) -> None:
        """Count results shown earlier (a preview's exists) without printing them again."""
        self.results += results

    def counts(self) -> dict[str, int]:
        counts = dict.fromkeys(STATES, 0)
        for result in self.results:
            counts[result.status] += 1
        return counts

    def ignored_text(self) -> str:
        parts = []
        duplicates, links = self.found.duplicates, self.found.web_links
        if duplicates:
            parts.append(f"{duplicates} duplicate{'s' if duplicates != 1 else ''}")
        if links:
            what = (
                "web link that doesn't look like a torrent"
                if links == 1
                else "web links that don't look like torrents"
            )
            parts.append(f"{links} {what} (--any-url adds them)")
        empty = [os.path.basename(label) for label in self.found.empty_inputs]
        if empty and len(empty) < len(self.found.labels):
            parts.append("no torrents in " + ", ".join(empty))
        return "; ".join(parts)

    def payload(self) -> dict:
        return {
            "formats": self.found.formats,
            "dry_run": self.dry_run,
            "checked": self.checked,
            "check_error": self.check_error,
            "results": [
                {
                    "status": r.status,
                    "name": r.item.rename or r.item.name,
                    "display_name": r.item.display_name(),
                    "kind": r.item.kind,
                    "source": r.item.source,
                    "info_hash": r.item.info_hash,
                    "size": r.item.size,
                    "category": r.item.meta.category,
                    "tags": list(r.item.meta.tags),
                    "save_path": r.item.meta.save_path,
                    "paused": r.item.meta.paused,
                    "origin": r.item.origin,
                    "detail": r.detail,
                }
                for r in self.results
            ],
            "summary": self.counts(),
            "ignored": {
                "duplicates": self.found.duplicates,
                "web_links": self.found.web_links,
                "empty_inputs": self.found.empty_inputs,
            },
            "interrupted": self.interrupted,
            "warnings": self.warnings,
            "error": self.error,
        }

    def summary_line(self) -> str:
        counts = self.counts()
        shown = " · ".join(f"{LABELS[k]} {n}" for k, n in counts.items() if n)
        if self.interrupted:
            done = len(self.results) - counts["not_sent"]
            return f"Interrupted after {done} of {len(self.results)}: {shown}"
        return f"Summary: {shown}" if shown else "Summary: nothing to add"

    def finish(self) -> None:
        if self.as_json:
            write_json(self.out, self.payload())
            return
        if not self.quiet and self.ignored_text():
            self.say(f"Ignored: {self.ignored_text()}")
        self.say(self.summary_line())

    def fail(self, kind: str, lines: list[str], *, summary: bool = True) -> None:
        """End the run with an error; for people the error is the last thing printed."""
        if self.as_json:
            self.error = {"kind": kind, "message": " ".join(lines)}
            self.finish()
            return
        if summary and self.results:
            self.finish()
        for number, text in enumerate(lines):
            self.say(f"qbfeed: {text}" if number == 0 else f"        {text}", self.err)


def error_kind(exc: BaseException) -> str:
    return "auth" if isinstance(exc, AuthFailed) else "connection"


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
                return done.stdout.decode("utf-8-sig", errors="replace")
    raise UsageError("cannot read the clipboard: no pbpaste, wl-paste, xclip or xsel found")


def _read_stdin(stdin: TextIO) -> str:
    buffer = getattr(stdin, "buffer", None)
    data = buffer.read(16 * 1024 * 1024 + 1) if buffer is not None else None
    if data is not None:
        if len(data) > 16 * 1024 * 1024:
            raise UsageError("stdin is larger than 16 MiB")
        return data.decode("utf-8-sig", errors="replace")
    text = stdin.read(16 * 1024 * 1024 + 1)
    if len(text) > 16 * 1024 * 1024:
        raise UsageError("stdin is larger than 16 MiB")
    return text


def gather_sources(args: argparse.Namespace, stdin: TextIO) -> list[Source]:
    cwd = os.getcwd()
    paths = list(args.inputs)
    if not paths and not args.clipboard:
        if stdin.isatty():
            raise UsageError(
                "no input: pass files, pipe text in, use --clipboard, "
                "or run 'qbfeed -', paste, then press Ctrl-D"
            )
        paths = ["-"]
    sources = []
    for path in paths:
        if path == "-":
            sources.append(Source("stdin", text=_read_stdin(stdin), base_dir=cwd))
            continue
        full = os.path.abspath(os.path.expanduser(path))
        try:
            with open(full, "rb") as handle:
                data = handle.read(16 * 1024 * 1024 + 1)
        except OSError as exc:
            raise UsageError(f"cannot read {path}: {exc.strerror}") from exc
        try:
            sources.append(source_from_bytes(path, data, full, os.path.dirname(full)))
        except InputError as exc:
            raise UsageError(str(exc)) from exc
    if args.clipboard:
        sources.append(Source("the clipboard", text=read_clipboard(), base_dir=cwd))
    return sources


def cli_defaults(args: argparse.Namespace, settings: config.Settings) -> Meta:
    """Config defaults, overridden by flags; an empty flag clears the config value."""
    base = settings.defaults
    tags = base.tags
    if args.tags is not None:
        tags = tuple(t.strip() for t in args.tags.split(",") if t.strip())
    return Meta(
        category=base.category if args.category is None else (args.category or None),
        tags=tags,
        save_path=base.save_path if args.save_path is None else (args.save_path or None),
        paused=base.paused if args.paused is None else args.paused,
    )


# -- talking to qBittorrent ---------------------------------------------------


def terminal_available() -> bool:
    try:
        handle = open("CONIN$" if os.name == "nt" else "/dev/tty")  # noqa: SIM115
    except OSError:
        return False
    handle.close()
    return True


def ask_terminal(prompt: str) -> bool | None:
    """Ask on the terminal itself, so piped input still works. None: no terminal."""
    try:
        if os.name == "nt":
            reader, writer = open("CONIN$"), open("CONOUT$", "w")  # noqa: SIM115
        else:
            reader = writer = open("/dev/tty", "r+")  # noqa: SIM115
    except OSError:
        return None
    try:
        writer.write(prompt)
        writer.flush()
        answer = reader.readline()
    finally:
        reader.close()
        if writer is not reader:
            writer.close()
    return answer.strip().lower() in ("y", "yes")


# -- commands ---------------------------------------------------------------


def run_check(settings: config.Settings, report: Report) -> int:
    session = Session(settings)
    try:
        connection = session.connect()
    except QBittorrentError as exc:
        if report.as_json:
            write_json(
                report.out,
                {
                    "check": None,
                    "error": {"kind": error_kind(exc), "message": " ".join(exc.lines())},
                },
            )
        else:
            report.fail(error_kind(exc), exc.lines(), summary=False)
        return EXIT_CONNECTION
    who = f"logged in as {connection.user}" if connection.user else "no login (localhost bypass)"
    if report.as_json:
        write_json(
            report.out,
            {
                "check": {
                    "url": session.url,
                    "version": connection.version,
                    "webapi_version": connection.webapi,
                    "user": connection.user,
                },
                "error": None,
            },
        )
    else:
        report.say(
            f"Connected to qBittorrent {connection.version} (WebAPI {connection.webapi}) "
            f"at {session.url}, {who}"
        )
    return EXIT_OK


def send(
    items: list[Item],
    session: Session,
    report: Report,
    dedupe_remote: bool,
    before: list[Result],
    connected: bool = False,
) -> int:
    """Add ``items``, printing each result as it arrives. ``before`` are invalid inputs."""
    listed = items
    existing: set[str] = set()
    try:
        if not connected:
            session.connect()  # one clear error if qBittorrent is off, before anything is sent
        if dedupe_remote:
            existing = session.existing(items)
    except QBittorrentError as exc:
        if isinstance(exc, (AuthFailed, ConnectionFailed)):
            report.header(listed)
            for result in before:
                report.line(result)
            report.carry([Result(item, "not_sent") for item in items])
            if not report.as_json:
                noun = "torrent" if len(items) == 1 else "torrents"
                report.say(f"Nothing was sent: {len(items)} {noun} still to add.")
            report.fail(error_kind(exc), exc.lines(), summary=False)
            return EXIT_CONNECTION
        report.warn(f"could not ask qBittorrent which torrents it already has ({exc.short})")

    report.header(listed)
    for result in before:
        report.line(result)
    done = 0
    try:
        for item in items:
            if item.info_hash and item.info_hash in existing:
                report.line(Result(item, "exists"))
            else:
                try:
                    outcome = session.add(item)
                except QBittorrentError as exc:
                    rest = items[done:]
                    if report.quiet or report.as_json:
                        report.carry([Result(r, "not_sent") for r in rest])
                    else:
                        for remaining in rest:
                            report.line(Result(remaining, "not_sent"))
                    report.fail(error_kind(exc), exc.lines())
                    return EXIT_CONNECTION
                report.line(Result(item, outcome.status, outcome.detail))
            done += 1
    except KeyboardInterrupt:
        rest = items[done:]
        if rest:
            report.line(
                Result(rest[0], "not_sent", "interrupted while being sent: check qBittorrent")
            )
            for remaining in rest[1:]:
                report.line(Result(remaining, "not_sent"))
        report.interrupted = True
        if report.as_json:
            report.error = {"kind": "interrupted", "message": "interrupted with Ctrl-C"}
        report.finish()
        return EXIT_INTERRUPTED
    report.finish()
    problems = any(r.status in ("failed", "invalid") for r in report.results)
    return EXIT_FAILED if problems else EXIT_OK


def nothing_found(found: Found) -> str:
    if found.blank:
        where = ", ".join(found.labels)
        return f"{where} was empty: pipe text in, pass a file, or use --clipboard"
    where = ", ".join(found.labels) or "the input"
    message = f"no torrents found in {where}, read as {', '.join(found.flavors) or 'plain text'}"
    if found.bad_magnets:
        noun = "magnet link" if found.bad_magnets == 1 else "magnet links"
        return f"{message}: {found.bad_magnets} {noun} had no BitTorrent hash, so can't be added"
    if found.web_links:
        what = (
            "web link didn't look like a torrent"
            if found.web_links == 1
            else "web links didn't look like torrents"
        )
        return f"{message}: {found.web_links} {what}; --any-url adds them (preview first with -n)"
    looked = "magnet links, .torrent links, info hashes and .torrent files"
    return f"{message}. qbfeed looks for {looked}."


def main(
    argv: list[str] | None = None,
    *,
    stdin: TextIO | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
    ask: Callable[[str], bool | None] | None = None,
) -> int:
    raw_args = list(sys.argv[1:] if argv is None else argv)
    if raw_args and raw_args[0] in ("web", "tui"):
        return run_interface(raw_args[0], raw_args[1:])
    stdin = stdin or sys.stdin
    out = stdout or sys.stdout
    err = stderr or sys.stderr
    parser = build_parser()
    parser.json_out = out if "--json" in raw_args else None
    args = parser.parse_args(raw_args)

    is_tty = getattr(out, "isatty", lambda: False)()
    color = (
        not args.json
        and is_tty
        and "NO_COLOR" not in os.environ
        and os.environ.get("TERM") != "dumb"
    )
    width = shutil.get_terminal_size((100, 24)).columns if is_tty and not args.json else 0
    preview = args.dry_run or args.offline
    report = Report(
        out, err, as_json=args.json, quiet=args.quiet, color=color, width=width, dry_run=preview
    )
    try:
        return _run(args, report, stdin, ask)
    except KeyboardInterrupt:
        report.interrupted = True
        if report.as_json:
            report.error = {"kind": "interrupted", "message": "interrupted with Ctrl-C"}
            report.finish()
        else:
            report.say("qbfeed: interrupted; nothing was added.", err)
        return EXIT_INTERRUPTED


def _run(
    args: argparse.Namespace,
    report: Report,
    stdin: TextIO,
    ask: Callable[[str], bool | None] | None,
) -> int:
    try:
        if args.check:
            given = [flag for attr, flag in CHECK_CONFLICTS if getattr(args, attr, None)]
            if args.inputs or args.clipboard or args.format != "auto":
                given.insert(0, "inputs")
            if given:
                raise UsageError(f"--check runs on its own; leave out {', '.join(given)}")
        if args.confirm and (args.dry_run or args.offline):
            raise UsageError("--confirm already shows the list before adding; drop -n/--offline")
        if args.confirm and args.json:
            raise UsageError("--confirm needs a person to answer; --json is for scripts")
        if args.confirm and ask is None and not terminal_available():
            raise UsageError(
                "--confirm needs a terminal to ask on; leave out -i to add without asking"
            )
        settings = config.load(
            args.config, url=args.url, username=args.username, timeout=args.timeout
        )
    except (UsageError, config.ConfigError) as exc:
        report.fail("usage", [str(exc)])
        return EXIT_USAGE
    for warning in settings.warnings:
        report.warn(warning)

    if args.check:
        return run_check(settings, report)

    try:
        sources = gather_sources(args, stdin)
        found = find(sources, args.format, args.any_url, cli_defaults(args, settings))
    except (UsageError, InputError) as exc:
        report.fail("usage", [str(exc)])
        return EXIT_USAGE
    report.found = found
    for warning in found.warnings:
        report.warn(warning)
    items = found.items
    invalid = [Result(bad.item, "invalid", bad.reason) for bad in found.invalid]

    if not items and not invalid:
        if report.as_json:
            report.error = {"kind": "nothing_found", "message": nothing_found(found)}
            report.finish()
        else:
            report.say(f"qbfeed: {nothing_found(found)}", report.err)
        return EXIT_NOTHING
    invalid_code = EXIT_FAILED if invalid else EXIT_OK

    if not items:  # only invalid .torrent files were given
        report.header([])
        for result in invalid:
            report.line(result)
        report.finish()
        return EXIT_FAILED

    session = Session(settings)
    if not (args.dry_run or args.offline or args.confirm):
        return send(items, session, report, not args.no_dedupe, invalid)

    # -- preview, and with --confirm, ask --------------------------------------
    existing: set[str] = set()
    if args.confirm:
        try:
            session.connect()
        except QBittorrentError as exc:  # don't ask to add what can't be sent
            report.header(items)
            for result in invalid:
                report.line(result)
            for item in items:
                report.line(Result(item, "would_add"))
            report.fail(error_kind(exc), exc.lines(), summary=False)
            return EXIT_CONNECTION
    if args.offline or args.no_dedupe:
        report.checked = None
    else:
        preview_session = session if args.confirm else Session(settings, PREVIEW_TIMEOUT)
        existing, problem = check_existing(preview_session, items)
        if problem is None:
            report.checked = True if any(i.info_hash for i in items) else None
        else:
            report.checked = False
            report.check_error = {"kind": error_kind(problem), "message": str(problem)}
            report.warn(f"did not check what qBittorrent already has: {problem.short}")
    report.header(items)
    for result in invalid:
        report.line(result)
    preview_results = []
    for item in items:
        present = item.info_hash is not None and item.info_hash in existing
        result = Result(item, "exists" if present else "would_add")
        preview_results.append(result)
        report.line(result)
    if args.dry_run or args.offline:
        report.finish()
        return invalid_code

    to_add = [r.item for r in preview_results if r.status == "would_add"]
    if not to_add:
        report.say("Nothing to add: qBittorrent already has every torrent listed.")
        return invalid_code
    known, unknown = found.total_size(to_add)
    if known and unknown:
        size = f"{format_size(known)} + {unknown} of unknown size"
    elif known:
        size = format_size(known)
    else:
        size = "size unknown"
    noun = "torrent" if len(to_add) == 1 else "torrents"
    answer = (ask or ask_terminal)(f"Add {len(to_add)} {noun} ({size}) to {session.url}? [y/N] ")
    if answer is None:
        report.fail("usage", ["--confirm needs a terminal to ask on; leave out -i to add directly"])
        return EXIT_USAGE
    if not answer:
        report.say("Nothing was added.")
        return EXIT_OK
    kept = [r for r in report.results if r.status in ("exists", "invalid")]
    report.results = []
    if not args.quiet:
        report.say(f"Adding {len(to_add)} {noun}:")
    report.carry(kept)
    code = send(to_add, session, report, not args.no_dedupe, [], connected=True)
    return code if code != EXIT_OK else invalid_code


def run_interface(name: str, argv: list[str]) -> int:
    if name == "web":
        from .web import main as web_main

        return web_main(argv)
    try:
        from .tui import main as tui_main
    except ImportError as exc:
        if "textual" not in str(exc).lower():
            raise
        sys.stderr.write(
            "qbfeed: the terminal interface needs Textual. Install it with:\n"
            "        pipx install --force 'qbfeed[tui] @ git+https://github.com/aldoruizluna/qbfeed'\n"
        )
        return EXIT_USAGE
    return tui_main(argv)


def run() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure:
            reconfigure(errors="replace")
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.stderr.write("\nqbfeed: interrupted\n")
        sys.exit(EXIT_INTERRUPTED)
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001 - last line of defence: no tracebacks for users
        where = traceback.extract_tb(exc.__traceback__)[-1]
        sys.stderr.write(
            f"qbfeed: internal error: {type(exc).__name__}: {exc} "
            f"({os.path.basename(where.filename)}:{where.lineno}).\n"
            f"        Please report it at {ISSUES}\n"
        )
        sys.exit(EXIT_INTERNAL)
