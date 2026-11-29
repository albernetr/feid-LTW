"""How values read on screen."""
from __future__ import annotations

import datetime as dt


def local_time(value: str | dt.datetime | None) -> str:
    """A moment in the viewer's local time, to the second; '—' when there is none. Text that is not a date stays."""
    if not value:
        return '—'
    if isinstance(value, str):
        try:
            value = dt.datetime.fromisoformat(value)
        except ValueError:
            return value
    return value.astimezone().strftime('%Y-%m-%d %H:%M:%S')
