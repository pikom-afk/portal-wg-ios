"""Потокобезопасный файловый журнал Portal WG (формат совпадает с iOS-версией)."""

from __future__ import annotations

import threading
from datetime import datetime
from typing import Optional

from . import constants

_lock = threading.RLock()


def _timestamp() -> str:
    now = datetime.now()
    return now.strftime("%Y-%m-%d %H:%M:%S.") + f"{now.microsecond // 1000:03d}"


def _log_path():
    return constants.log_file()


def _append(line: str) -> None:
    try:
        path = _log_path()
        with open(path, "a", encoding="utf-8", newline="\n") as handle:
            handle.write(line)
        if path.stat().st_size > constants.MAX_LOG_SIZE:
            _trim(path)
    except OSError:
        return


def _trim(path) -> None:
    try:
        data = path.read_bytes()
    except OSError:
        return
    keep = data[-constants.LOG_TRIM_TARGET:]
    newline = keep.find(b"\n")
    if 0 <= newline < len(keep) - 1:
        keep = keep[newline + 1:]
    try:
        path.write_bytes(keep)
    except OSError:
        pass


def write(level: str, category: str, message: str) -> None:
    """Добавляет строку в журнал. Уровни: DEBUG / INFO / WARN / ERROR."""
    line = f"{_timestamp()} [{level}] [{category}] {message}\n"
    with _lock:
        _append(line)


def debug(category: str, message: str) -> None:
    write("DEBUG", category, message)


def info(category: str, message: str) -> None:
    write("INFO", category, message)


def warning(category: str, message: str) -> None:
    write("WARN", category, message)


def error(category: str, message: str) -> None:
    write("ERROR", category, message)


def recent_text(max_lines: int = 400) -> str:
    """Последние непустые строки журнала."""
    with _lock:
        try:
            text = _log_path().read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""
    lines = [line for line in text.split("\n") if line]
    if max_lines > 0:
        lines = lines[-max_lines:]
    return "\n".join(lines)


def clear() -> None:
    with _lock:
        try:
            _log_path().unlink(missing_ok=True)
        except OSError:
            pass


class PortalLog:
    """Совместимая обёртка в стиле iOS-класса PortalLog."""

    Level = str

    @staticmethod
    def write(level: str, category: str, message: str) -> None:  # noqa: A003
        write(level, category, message)

    @staticmethod
    def debug(category: str, message: str) -> None:
        debug(category, message)

    @staticmethod
    def info(category: str, message: str) -> None:
        info(category, message)

    @staticmethod
    def warning(category: str, message: str) -> None:
        warning(category, message)

    @staticmethod
    def error(category: str, message: str) -> None:
        error(category, message)

    @staticmethod
    def recent_text(max_lines: int = 400) -> str:
        return recent_text(max_lines)

    @staticmethod
    def clear() -> None:
        clear()
