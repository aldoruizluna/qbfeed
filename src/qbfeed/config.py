"""Resolve connection settings and default torrent options."""

from __future__ import annotations

import difflib
import math
import os
import shlex
import stat
import subprocess
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from .models import Meta, parse_bool

DEFAULT_URL = "http://localhost:8080"
DEFAULT_TIMEOUT = 15.0
MAX_TIMEOUT = 3600.0

TOP_KEYS = (
    "url",
    "username",
    "password",
    "password_command",
    "timeout",
    "defaults",
    "web",
    "downloads",
)
DEFAULT_KEYS = ("category", "tags", "save_path", "paused")
WEB_KEYS = ("password_hash",)
DOWNLOAD_KEYS = ("dir",)


class ConfigError(Exception):
    """A setting is missing, malformed or contradictory. The CLI exits with 2."""


def short_path(path: Path | str) -> str:
    """The path with the home folder written as ~, for messages."""
    text, home = str(path), str(Path.home())
    return "~" + text[len(home) :] if text == home or text.startswith(home + os.sep) else text


def toml_value(value: object) -> str:
    """A value as it would be written in the config file."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return f'"{value}"'
    return str(value)


@dataclass
class Settings:
    url: str = DEFAULT_URL
    username: str | None = None
    timeout: float = DEFAULT_TIMEOUT
    defaults: Meta = field(default_factory=Meta)
    warnings: list[str] = field(default_factory=list)
    config_path: Path | None = None
    password_value: str | None = None
    password_command: str | None = None
    password_from: str = ""
    web_password_hash: str | None = None
    download_dir: Path = field(default_factory=lambda: Path.home() / "Downloads")
    download_dir_from: str = "default"  # --download-dir, QBFEED_DOWNLOAD_DIR, config or default
    _resolved: bool = field(default=False, repr=False)

    def password(self) -> str | None:
        """The password, running ``password_command`` the first time it is needed."""
        if not self._resolved:
            if self.password_value is None and self.password_command:
                self.password_value = run_password_command(self.password_command)
            self._resolved = True
        return self.password_value

    def config_name(self) -> str:
        return short_path(self.config_path or default_config_path()[0])

    def where_password_goes(self) -> str:
        return f"set QBT_PASSWORD, or password_command in {self.config_name()}"

    def login_hint(self) -> str:
        return (
            "set --username (or QBT_USERNAME) and QBT_PASSWORD, or username and "
            f"password_command in {self.config_name()}"
        )


def default_config_path() -> tuple[Path, str]:
    """Return the config path and where that choice came from."""
    if os.environ.get("QBFEED_CONFIG"):
        return Path(os.environ["QBFEED_CONFIG"]).expanduser(), "QBFEED_CONFIG"
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join("~", ".config")
    return Path(base).expanduser() / "qbfeed" / "config.toml", ""


def state_dir() -> Path:
    """Where qbfeed keeps its own data, such as the history of batches."""
    base = os.environ.get("XDG_STATE_HOME") or os.path.join("~", ".local", "state")
    return Path(base).expanduser() / "qbfeed"


def load(
    config_path: str | None = None,
    *,
    url: str | None = None,
    username: str | None = None,
    timeout: float | None = None,
    download_dir: str | None = None,
) -> Settings:
    """Resolve settings: CLI flag, then environment, then config file, then default."""
    if config_path is not None:
        if not config_path.strip():
            raise ConfigError("--config is empty")
        path, chosen_by = Path(config_path).expanduser(), "--config"
    else:
        path, chosen_by = default_config_path()
    settings = Settings()
    data: dict = {}
    name = short_path(path)
    if path.is_file():
        try:
            data = tomllib.loads(path.read_text(encoding="utf-8"))
        except OSError as exc:
            raise ConfigError(f"{name}: cannot read it ({exc.strerror})") from exc
        except tomllib.TOMLDecodeError as exc:
            raise ConfigError(f"{name}: not valid TOML ({exc})") from exc
        settings.config_path = path
        settings.warnings += _unknown_keys(data, name)
        if "password" in data and _readable_by_others(path):
            settings.warnings.append(
                f"{name}: holds a password and other users can read it; run: chmod 600 {name}"
            )
    elif chosen_by:
        raise ConfigError(f"config file not found: {name} (named by {chosen_by})")

    # Every value the file holds is checked, even one a flag or variable overrides.
    file_url = check_url(data["url"], f"{name}: url") if "url" in data else None
    file_timeout = check_timeout(data["timeout"], f"{name}: timeout") if "timeout" in data else None
    file_username = _text(data, "username", name)
    file_password = _text(data, "password", name)
    file_command = _text(data, "password_command", name)

    env = os.environ
    if url is not None:
        settings.url = check_url(url, "--url")
    elif env.get("QBT_URL") is not None:
        settings.url = check_url(env["QBT_URL"], "QBT_URL")
    elif file_url:
        settings.url = file_url

    if username is not None and not username.strip():
        raise ConfigError("--username is empty; leave it out to use the localhost bypass")
    settings.username = username or env.get("QBT_USERNAME") or file_username or None
    if timeout is not None:
        settings.timeout = check_timeout(timeout, "--timeout")
    elif file_timeout is not None:
        settings.timeout = file_timeout

    if env.get("QBT_PASSWORD") is not None:
        settings.password_value, settings.password_from = env["QBT_PASSWORD"], "QBT_PASSWORD"
    elif file_password is not None:
        settings.password_value, settings.password_from = file_password, f"{name}: password"
    elif file_command:
        settings.password_command = file_command
        settings.password_from = f"{name}: password_command"

    raw_defaults = data.get("defaults", {})
    if not isinstance(raw_defaults, dict):
        raise ConfigError(f"{name}: defaults must be a table, written [defaults]")
    settings.defaults = _defaults_from(raw_defaults, f"{name} [defaults]")
    raw_web = data.get("web", {})
    if not isinstance(raw_web, dict):
        raise ConfigError(f"{name}: web must be a table, written [web]")
    settings.web_password_hash = _text(raw_web, "password_hash", f"{name} [web]")
    raw_downloads = data.get("downloads", {})
    if not isinstance(raw_downloads, dict):
        raise ConfigError(f"{name}: downloads must be a table, written [downloads]")
    file_dir = _text(raw_downloads, "dir", f"{name} [downloads]")
    if download_dir is not None and not download_dir.strip():
        raise ConfigError("--download-dir is empty")
    sources = (
        (download_dir, "--download-dir"),
        (env.get("QBFEED_DOWNLOAD_DIR"), "QBFEED_DOWNLOAD_DIR"),
        (file_dir, "config"),
    )
    for chosen, source in sources:
        if chosen:
            settings.download_dir = Path(chosen).expanduser()
            settings.download_dir_from = source
            break
    return settings


def check_url(value: object, source: str) -> str:
    if not isinstance(value, str):
        raise ConfigError(f'{source} must be text, such as "http://localhost:8080"')
    text = value.strip()
    if not text:
        raise ConfigError(f"{source} is empty; for example http://localhost:8080")
    if any(c.isspace() for c in text):
        raise ConfigError(f'{source} cannot contain spaces (got "{text}")')
    if "://" not in text:
        text = "http://" + text  # localhost:8080 means the obvious thing
    parts = urlsplit(text)
    try:
        port_ok = parts.port is None or 0 < parts.port < 65536
    except ValueError:
        port_ok = False
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
        raise ConfigError(
            f'{source} must be an http:// or https:// address (got "{value.strip()}"); '
            "for example http://localhost:8080"
        )
    if not port_ok:
        raise ConfigError(f'{source} has an invalid port (got "{value.strip()}")')
    return text.rstrip("/")


def check_timeout(value: object, source: str) -> float:
    number = value if isinstance(value, (int, float)) and not isinstance(value, bool) else None
    if number is None or not math.isfinite(number) or not 0 < number <= MAX_TIMEOUT:
        hint = ""
        if isinstance(value, str) and value.replace(".", "", 1).isdigit():
            hint = f" (write {value} without quotes)"
        raise ConfigError(
            f"{source} must be a number of seconds from 0 to {MAX_TIMEOUT:g}, "
            f"got {toml_value(value)}{hint}"
        )
    return float(number)


def _text(data: dict, key: str, where: str) -> str | None:
    if key not in data:
        return None
    value = data[key]
    if not isinstance(value, str):
        raise ConfigError(f"{where}: {key} must be text in quotes, got {toml_value(value)}")
    return value


def _unknown_keys(data: dict, name: str) -> list[str]:
    found = []
    for key in data:
        if key not in TOP_KEYS:
            found.append(_unknown(key, TOP_KEYS, name))
    for table, known in (
        ("defaults", DEFAULT_KEYS),
        ("web", WEB_KEYS),
        ("downloads", DOWNLOAD_KEYS),
    ):
        section = data.get(table)
        if isinstance(section, dict):
            for key in section:
                if key not in known:
                    found.append(_unknown(key, known, f"{name} [{table}]"))
    return found


def _unknown(key: str, known: tuple[str, ...], where: str) -> str:
    close = difflib.get_close_matches(key, known, n=1, cutoff=0.6)
    hint = f' (did you mean "{close[0]}"?)' if close else ""
    return f'{where}: unknown setting "{key}" is ignored{hint}'


def _defaults_from(raw: dict, where: str) -> Meta:
    category = _text(raw, "category", where)
    save_path = _text(raw, "save_path", where)
    tags_value = raw.get("tags", [])
    if isinstance(tags_value, str):
        tags_list = tags_value.split(",")
    elif isinstance(tags_value, list) and all(isinstance(t, str) for t in tags_value):
        tags_list = tags_value
    else:
        raise ConfigError(f'{where}: tags must be a list of text, e.g. ["inbox", "linux"]')
    paused = None
    if "paused" in raw:
        paused = parse_bool(raw["paused"])
        if paused is None:
            raise ConfigError(
                f"{where}: paused must be true or false, got {toml_value(raw['paused'])}"
            )
    return Meta(
        category=category or None,
        tags=tuple(t.strip() for t in tags_list if t.strip()),
        save_path=save_path or None,
        paused=paused,
    )


def _readable_by_others(path: Path) -> bool:
    if sys.platform.startswith("win"):
        return False
    try:
        return bool(path.stat().st_mode & (stat.S_IRWXG | stat.S_IRWXO))
    except OSError:
        return False


def run_password_command(command: str) -> str:
    """Run ``command`` without a shell and return its stdout minus the final newline."""
    argv: str | list[str]
    if sys.platform.startswith("win"):
        argv = command  # Windows takes a command line; POSIX quoting would eat backslashes
    else:
        try:
            argv = shlex.split(command)
        except ValueError as exc:
            raise ConfigError(f"password_command cannot be parsed: {exc}") from exc
    if not argv or not str(argv).strip():
        raise ConfigError("password_command is empty")
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=30, check=False)
    except subprocess.TimeoutExpired as exc:
        raise ConfigError("password_command did not finish within 30 seconds") from exc
    except OSError as exc:
        raise ConfigError(f"password_command could not run: {exc.strerror or exc}") from exc
    if done.returncode != 0:
        said = next((ln.strip() for ln in done.stderr.splitlines() if ln.strip()), "")
        detail = f": {said[:200]}" if said else ""
        raise ConfigError(f"password_command exited with status {done.returncode}{detail}")
    return done.stdout.removesuffix("\n").removesuffix("\r")


def set_web_password_hash(path: Path, password_hash: str) -> None:
    """Write [web] password_hash into the config file, keeping everything else as it is."""
    set_tables(path, {"web": {"password_hash": password_hash}})


def toml_string(value: str) -> str:
    """A TOML basic string, with quotes, backslashes and control characters escaped."""
    named = {"\\": "\\\\", '"': '\\"', "\n": "\\n", "\t": "\\t", "\r": "\\r"}
    out = []
    for ch in value:
        if ch in named:
            out.append(named[ch])
        elif ord(ch) < 0x20 or ord(ch) == 0x7F:
            out.append(f"\\u{ord(ch):04x}")
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def toml_literal(value: object) -> str:
    """A value written for the config file: text, true/false, a number or a list of text."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return toml_string(value)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(toml_string(str(v)) for v in value) + "]"
    if isinstance(value, (int, float)):
        return repr(value)
    raise TypeError(f"cannot write {type(value).__name__} to the config file")


def _value_still_open(text: str) -> str:
    """What a value that starts on this line still waits for on later lines: "]", a triple
    quote, or "" when the line is complete."""
    value = text.split("=", 1)[1].strip() if "=" in text else ""
    for quote in ('"""', "'''"):
        if value.startswith(quote) and value.count(quote) == 1:
            return quote
    depth, in_string, escaped = 0, "", False
    for ch in value:
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\" and in_string == '"':
                escaped = True
            elif ch == in_string:
                in_string = ""
        elif ch in "\"'":
            in_string = ch
        elif ch == "#":
            break
        elif ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
    return "]" if depth > 0 else ""


def _drop_empty_tables(lines: list[str], names: set[str]) -> list[str]:
    """Leave out a [table] this edit emptied: a header with nothing but blank lines under it."""
    out: list[str] = []
    i = 0
    while i < len(lines):
        stripped = lines[i].strip()
        if stripped.startswith("[") and stripped.endswith("]") and stripped[1:-1].strip() in names:
            j = i + 1
            while j < len(lines) and not lines[j].strip():
                j += 1
            if j == len(lines) or lines[j].strip().startswith("["):
                i = j
                continue
        out.append(lines[i])
        i += 1
    return out


def set_tables(path: Path, tables: dict[str, dict[str, object | None]]) -> None:
    """Set keys in tables of the config file, keeping every other line, comment and table
    as it is. A value of None removes the key. The file is checked to read back as written
    before it replaces the old one, and is readable only by its owner."""
    lines = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
    pending = {name: dict(values) for name, values in tables.items()}
    out: list[str] = []
    current: str | None = None
    waiting = ""  # the rest of a value being removed, spread over several lines

    def close_table() -> None:
        if current not in pending:
            return
        trailing = []
        while out and not out[-1].strip():
            trailing.append(out.pop())
        for key, value in pending.pop(current).items():
            if value is not None:
                out.append(f"{key} = {toml_literal(value)}")
        out.extend(trailing)

    for line in lines:
        stripped = line.strip()
        if waiting:
            if waiting in stripped:
                waiting = ""
            continue
        if stripped.startswith("[") and not stripped.startswith("[[") and stripped.endswith("]"):
            close_table()
            current = stripped[1:-1].strip()
            out.append(line)
            continue
        key = stripped.split("=", 1)[0].strip().strip('"') if "=" in stripped else ""
        if current in tables and key in tables[current] and not stripped.startswith("#"):
            waiting = _value_still_open(stripped)
            value = pending.get(current, {}).pop(key, None)
            if value is not None:
                out.append(f"{key} = {toml_literal(value)}")
            continue
        out.append(line)
    close_table()
    for name, values in pending.items():  # tables the file does not have yet
        rows = [f"{key} = {toml_literal(v)}" for key, v in values.items() if v is not None]
        if rows:
            while out and not out[-1].strip():
                out.pop()
            out += ["", f"[{name}]", *rows]
    out = _drop_empty_tables(out, set(tables))
    text = "\n".join(out).strip("\n") + "\n"
    try:
        written = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(
            f"{short_path(path)} could not be updated safely ({exc}); edit it by hand"
        ) from exc
    for name, values in tables.items():
        table = written.get(name, {})
        expected = {k: list(v) if isinstance(v, tuple) else v for k, v in values.items()}
        if not isinstance(table, dict) or any(table.get(k) != v for k, v in expected.items()):
            raise ConfigError(
                f"{short_path(path)} could not be updated safely; edit [{name}] by hand"
            )
    path.parent.mkdir(parents=True, exist_ok=True)
    scratch = path.with_name(path.name + ".new")
    fd = os.open(scratch, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(text)
    os.replace(scratch, path)
    if not sys.platform.startswith("win"):
        os.chmod(path, 0o600)
