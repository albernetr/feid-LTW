"""Structured JSON-lines logging that never contains secrets."""
from feid_quality.platform.observability.json_log import JsonLinesLog
from . import core

# Moved to feid_quality.platform.observability (ADR-0004, M3); the v1 keeps its own logger name and file.
_log = JsonLinesLog(lambda: core.ROOT / 'logs', logger_name='local_test_workspace', file_name='workspace.log')


def event(name, **fields):
    """Writes one JSON line; sensitive keys and bearer tokens are redacted."""
    _log.event(name, **fields)
