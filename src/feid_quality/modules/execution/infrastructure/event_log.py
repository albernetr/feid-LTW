"""The installation's event log (JSON lines, secrets redacted) in its data folder: `logs/workspace.log`."""
from __future__ import annotations

from feid_quality.platform.observability.json_log import JsonLinesLog

from . import data_folder

_log = JsonLinesLog(lambda: data_folder.folder() / 'logs', logger_name='local_test_workspace', file_name='workspace.log')


def event(name: str, **fields) -> None:
    _log.event(name, **fields)
