"""Signs of life for the monitor, as files shared between the containers."""

import time
from pathlib import Path

from app.core.config import get_settings


def _dir() -> Path | None:
    path = get_settings().state_dir
    return Path(path) if path else None


def beat(name: str) -> None:
    if folder := _dir():
        (folder / name).touch()


def record_error() -> None:
    """One line per unexpected error. Must never raise: it is called while handling one."""
    if folder := _dir():
        try:
            with (folder / "errors").open("a", encoding="ascii") as f:
                f.write(f"{int(time.time())}\n")
        except OSError:
            pass


def age(name: str, now: float) -> float | None:
    """Seconds since the last beat; None if there never was one."""
    folder = _dir()
    try:
        return now - (folder / name).stat().st_mtime if folder else None
    except FileNotFoundError:
        return None


def errors_since(since: float) -> int:
    folder = _dir()
    try:
        lines = (folder / "errors").read_text(encoding="ascii").split() if folder else []
    except FileNotFoundError:
        return 0
    return sum(1 for line in lines if int(line) > since)
