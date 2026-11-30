"""What the v1 reports still take of the document engine; it disappears with `app/` (CR-24)."""
from __future__ import annotations

from . import core


def file_path(file_ref: dict) -> str:
    return str(core.ARTIFACTS / f'{file_ref["id"]}-{file_ref["filename"]}')
