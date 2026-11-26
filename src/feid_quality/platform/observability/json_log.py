"""Structured JSON-lines log with secret redaction. It never raises: logging must not break the operation
that is being logged."""
from __future__ import annotations

import datetime as dt
import json
import logging
import logging.handlers
import re
from pathlib import Path
from typing import Any, Callable

SENSITIVE_KEY = re.compile(r'token|password|passwd|secret|authorization|cookie|api[_-]?key', re.I)
BEARER = re.compile(r'(Bearer\s+)[A-Za-z0-9._~+/=-]+', re.I)
REDACTED = '[REDACTED]'


def redact(value: Any) -> Any:
    """Copy of `value` with sensitive keys replaced and bearer tokens masked; long strings are clipped."""
    if isinstance(value, dict):
        return {k: (REDACTED if SENSITIVE_KEY.search(str(k)) else redact(v)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(v) for v in value]
    if isinstance(value, str):
        return BEARER.sub(rf'\1{REDACTED}', value)[:2000]
    return value


def clean_log_line(line: str) -> dict:
    """One stored log line, redacted again (lines written by older versions may predate a redaction rule)."""
    try:
        return redact(json.loads(line))
    except ValueError:
        return {'raw': BEARER.sub(rf'\1{REDACTED}', line)[:500]}


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


class JsonLinesLog:
    """Rotating JSON-lines log. `directory` is a callable so the location can follow configuration changes
    (e.g. a test or a portable install switching the data directory) without recreating the log."""

    def __init__(self, directory: Callable[[], Path], *, logger_name: str, file_name: str,
                 max_bytes: int = 1_000_000, backup_count: int = 3) -> None:
        self._directory = directory
        self._logger_name = logger_name
        self._file_name = file_name
        self._max_bytes = max_bytes
        self._backup_count = backup_count
        self._bound_to: str | None = None

    def directory(self) -> Path:
        path = Path(self._directory())
        path.mkdir(parents=True, exist_ok=True)
        return path

    def files(self) -> list[Path]:
        return sorted(self.directory().glob(f'{self._file_name}*'))

    def _logger(self) -> logging.Logger:
        directory = self.directory()
        logger = logging.getLogger(self._logger_name)
        logger.setLevel(logging.INFO)
        logger.propagate = False
        if self._bound_to != str(directory):
            for handler in list(logger.handlers):
                handler.close()
                logger.removeHandler(handler)
            handler = logging.handlers.RotatingFileHandler(directory / self._file_name, maxBytes=self._max_bytes,
                                                           backupCount=self._backup_count, encoding='utf-8')
            handler.setFormatter(logging.Formatter('%(message)s'))
            logger.addHandler(handler)
            self._bound_to = str(directory)
        return logger

    def event(self, name: str, **fields: Any) -> None:
        """Writes one JSON line; sensitive keys and bearer tokens are redacted."""
        try:
            record = {'ts': utc_now(), 'event': name, **redact(fields)}
            self._logger().info(json.dumps(record, ensure_ascii=False, default=str))
        except Exception:
            pass
