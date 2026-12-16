"""Resolve connection settings and default torrent options."""

from __future__ import annotations

import os
import shlex
import stat
import subprocess
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .models import Meta

DEFAULT_URL = "http://localhost:8080"


class ConfigError(Exception):
    pass


@dataclass
class Settings:
    url: str = DEFAULT_URL
    username: str | None = None
    password: str | None = None
    timeout: float = 15.0
    defaults: Meta = field(default_factory=Meta)
    warnings: list[str] = field(default_factory=list)


def default_config_path() -> Path:
    if os.environ.get("QBFEED_CONFIG"):
        return Path(os.environ["QBFEED_CONFIG"]).expanduser()
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join("~", ".config")
    return Path(base).expanduser() / "qbfeed" / "config.toml"


def load(
    config_path: str | None = None,
    *,
    url: str | None = None,
    username: str | None = None,
    timeout: float | None = None,
) -> Settings:
    """Resolve settings: CLI flag, then environment, then config file, then default."""
    path = Path(config_path).expanduser() if config_path else default_config_path()
    data: dict = {}
    settings = Settings()
    if path.is_file():
        try:
            data = tomllib.loads(path.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError) as exc:
            raise ConfigError(f"cannot read config {path}: {exc}") from exc
        if ("password" in data) and _readable_by_others(path):
            settings.warnings.append(
                f"{path} holds a password and is readable by other users; run: chmod 600 {path}"
            )
    elif config_path:
        raise ConfigError(f"config file not found: {path}")

    env = os.environ
    settings.url = url or env.get("QBT_URL") or data.get("url") or DEFAULT_URL
    settings.username = username or env.get("QBT_USERNAME") or data.get("username") or None
    settings.timeout = float(timeout or data.get("timeout") or 15.0)

    if env.get("QBT_PASSWORD") is not None:
        settings.password = env["QBT_PASSWORD"]
    elif data.get("password") is not None:
        settings.password = str(data["password"])
    elif data.get("password_command"):
        settings.password = run_password_command(str(data["password_command"]))

    raw_defaults = data.get("defaults") or {}
    if not isinstance(raw_defaults, dict):
        raise ConfigError("[defaults] in the config file must be a table")
    settings.defaults = _defaults_from(raw_defaults)
    return settings


def _defaults_from(raw: dict) -> Meta:
    tags = raw.get("tags") or ()
    if isinstance(tags, str):
        tags = [t for t in tags.split(",")]
    paused = raw.get("paused")
    return Meta(
        category=raw.get("category") or None,
        tags=tuple(str(t).strip() for t in tags if str(t).strip()),
        save_path=raw.get("save_path") or None,
        paused=bool(paused) if paused is not None else None,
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
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ConfigError(f"password_command failed: {exc}") from exc
    if done.returncode != 0:
        raise ConfigError(f"password_command exited with status {done.returncode}")
    return done.stdout.removesuffix("\n").removesuffix("\r")
