"""The installation's event log (JSON lines, secrets redacted) in its data folder: `logs/workspace.log`."""
from __future__ import annotations

from feid_quality.platform.observability.json_log import JsonLinesLog, clean_log_line

from . import data_folder

_log = JsonLinesLog(lambda: data_folder.folder() / 'logs', logger_name='local_test_workspace', file_name='workspace.log')


def recent(lines: int) -> dict[str, list[dict]]:
    """The last lines of each of its files, redacted again."""
    return {path.name: [clean_log_line(line) for line in
                        path.read_text(encoding='utf-8', errors='replace').splitlines()[-lines:]] for path in _log.files()}


def event(name: str, **fields) -> None:
    _log.event(name, **fields)
