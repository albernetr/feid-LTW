"""The folder where executions keep their evidence files (screenshots, traces, videos). A storage path is always
relative to it; nothing outside the folder is ever touched."""
from __future__ import annotations

import logging
from pathlib import Path

_log = logging.getLogger(__name__)


def discard(folder: Path, storage_paths: list[str]) -> int:
    """Removes the files that are still there; returns how many went. A path that escapes the folder is ignored."""
    root = Path(folder).resolve()
    removed = 0
    for storage_path in storage_paths:
        target = (root / storage_path).resolve()
        if not target.is_relative_to(root) or target == root:
            _log.warning('Evidence path outside its folder ignored: %s', storage_path)
            continue
        if target.is_file():
            target.unlink()
            removed += 1
    return removed
